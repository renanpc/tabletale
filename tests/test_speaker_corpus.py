import asyncio
import copy
import json

import pytest

from rpg_platform.portability import Portability
from rpg_platform.speaker_catalog import MODELS,model_identity
from rpg_platform.speaker_corpus import Corpus,Recording,Annotation,add_recording,load_corpus,prepare_package,sha
from rpg_platform.speaker_corpus_runner import evaluate_corpus
from rpg_platform.speaker_evaluation import duration_bucket,rate,summarize
from test_conversations import ctx
from test_speakers import speakers,enroll,probe,wav
from test_table import checked


def manifest_fixture(root):
    root.mkdir();profiles={p:[p+'-e'+str(i) for i in range(3)] for p in ('a','b')};records=[];vectors={}
    entries=[(rid,'enrollment',pid,'known',0 if pid=='a' else 1) for pid,ids in profiles.items() for rid in ids]
    entries += [('ca0','calibration','a','known',0),('ca1','calibration','a','known',0),('cb0','calibration','b','known',1),('cb1','calibration','b','known',1),('cg0','calibration',None,'guest',2),('cg1','calibration',None,'guest',2)]
    entries += [('ha','held_out','a','known',0),('hb','held_out','b','known',1),('hg','held_out',None,'guest',2),('quiet','held_out','a','known',0),('error','held_out',None,'guest',2)]
    for i,(rid,split,pid,kind,index) in enumerate(entries):
        relative='assets/speaker-validation/'+rid+'.wav';file=root/relative;file.parent.mkdir(parents=True,exist_ok=True);raw=wav(i+300);file.write_bytes(raw)
        records.append(Recording(id=rid,audio=relative,sha256=sha(raw),split=split,truth_kind=kind,expected_speaker_id=pid,physical_speaker_id=pid or ('guest-cal' if split=='calibration' else 'guest-new'),annotations=Annotation(language='pt-BR' if rid in {'hb','hg'} else 'en',style='natural',condition='quiet',sitting='s-'+split,source_group=rid)))
        vectors[rid]=index
    corpus=Corpus(corpus_kind='synthetic_software_fixture',consent_confirmed=True,source_split_confirmed=True,enrolled_speakers=profiles,recordings=records);path=root/'corpus.json';path.write_text(json.dumps(corpus.model_dump()),'utf-8');return path,vectors


def fake_factory(values,instances,*,after_stop=None,bad_identity=False,reject_enrollment=False):
    class Engine:
        def __init__(self,key,cfg):self.key=key;self.cfg=cfg;self.stopped=False;self.seen={};instances.append(self)
        async def prepare(self):pass
        async def embed(self,path,min_voiced_seconds=1.5):
            rid=path.stem;self.seen[rid]=sha(path.read_bytes());dim=MODELS[self.key]['dimension'];v=[0.]*dim;v[values[rid]]=1.
            if rid=='error':raise RuntimeError('Deterministic worker failure')
            eligible=rid!='quiet' and not (reject_enrollment and '-e' in rid)
            return {'eligible':eligible,'embedding':v,'windows':[v]*3,'quality':{'duration_seconds':9,'voiced_seconds':8 if eligible else 0,'unexpected_voiceprint':v},'reason':'' if eligible else 'Too quiet.','metadata':{'model_id':'wrong' if bad_identity else model_identity(self.key),'provider':'cpu','dimension':dim,'unexpected_embedding':v}}
        async def stop(self):
            self.stopped=True
            if after_stop:after_stop(self)
    return Engine


def test_wilson_exact_denominators_edges_and_non_independence_caveat():
    assert rate(0,0)=={'numerator':0,'denominator':0,'estimate':None,'ci95':None}
    zero=rate(0,300);assert zero['estimate']==0 and zero['ci95']['low']==0 and .012<zero['ci95']['high']<.013
    full=rate(300,300);assert full['ci95']['high']==1 and .987<full['ci95']['low']<.988
    with pytest.raises(ValueError):rate(2,1)
    with pytest.raises(ValueError):rate(True,1)


