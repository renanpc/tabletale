"""Private frozen comparison. Test labels never reach encoders or thresholds."""
import argparse,asyncio,hashlib,json,shutil,sqlite3,statistics
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from rpg_platform.config import Settings
from rpg_platform.speaker_catalog import MODELS,model_identity
from rpg_platform.speaker_engine import ProcessSpeakerEngine
from rpg_platform.speaker_matching import decide_enrolled,decide_ecapa,enrollment_operating_point,ranked


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


async def compare(destination,models=('resnet34','ecapa')):
    settings=Settings.load();destination=Path(destination).resolve()
    if destination.exists():raise ValueError('Choose a new private comparison directory.')
    destination.mkdir(parents=True);root=destination/'library';root.mkdir()
    with sqlite3.connect(settings.data_dir/'platform.sqlite3') as src,sqlite3.connect(root/'platform.sqlite3') as out:src.backup(out)
    with sqlite3.connect(root/'platform.sqlite3') as db:
        db.row_factory=sqlite3.Row
        people={r['id']:r['label'] for r in db.execute('SELECT id,label FROM campaign_players WHERE archived=0')}
        samples={r['id']:dict(r) for r in db.execute('SELECT * FROM speaker_enrollments')}
        profile_rows=[dict(r) for r in db.execute('SELECT p.player_id,p.id,r.sample_ids_json FROM speaker_profiles p JOIN speaker_profile_revisions r ON r.id=p.active_revision_id JOIN campaign_players u ON u.id=p.player_id WHERE u.archived=0')]
        enrollments={rid for p in profile_rows for rid in json.loads(p['sample_ids_json'])}
        inputs={rid:{'id':rid,'kind':'enrollment','player_id':samples[rid]['player_id'],'path':samples[rid]['normalized_path'],'sha256':samples[rid]['sha256'],'tag':samples[rid]['sample_tag']} for rid in enrollments}
        for r in db.execute('SELECT * FROM speaker_probes'):
            if r['expected_player_id'] not in people and r['expected_player_id'] is not None:continue
            inputs[r['id']]={'id':r['id'],'kind':r['split'],'truth_basis':'explicit_probe_label','player_id':r['expected_player_id'],'path':r['normalized_path'],'sha256':r['sha256']}
        manual=defaultdict(set)
        for r in db.execute('SELECT m.source_json,m.attribution_json FROM input_group_members m JOIN input_groups g ON g.id=m.group_id WHERE m.revision=g.revision'):
            source=json.loads(r['source_json']);attribution=json.loads(r['attribution_json'] or 'null') or {}
            if attribution.get('method')!='manual' or not attribution.get('private',{}).get('player_id'):continue
            for contribution in source.get('contributions',[]):
                rid=contribution.get('source',{}).get('recording_id')
                if rid:manual[rid].add(attribution['private']['player_id'])
        for r in db.execute('SELECT * FROM recordings ORDER BY created_at'):
            if not r['input_path']:continue
            expected=next(iter(manual[r['id']])) if len(manual[r['id']])==1 else None
            inputs[r['id']]={'id':r['id'],'kind':'conversation','truth_basis':'user_confirmed_attribution' if expected else 'unverified_no_accuracy_label','player_id':expected,'path':r['input_path'],'sha256':sha(settings.data_dir/r['input_path'])}
    for row in inputs.values():
        src=(settings.data_dir/row['path']).resolve();dest=(root/row['path']).resolve()
        if not src.is_relative_to(settings.data_dir.resolve()/'assets') or not dest.is_relative_to(root/'assets'):raise ValueError('Audio outside source storage.')
        if sha(src)!=row['sha256']:raise ValueError('Saved source checksum changed.')
        dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest)
    report={'scope':'Private saved recordings, fixed enrollment-only profiles. No live library edits, cloud, ASR or TTS calls.','threshold_policy':'ResNet34 retains its conservative defaults; ECAPA uses enrollment-only leave-one-clip-out separation when available. Coverage is diagnostic without room/guest calibration. No chat/held-out labels tune either model. Scores across models are not calibrated probabilities.','limitations':['Three held-out positive probes; no independent guest trials or room calibration.','User-confirmed conversation attribution is a weak evaluation label; automatic/unlabelled conversation recordings are excluded from accuracy totals.','Whole-recording extraction is diagnostic. Overlap and speaker-change safety are assessed separately by the complete chat pipeline.'],'people':people,'models':{}}
    for key in models:
        engine=ProcessSpeakerEngine(replace(settings,data_dir=root,speaker_model=key));features={};extractions=[]
        try:
            start=perf_counter();await engine.prepare();load=perf_counter()-start
            for row in inputs.values():
                start=perf_counter();value=await engine.embed(root/row['path'],min_voiced_seconds=3. if row['kind']=='enrollment' else .75)
                if value.get('metadata',{}).get('model_id')!=model_identity(key):raise ValueError('Worker model differs from pinned candidate.')
                features[row['id']]=value
                extractions.append({'id':row['id'],'kind':row['kind'],'seconds':perf_counter()-start,'eligible':value.get('eligible'),'voiced_seconds':value.get('quality',{}).get('voiced_seconds',0)})
            profiles=[]
            for p in profile_rows:
                ids=json.loads(p['sample_ids_json'])
                if any(not features[rid]['eligible'] for rid in ids):raise ValueError('An original enrollment is ineligible; no partial profile was invented.')
                profiles.append({'id':p['id'],'player_id':p['player_id'],'revision_id':key,'samples':[{'tag':samples[rid]['sample_tag'],'embedding':features[rid]['embedding']} for rid in ids]})
            trials=[]
            for row in inputs.values():
                if row['kind']=='enrollment':continue
                value=features[row['id']];trial={k:v for k,v in row.items() if k not in {'path','tag'}}
                trial['expected_player_id']=trial.pop('player_id');trial['eligible']=value['eligible'];trial['quality']=value['quality']
                if value['eligible']:
                    result=(decide_ecapa if key=='ecapa' else decide_enrolled)(value['embedding'],profiles,value.get('windows',[]));scores=ranked(value['embedding'],profiles)
                    trial.update(top_player_id=scores[0]['player_id'],top_score=scores[0]['score'],runner_up_margin=scores[0]['score']-(scores[1]['score'] if len(scores)>1 else -1),decision=result['state'],accepted_player_id=result.get('player_id'))
                else:trial.update(decision='ineligible',reason=value.get('reason'))
                trials.append(trial)
            summaries={}
            for kind in ('held_out','conversation'):
                labeled=[v for v in trials if v['kind']==kind and v['truth_basis']!='unverified_no_accuracy_label']
                summaries[kind]={'labeled_trials':len(labeled),'rank1_correct':sum(v.get('top_player_id')==v['expected_player_id'] for v in labeled),'accepted_correct_default_gates':sum(v['decision']=='matched' and v.get('accepted_player_id')==v['expected_player_id'] for v in labeled),'wrong_accepts_default_gates':sum(v['decision']=='matched' and v.get('accepted_player_id')!=v['expected_player_id'] for v in labeled),'held_or_ineligible':sum(v['decision']!='matched' for v in labeled)}
            report['models'][key]={'identity':model_identity(key),'enrollment_only_point':enrollment_operating_point(profiles) if key=='ecapa' else None,'load_seconds':load,'median_extraction_seconds':statistics.median(v['seconds'] for v in extractions),'trials':trials,'extractions':extractions,'summary':summaries}
            (destination/(key+'-private-features.json')).write_text(json.dumps(features),encoding='utf-8')
            print(json.dumps({'model':key,'load_seconds':round(load,3),'median_extraction_seconds':round(report['models'][key]['median_extraction_seconds'],3),'summary':summaries}),flush=True)
        finally:await engine.stop()
        (destination/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();asyncio.run(compare(args.output))
