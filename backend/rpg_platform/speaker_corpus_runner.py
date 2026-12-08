"""Frozen private CPU comparison; held-out truth never reaches matching."""
import copy
from collections import Counter
from dataclasses import replace
import json
import math
from pathlib import Path
from time import perf_counter

from .config import ROOT,Settings
from .library import LibraryError,timestamp
from .speaker_catalog import MODELS,VAD,model_identity
from .speaker_corpus import load_corpus,sha
from .speaker_engine import ProcessSpeakerEngine
from .speaker_evaluation import duration_bucket,markdown,summarize
from .speaker_matching import CALIBRATION_PROTOCOL,calibrate,decide,unit_vector


def quality_counts(records,features):
    result={}
    for split in ('enrollment','calibration','held_out'):
        rows=[features[r.id] for r in records if r.split==split and r.id in features]
        result[split]={'processed':len(rows),'eligible':sum(r['eligible'] is True for r in rows),'ineligible':sum(r['eligible'] is False for r in rows),'processing_error':sum(r['eligible'] is None for r in rows)}
    return result


async def evaluate_corpus(path,destination,models=('resnet34','campp'),*,engine_factory=None,settings=None):
    models=list(models)
    if not models or len(set(models))!=len(models) or any(m not in MODELS for m in models):raise ValueError('Choose distinct installed catalog models: resnet34/campp/ecapa.')
    corpus,inputs,manifest_hash,raw_manifest=load_corpus(path)
    destination=Path(destination).resolve()
    if destination.exists():raise ValueError('Evaluation destination must be a new directory.')
    if destination.is_relative_to(Path(path).resolve().parent/'assets'):raise ValueError('Keep evaluation output outside the source audio tree.')
    destination.mkdir(parents=True)
    # One verified private input snapshot is shared by every candidate. Neither
    # later corpus edits nor one model's output can change another's inputs.
    for r in corpus.recordings:
        payload=inputs[r.id]['path'].read_bytes()
        if sha(payload)!=r.sha256:raise ValueError('Corpus changed while freezing its input: '+r.id)
        target=destination/r.audio;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(payload)
    (destination/'corpus-manifest.json').write_bytes(raw_manifest)
    base=settings or Settings.load();runtime=replace(base,data_dir=destination)
    factory=engine_factory or (lambda key,cfg:ProcessSpeakerEngine(replace(cfg,speaker_model=key)))
    records={r.id:r for r in corpus.recordings}
    report={'status':'running','created_at':timestamp(),'corpus_kind':corpus.corpus_kind,'corpus_kind_is_gm_declared':True,'manifest_sha256':manifest_hash,'calibration_protocol':CALIBRATION_PROTOCOL,'threads':runtime.speaker_threads,'source_hashes':{r.id:r.sha256 for r in corpus.recordings},'software_sha256':{name:sha((Path(__file__).parent/name).read_bytes()) for name in ('speaker_matching.py','speaker_runtime.py','speaker_corpus.py','speaker_corpus_runner.py','speaker_evaluation.py')},'models':{},'full_feature_qualified':False,'limitations':[
        'This is a private local evaluation; labels are GM-provided, not verified human identity or NPC acquaintance. No NPC/LLM/TTS/database is invoked.',
        'Exact original/normalized duplicates and declared source-group leakage are rejected. Hashes cannot discover all crops or re-encodings; the GM must confirm original-source independence.',
        'Unknown language/style/condition annotations remain explicit slices, not evidence that required conditions were covered.',
        'Ineligible inputs and processing failures remain counted; eligible-only and all-input rates answer different questions.',
        'Comparing candidates on held-out answers is exploratory. Selecting/tuning a model from these answers requires new independent held-out data before a final release claim.',
        'Known coverage target checks describe this declared slice, not a guarantee of normal-room coverage. Trial-level intervals omit speaker/session clustering.',
        'Actual room/guest/acting/overlap/echo/phone and the sustained table session remain required. This tool never marks the feature released.',
    ]}
    if corpus.corpus_kind=='synthetic_software_fixture':report['limitations'].insert(0,'SYNTHETIC SOFTWARE FIXTURE: these are not actual-player recognition accuracy results.')
    if corpus.origin.get('package_sources_quality_filtered'):report['limitations'].append('Campaign packages contain only saved enrollment/probe uploads that passed their original quality filter. Earlier rejected attempts are absent. All-input rates describe only this supplied corpus; use raw add for retained rejected/stress recordings and disclose missing attempts.')
    if any(not r.physical_speaker_id for r in corpus.recordings if r.truth_kind=='guest'):report['limitations'].append('Some guests lack physical-speaker annotations; unique-guest counts and novelty cannot be established for those trials.')
    calibration_guests={r.physical_speaker_id for r in corpus.recordings if r.split=='calibration' and r.truth_kind=='guest' and r.physical_speaker_id}
    held_guests={r.physical_speaker_id for r in corpus.recordings if r.split=='held_out' and r.truth_kind=='guest' and r.physical_speaker_id}
    report['guest_novelty']={'calibration_guest_ids':sorted(calibration_guests),'held_out_guest_ids':sorted(held_guests),'seen_during_calibration':sorted(calibration_guests&held_guests),'unseen_held_out_guest_ids':sorted(held_guests-calibration_guests)}
    report['source_group_counts']={split:dict(Counter(r.annotations.source_group for r in corpus.recordings if r.split==split)) for split in ('enrollment','calibration','held_out')}
    if any(n>1 for n in report['source_group_counts']['held_out'].values()):report['limitations'].append('Several held-out inputs share an original recording group. Their individual utterance counts are not independent source counts; nominal intervals do not model that clustering.')
    split_sittings={split:{r.annotations.sitting for r in corpus.recordings if r.split==split} for split in ('enrollment','calibration','held_out')}
    shared=split_sittings['held_out']&(split_sittings['enrollment']|split_sittings['calibration'])
    if shared:report['limitations'].append('Held-out sitting IDs overlap earlier splits: '+', '.join(sorted(shared))+'. Different sittings are preferred; record this dependency when interpreting uncertainty.')
    def save():
        payload=json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False);temp=destination/'report.json.tmp';temp.write_text(payload,'utf-8');temp.replace(destination/'report.json');(destination/'report.md').write_text(markdown(report),'utf-8')
    save()
    try:
        for key in models:
            engine=None;features={};model={'status':'extracting','model_identity':model_identity(key),'model_sha256':MODELS[key]['sha256'],'vad_sha256':VAD['sha256'],'dimension':MODELS[key]['dimension'],'profile_sources':copy.deepcopy(corpus.enrolled_speakers),'calibration':None,'statistics':None,'trials':[],'extraction':[]};report['models'][key]=model;save()
            try:
                engine=factory(key,runtime);started=perf_counter();await engine.prepare();model['cold_prepare_seconds']=perf_counter()-started
                for r in corpus.recordings:
                    file=destination/r.audio
                    if sha(file.read_bytes())!=r.sha256:raise ValueError('Frozen evaluation input changed: '+r.id)
                    start=perf_counter()
                    try:
                        value=await engine.embed(file,min_voiced_seconds=3. if r.split=='enrollment' else 1.5)
                        if sha(file.read_bytes())!=r.sha256:raise ValueError('Frozen evaluation input changed during extraction: '+r.id)
                        meta=value.get('metadata',{})
                        if meta.get('model_id')!=model_identity(key) or meta.get('provider')!='cpu' or meta.get('dimension')!=MODELS[key]['dimension']:raise ValueError('Worker model/dimension/provider differs from its pinned candidate.')
                        if type(value.get('eligible')) is not bool:raise ValueError('Worker did not provide an explicit quality outcome.')
                        quality={k:v for k,v in value.get('quality',{}).items() if k in {'duration_seconds','voiced_seconds','rms','clipped_fraction','voiced_fraction','segments'}};voiced=quality.get('voiced_seconds',0.)
                        if not isinstance(voiced,(int,float)) or not math.isfinite(voiced) or not 0<=voiced<=inputs[r.id]['duration_seconds']+.01:raise ValueError('Worker voiced duration differs from the frozen source.')
                        feature={'eligible':value['eligible'],'quality':quality,'reason':value.get('reason') or value.get('detail') or ''}
                        if value['eligible']:
                            feature['embedding']=unit_vector(value['embedding'],MODELS[key]['dimension']).tolist();feature['windows']=[unit_vector(w,MODELS[key]['dimension']).tolist() for w in value.get('windows',[])]
                        features[r.id]=feature;model['metadata']={k:v for k,v in meta.items() if k in {'engine','runtime_version','model_id','dimension','provider','threads','pid'}}
                    except (RuntimeError,TimeoutError,OSError,KeyError,TypeError,LibraryError) as exc:features[r.id]={'eligible':None,'reason':type(exc).__name__+': '+str(exc),'quality':{}}
                    model['extraction'].append({'recording_id':r.id,'split':r.split,'sha256':r.sha256,'eligible':features[r.id]['eligible'],'reason':features[r.id]['reason'],'quality':features[r.id]['quality'],'seconds':perf_counter()-start})
                profiles=[]
                for pid,ids in corpus.enrolled_speakers.items():
                    if any(features[rid]['eligible'] is not True for rid in ids) or sum(features[rid]['quality'].get('voiced_seconds',0) for rid in ids)<20:raise LibraryError(422,'Enrollment needs 3–20 eligible samples and at least 20 voiced seconds for '+pid+'. No operating point was invented.')
                    enrollment_fingerprint=sha(json.dumps({'model':model_identity(key),'speaker':pid,'samples':[{'id':rid,'sha256':records[rid].sha256,'tag':records[rid].annotations.style} for rid in ids]},sort_keys=True).encode())
                    profiles.append({'id':pid,'player_id':pid,'revision_id':enrollment_fingerprint,'samples':[{'tag':records[rid].annotations.style,'embedding':features[rid]['embedding']} for rid in ids]})
                calibration_rows=[r for r in corpus.recordings if r.split=='calibration' and features[r.id]['eligible'] is True]
                if any(len({r.annotations.source_group for r in calibration_rows if r.expected_speaker_id==pid})<2 for pid in corpus.enrolled_speakers) or len({r.annotations.source_group for r in calibration_rows if r.truth_kind=='guest'})<2:raise LibraryError(422,'Calibrate with two eligible independent original recording groups per enrolled speaker and two guest groups. Crops of one source do not supply independent calibration clips.')
                fit=calibrate(profiles,[{'expected_player_id':r.expected_speaker_id,'embedding':features[r.id]['embedding'],'windows':features[r.id]['windows']} for r in calibration_rows])
                model['calibration']={**fit,'source_ids':[r.id for r in calibration_rows],'excluded_source_ids':[r.id for r in corpus.recordings if r.split=='calibration' and features[r.id]['eligible'] is not True],'frozen_before_held_out':True}
                for r in corpus.recordings:
                    if r.split!='held_out':continue
                    feature=features[r.id]
                    if feature['eligible'] is True:
                        # The decision sees only acoustic features, enrolled
                        # prototypes and the frozen calibration. No test truth.
                        outcome=decide(feature['embedding'],profiles,fit['threshold'],fit['margin'],feature['windows'])
                    else:outcome={'state':'ineligible' if feature['eligible'] is False else 'processing_error','player_id':None,'reason':feature['reason']}
                    source_seconds=inputs[r.id]['duration_seconds']
                    model['trials'].append({'recording_id':r.id,'source_sha256':r.sha256,'truth_kind':r.truth_kind,'expected_speaker_id':r.expected_speaker_id,'physical_speaker_id':r.physical_speaker_id,'language':r.annotations.language,'style':r.annotations.style,'condition':r.annotations.condition,'source_duration_seconds':source_seconds,'duration_bucket':duration_bucket(source_seconds),'sitting':r.annotations.sitting,'source_group':r.annotations.source_group,'eligible':feature['eligible'],'state':outcome['state'],'predicted_player_id':outcome.get('player_id'),'score':outcome.get('score'),'runner_up_margin':outcome.get('runner_up_margin'),'reason':outcome.get('reason'),'quality':feature['quality']})
                model['statistics']=summarize(model['trials']);model['status']='scored'
            except LibraryError as exc:model.update(status='no_operating_point',error=str(exc))
            except Exception as exc:model.update(status='failed',error=type(exc).__name__+': '+str(exc))
            finally:
                if engine:await engine.stop()
                model['quality_by_split']=quality_counts(corpus.recordings,features);model['owned_worker_stopped']=True;save()
        if any(sha((destination/r.audio).read_bytes())!=r.sha256 for r in corpus.recordings):raise ValueError('Frozen inputs changed during model comparison.')
        report['status']='completed_with_scores' if any(m['status']=='scored' for m in report['models'].values()) else 'failed' if any(m['status']=='failed' for m in report['models'].values()) else 'completed_no_operating_point'
    except BaseException as exc:report.update(status='failed',error=type(exc).__name__+': '+str(exc));raise
    finally:save()
    return report