def test_confusion_coverage_and_rejected_error_trials_stay_in_all_denominators():
    def row(expected,state,predicted,eligible,kind='known',language='en'):
        return {'truth_kind':kind,'expected_speaker_id':expected,'physical_speaker_id':expected,'state':state,'predicted_player_id':predicted,'eligible':eligible,'language':language,'style':'natural','condition':'quiet','sitting':'s'}
    rows=[row('a','matched','a',True),row('b','matched','a',True,language='pt-BR'),row('a','ineligible',None,False),row(None,'matched','b',True,'guest'),row(None,'unknown',None,True,'guest'),row(None,'processing_error',None,None,'guest')]
    result=summarize(rows);s=result['overall'];m=s['metrics']
    assert s['trials']==6 and s['known_trials']==3 and s['negative_trials']==3
    assert m['known_wrong_eligible']['numerator']==1 and m['known_wrong_eligible']['denominator']==2
    assert m['known_correct_coverage_all']['estimate']==1/3 and m['known_automatic_coverage_eligible']['estimate']==1
    assert m['negative_false_accept_all']['estimate']==1/3 and m['negative_false_accept_eligible']['estimate']==.5
    assert m['all_abstention']['estimate']==.5 and m['quality_rejection']['numerator']==1 and m['processing_error']['numerator']==1
    assert s['confusion']['b']['a']==1 and s['confusion']['<guest>']['<processing_error>']==1
    assert result['slices']['language']['pt-BR']['metrics']['known_wrong_eligible']['estimate']==1
    assert result['slices']['language']['pt-BR']['metrics']['guest_false_accept_all']['estimate'] is None
    for trial,seconds in zip(rows,[1.99,2,4.99,5,10,30]):trial['duration_bucket']=duration_bucket(seconds)
    durations=summarize(rows)['slices']['duration_bucket']
    assert durations['2_to_under_5s']['trials']==2 and durations['under_2s']['metrics']['known_correct_coverage_all']['estimate']==1
    assert durations['5_to_under_10s']['metrics']['guest_false_accept_all']['estimate']==1 and durations['30_to_60s']['metrics']['processing_error']['estimate']==1
    assert not s['full_feature_qualified'] and 'clustering' in result['uncertainty_caveat']


def test_corpus_integrity_split_group_and_confirmation_guards(tmp_path):
    path,_=manifest_fixture(tmp_path/'corpus');base=json.loads(path.read_text());load_corpus(path)
    def reject(edit,match):
        values=copy.deepcopy(base);edit(values);path.write_text(json.dumps(values));
        with pytest.raises(ValueError,match=match):load_corpus(path)
    reject(lambda c:c.update(consent_confirmed=False),'Confirm consent')
    reject(lambda c:c['recordings'][-1]['annotations'].update(sitting=''),'Annotate original')
    reject(lambda c:c['recordings'][-1]['annotations'].update(source_group=c['recordings'][0]['annotations']['source_group']),'crosses')
    reject(lambda c:c['recordings'][-1].update(audio='../outside.wav'),'scoped normalized')
    reject(lambda c:c.update(calibration_protocol='old-protocol'),'protocol differs')
    reject(lambda c:c['recordings'][-1].update(id='A-E0',audio='assets/speaker-validation/A-E0.wav'),'case-insensitive')
    reject(lambda c:c['recordings'][0].update(expected_speaker_id='b'),'ownership')
    reject(lambda c:c['recordings'][1]['annotations'].update(source_group=c['recordings'][0]['annotations']['source_group']),'distinct original')
    path.write_text(json.dumps(base));file=path.parent/base['recordings'][-1]['audio'];file.write_bytes(file.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='hash changed'):load_corpus(path)


def test_duplicate_audio_and_original_groups_cannot_inflate_trial_counts(tmp_path):
    path,_=manifest_fixture(tmp_path/'corpus');c=json.loads(path.read_text());last,first=c['recordings'][-1],c['recordings'][0];(path.parent/last['audio']).write_bytes((path.parent/first['audio']).read_bytes());last['sha256']=first['sha256'];path.write_text(json.dumps(c))
    with pytest.raises(ValueError,match='Duplicate original/normalized'):load_corpus(path)


def test_two_candidate_frozen_comparison_counts_quality_and_keeps_vectors_out_of_report(tmp_path):
    path,values=manifest_fixture(tmp_path/'corpus');instances=[];output=tmp_path/'evaluation'
    def mutate_original(engine):
        if engine.key=='resnet34':
            file=path.parent/'assets/speaker-validation/ha.wav';file.write_bytes(file.read_bytes()+b'original changed after frozen extraction')
    report=asyncio.run(evaluate_corpus(path,output,engine_factory=fake_factory(values,instances,after_stop=mutate_original)))
    assert report['status']=='completed_with_scores' and not report['full_feature_qualified'] and all(e.stopped for e in instances)
    assert instances[0].seen==instances[1].seen==report['source_hashes']
    for model in report['models'].values():
        assert model['calibration']['frozen_before_held_out'] and len(model['calibration']['source_ids'])==6
        assert model['statistics']['overall']['trials']==5 and model['quality_by_split']['held_out']=={'processed':5,'eligible':3,'ineligible':1,'processing_error':1}
        assert model['statistics']['overall']['metrics']['known_correct_coverage_all']['estimate']==2/3
        assert model['statistics']['slices']['duration_bucket']['5_to_under_10s']['trials']==5 and all(t['source_duration_seconds']==9 for t in model['trials'])
    assert report['guest_novelty']['unseen_held_out_guest_ids']==['guest-new']
    text=(output/'report.json').read_text();assert '"embedding"' not in text and '"windows"' not in text and 'unexpected_voiceprint' not in text and 'unexpected_embedding' not in text
    assert 'SYNTHETIC SOFTWARE FIXTURE' in (output/'report.md').read_text() and '0/0' in (output/'report.md').read_text()


def test_held_out_expected_labels_change_metrics_but_never_fit_or_prediction(tmp_path,monkeypatch):
    import rpg_platform.speaker_corpus_runner as runner
    original=runner.decide;calls=[]
    def observe(*args):calls.append(copy.deepcopy(args));return original(*args)
    monkeypatch.setattr(runner,'decide',observe)
    path,values=manifest_fixture(tmp_path/'corpus');first=asyncio.run(evaluate_corpus(path,tmp_path/'one',models=['resnet34'],engine_factory=fake_factory(values,[])));first_calls=copy.deepcopy(calls);calls.clear()
    c=json.loads(path.read_text())
    for r in c['recordings']:
        if r['split']=='held_out' and r['truth_kind']=='known':r['expected_speaker_id']=r['physical_speaker_id']='b' if r['expected_speaker_id']=='a' else 'a'
    path.write_text(json.dumps(c));second=asyncio.run(evaluate_corpus(path,tmp_path/'two',models=['resnet34'],engine_factory=fake_factory(values,[])))
    a,b=first['models']['resnet34'],second['models']['resnet34'];assert a['calibration']['threshold']==b['calibration']['threshold'] and a['calibration']['margin']==b['calibration']['margin']
    assert [(t['state'],t['predicted_player_id']) for t in a['trials']]==[(t['state'],t['predicted_player_id']) for t in b['trials']]
    assert first_calls==calls # Even profile fingerprints exclude held-out truth.
    assert a['statistics']['overall']['metrics']['known_wrong_eligible']['estimate']==0 and b['statistics']['overall']['metrics']['known_wrong_eligible']['estimate']==1


def test_modified_frozen_snapshot_invalidates_comparison_and_stops_workers(tmp_path):
    path,values=manifest_fixture(tmp_path/'corpus');instances=[];output=tmp_path/'tampered'
    def corrupt(engine):
        if engine.key=='resnet34':
            file=output/'assets/speaker-validation/ha.wav';file.write_bytes(file.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='Frozen inputs changed'):asyncio.run(evaluate_corpus(path,output,engine_factory=fake_factory(values,instances,after_stop=corrupt)))
    report=json.loads((output/'report.json').read_text());assert report['status']=='failed' and all(e.stopped for e in instances)


def test_no_operating_point_and_wrong_runtime_do_not_invent_scores(tmp_path):
    path,values=manifest_fixture(tmp_path/'corpus');instances=[]
    no=asyncio.run(evaluate_corpus(path,tmp_path/'no',models=['resnet34'],engine_factory=fake_factory(values,instances,reject_enrollment=True)));assert no['status']=='completed_no_operating_point' and no['models']['resnet34']['statistics'] is None
    assert no['models']['resnet34']['quality_by_split']['enrollment']['ineligible']==6 and instances[0].stopped
    bad=asyncio.run(evaluate_corpus(path,tmp_path/'bad',models=['resnet34'],engine_factory=fake_factory(values,[],bad_identity=True)));assert bad['status']=='failed' and bad['models']['resnet34']['statistics'] is None


def test_shared_calibration_groups_cannot_supply_independent_clips(tmp_path):
    path,values=manifest_fixture(tmp_path/'corpus');data=json.loads(path.read_text());a=next(r for r in data['recordings'] if r['id']=='ca0');b=next(r for r in data['recordings'] if r['id']=='ca1');b['annotations']['source_group']=a['annotations']['source_group'];path.write_text(json.dumps(data))
    report=asyncio.run(evaluate_corpus(path,tmp_path/'evaluation',models=['resnet34'],engine_factory=fake_factory(values,[])))
    assert report['models']['resnet34']['status']=='no_operating_point' and report['models']['resnet34']['calibration'] is None and 'independent' in report['models']['resnet34']['error']


def test_add_keeps_low_quality_raw_trial_and_requires_new_consent_without_prefilter(tmp_path):
    import io
    import numpy as np
    import soundfile as sf
    path,_=manifest_fixture(tmp_path/'corpus');out=io.BytesIO();sf.write(out,np.zeros((24000,2)),24000,format='WAV',subtype='PCM_16');raw=out.getvalue();result=add_recording(path,raw,split='held_out',truth_kind='guest',physical_speaker_id='guest-extra',recording_id='quiet-added',annotations=Annotation(language='pt-BR',style='stress',condition='quiet',sitting='new',source_group='new-source'))
    assert result['quality_prefilter_applied'] is False and result['requires_reconfirmation']
    corpus,inputs,_,_=load_corpus(path,require_confirmation=False);added=next(r for r in corpus.recordings if r.id=='quiet-added');assert added.original_sha256==sha(raw) and sf.info(inputs[added.id]['path']).samplerate==16000
    assert sf.info(inputs[added.id]['path']).channels==1 and not corpus.consent_confirmed
    with pytest.raises(ValueError,match='Confirm consent'):load_corpus(path)
    before=path.read_bytes()
    with pytest.raises(ValueError,match='Duplicate'):add_recording(path,raw,split='held_out',truth_kind='guest')
    assert path.read_bytes()==before and not path.with_name('corpus.json.lock').exists()


def test_add_rollback_never_deletes_existing_audio_and_rejects_split_leakage(tmp_path):
    path,_=manifest_fixture(tmp_path/'corpus');before=path.read_bytes();orphan=path.parent/'assets/speaker-validation/new.wav';orphan.write_bytes(b'keep existing file')
    with pytest.raises(FileExistsError):add_recording(path,wav(900),split='held_out',truth_kind='guest',recording_id='new')
    assert orphan.read_bytes()==b'keep existing file' and path.read_bytes()==before
    with pytest.raises(ValueError,match='crosses'):add_recording(path,wav(901),split='held_out',truth_kind='known',expected_speaker_id='a',recording_id='leak',annotations=Annotation(sitting='new',source_group='a-e0'))
    assert path.read_bytes()==before and not (orphan.parent/'leak.wav').exists() and not path.with_name('corpus.json.lock').exists()


def test_prepare_package_selects_current_table_biometrics_without_live_data_side_effects(speakers,tmp_path):
    ctx,s,p,session=speakers;client=ctx[0];ids,_=enroll(speakers,p);other=checked(client.post(f"/api/campaigns/{p['campaign_id']}/players",json={'label':'Other private physical label'}));checked(client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':other['id']}));other_ids,_=enroll(speakers,other,1,5)
    for i,(index,expected) in enumerate([(0,p['id']),(0,p['id']),(1,other['id']),(1,other['id']),(2,None),(2,None)]):probe(speakers,index,expected,seed=50+i)
    probe(speakers,0,p['id'],'held_out',80);probe(speakers,2,split='held_out',seed=81)
    unused=checked(client.post(f"/api/campaigns/{p['campaign_id']}/players",json={'label':'UNRELATED_PERSON_DO_NOT_COPY'}));unused_ids,_=enroll(speakers,unused,3,200)
    service=Portability(s.library,s.settings.data_dir);raw=service.export(p['campaign_id'],include_biometrics=True);before=sha(s.library.db.path.read_bytes());destination=tmp_path/'private-corpus';result=prepare_package(raw,destination,session['id']);assert result['recordings']==14 and sha(s.library.db.path.read_bytes())==before
    corpus=json.loads((destination/'corpus.json').read_text());assert set(corpus['enrolled_speakers'])=={p['id'],other['id']};assert {r['id'] for r in corpus['recordings']}.issuperset(ids+other_ids) and not {r['id'] for r in corpus['recordings']} & set(unused_ids)
    assert {f.suffix for f in destination.rglob('*') if f.is_file()}=={'.json','.wav'}
    assert 'UNRELATED_PERSON_DO_NOT_COPY' not in (destination/'private-speaker-labels.json').read_text() and 'Gundren' not in (destination/'corpus.json').read_text()
    with pytest.raises(ValueError,match='Confirm consent'):load_corpus(destination/'corpus.json')
    with pytest.raises(ValueError,match='new directory'):prepare_package(raw,destination,session['id'])
    with pytest.raises(ValueError,match='explicitly included'):prepare_package(service.export(p['campaign_id']),tmp_path/'redacted',session['id'])
