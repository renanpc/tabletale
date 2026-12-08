import io
import asyncio
import json
import sqlite3

import numpy as np
import pytest
import soundfile as sf

from rpg_platform.library import LibraryError
from rpg_platform.portability import Portability, unpack
from rpg_platform.speaker_matching import calibrate, decide, unit_vector
from test_conversations import ctx,assign_voice,activate,submit,drain
from test_table import table, checked


def wav(seed=1):
    out=io.BytesIO();sf.write(out,.12*np.sin(np.arange(16000*9)*(seed+1)*.021),16000,format='WAV');return out.getvalue()


def vector(index):
    result=[0.]*256;result[index]=1.;return result


class Speaker:
    state='ready';detail='Deterministic test engine';metadata={}
    def __init__(self,identity):self.identity=identity;self.next=vector(0);self.calls=0
    async def prepare(self):pass
    async def stop(self):pass
    async def embed(self,path,min_voiced_seconds=1.5):
        self.calls+=1
        return {'eligible':True,'embedding':self.next,'windows':[self.next]*3,'quality':{'duration_seconds':9,'voiced_seconds':8},'metadata':{'model_id':self.identity},'elapsed_seconds':.01}


@pytest.fixture
def speakers(ctx):
    s=ctx[1].state.speakers;s.engine=Speaker(s.identity)
    player,pc,session,casting,selection=table(ctx)
    return ctx,s,player,session


def enroll(fixture,player,index=0,start=0):
    ctx,s,_,_=fixture;client=ctx[0];s.engine.next=vector(index)
    ids=[checked(client.post(f"/api/players/{player['id']}/speaker-enrollments",content=wav(start+i)))['id'] for i in range(3)]
    profile=checked(client.post(f"/api/players/{player['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':0,'confirm_speaker':True}))
    return ids,profile


def probe(fixture,index,expected=None,split='calibration',seed=20):
    ctx,s,_,session=fixture;s.engine.next=vector(index)
    return checked(ctx[0].post(f"/api/table-sessions/{session['id']}/speaker-probes?split={split}"+(f'&expected_player_id={expected}' if expected else ''),content=wav(seed)))


def test_confirmation_quality_versions_private_listing_and_deletion(speakers):
    ctx,s,p,session=speakers;client=ctx[0]
    ids,profile=enroll(speakers,p)
    response=client.post(f"/api/players/{p['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':0,'confirm_speaker':True})
    assert response.status_code==409
    listed=checked(client.get(f"/api/campaigns/{p['campaign_id']}/speaker-enrollment"))
    assert len(listed['samples'])==3 and listed['profiles'][0]['version']==1
    assert not any(key in json.dumps(listed) for key in ['embedding','original_path','normalized_path'])
    assert not client.get(f"/api/characters/{ctx[2][0]['id']}/acquaintances").json()
    assert client.post(f"/api/players/{p['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':1,'confirm_speaker':False}).status_code==422
    assert client.post(f"/api/players/{p['id']}/speaker-enrollments",content=wav(0)).status_code==409
    paths=list((s.settings.data_dir/'assets/speaker-enrollment').iterdir());assert len(paths)==6
    assert client.request('DELETE',f"/api/players/{p['id']}/speaker-profile",json={'expected_version':2,'confirm_delete':True}).status_code==409
    checked(client.request('DELETE',f"/api/players/{p['id']}/speaker-profile",json={'expected_version':1,'confirm_delete':True}))
    assert not any(path.exists() for path in paths)
    assert s.list(p['campaign_id'])['samples']==[]
    assert client.get(f"/api/campaigns/{p['campaign_id']}/table-roster").json()['players'][0]['id']==p['id']


def test_calibrated_open_set_blind_to_expected_label_and_profile_invalidation(speakers):
    ctx,s,p,session=speakers;client=ctx[0];campaign=p['campaign_id'];sid=session['id']
    ids,profile=enroll(speakers,p)
    other=checked(client.post(f'/api/campaigns/{campaign}/players',json={'label':'Second private person'}))
    checked(client.post(f'/api/table-sessions/{sid}/castings',json={'player_id':other['id']}))
    enroll(speakers,other,1,5)
    test=probe(speakers,0,other['id'],'held_out',30) # deliberately wrong evaluation label
    path=f'/api/table-sessions/{sid}/speaker-identification'
    assert checked(client.post(path,json={'probe_id':test['id']}))['matching_basis']=='enrolled-voices-v1'
    probes=[]
    for i,(index,expected) in enumerate([(0,p['id']),(0,p['id']),(1,other['id']),(1,other['id']),(2,None),(2,None)]):probes.append(probe(speakers,index,expected,seed=50+i)['id'])
    result=checked(client.post(f'/api/table-sessions/{sid}/speaker-calibration',json={'probe_ids':probes}))
    assert result['metrics']['known_coverage']==1 and result['metrics']['false_matches']==0 and not result['metrics']['release_quality_proven']
    match=checked(client.post(path,json={'probe_id':test['id']}));assert match['state']=='matched' and match['player_id']==p['id']
    with s.library.db.connect() as db:source=s.settings.data_dir/db.execute('SELECT normalized_path FROM speaker_probes WHERE id=?',(test['id'],)).fetchone()[0]
    s.engine.next=vector(0);decision=client.portal.call(s.analyze_capture,sid,source)
    assert decision['suggested_selection']['casting_id'] and s.validate_decision(decision)
    guest=probe(speakers,2,split='held_out',seed=70)
    unknown=checked(client.post(path,json={'probe_id':guest['id']}));assert unknown['state']=='unknown' and unknown['player_id'] is None
    assert checked(client.post(path,json={'probe_id':guest['id']}))['anonymous_id']==unknown['anonymous_id']
    assert client.post(f'/api/table-sessions/{sid}/speaker-calibration',json={'probe_ids':probes[:-1]+[test['id']]}).status_code==422
    # New active revision invalidates the old decision; default matching remains available.
    checked(client.post(f"/api/players/{p['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':1,'confirm_speaker':True}))
    assert checked(client.post(path,json={'probe_id':test['id']}))['matching_basis']=='enrolled-voices-v1'
    assert not s.validate_decision(decision)


def test_audio_boundaries_failed_extraction_and_sample_separation(speakers):
    ctx,s,p,session=speakers;client=ctx[0];path=f"/api/players/{p['id']}/speaker-enrollments"
    assert client.post(path,content=b'not an audio file').status_code==422
    assert client.post(path,content=b'x'*(8*1024*1024+1)).status_code==413
    clip=checked(client.post(path,content=wav(91)))
    assert client.post(f"/api/table-sessions/{session['id']}/speaker-probes?split=calibration",content=wav(91)).status_code==409
    assert len(list((s.settings.data_dir/'assets/speaker-enrollment').iterdir()))==2
    s.engine.identity='another-model'
    assert client.post(path,content=wav(92)).status_code==503
    assert len(list((s.settings.data_dir/'assets/speaker-enrollment').iterdir()))==2
    ids=[clip['id']]*3
    assert client.post(f"/api/players/{p['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':0,'confirm_speaker':True}).status_code==422


def test_biometric_export_opt_in_import_remapping_and_redacted_backup(speakers,tmp_path):
    ctx,s,p,session=speakers;client=ctx[0];enroll(speakers,p)
    portability=Portability(s.library,s.settings.data_dir)
    raw=portability.export(p['campaign_id']);manifest,files=unpack(raw);rows=json.loads(files['records.json'])
    assert not manifest['includes_biometrics'] and not rows['speaker_enrollments'] and not rows['speaker_profiles']
    assert not any('speaker-enrollment' in name for name in files)
    explicit=portability.export(p['campaign_id'],include_biometrics=True)
    manifest,files,rows=portability.validate_import(explicit);assert len(rows['speaker_enrollments'])==3
    imported=portability.apply_import(explicit, __import__('hashlib').sha256(explicit).hexdigest())
    new=s.list(imported['campaign_id']);assert len(new['samples'])==3 and new['profiles'][0]['player_id']!=p['id']
    with s.library.db.connect() as db:
        new_profile=new['profiles'][0];revision=db.execute('SELECT * FROM speaker_profile_revisions WHERE id=?',(new_profile['active_revision_id'],)).fetchone()
        assert set(json.loads(revision['sample_ids_json']))=={r['id'] for r in new['samples']}
    redacted=portability.backup(include_biometrics=False);dest=tmp_path/'restored-private'
    Portability.restore(redacted,dest)
    with sqlite3.connect(dest/'platform.sqlite3') as db:assert db.execute('SELECT count(*) FROM speaker_enrollments').fetchone()[0]==0
    assert not (dest/'assets/speaker-enrollment').exists()
    assert s.list(p['campaign_id'])['samples'] # redaction never mutates the source


def test_open_set_ties_mixed_windows_invalid_vectors_and_insufficient_calibration():
    profiles=[{'id':str(i),'player_id':str(i),'revision_id':'r','samples':[{'tag':'natural','embedding':v}]} for i,v in enumerate([[1.,0.],[0.,1.]])]
    assert decide([.71,.71],profiles,.6,.1)['state']=='uncertain'
    assert decide([1.,0.],profiles,.7,.1,[[1.,0.],[0.,1.]])['state']=='uncertain'
    assert decide([-1.,0.],profiles,.7,.1)['state']=='unknown'
    with pytest.raises(LibraryError):unit_vector([float('nan'),0.])
    with pytest.raises(LibraryError):calibrate(profiles,[])


def test_calibration_coverage_and_operating_point_include_runtime_window_abstention():
    profiles=[{'id':str(i),'player_id':str(i),'revision_id':'r','samples':[{'tag':'natural','embedding':v}]} for i,v in enumerate([[1.,0.,0.],[0.,1.,0.]])]
    probes=[{'expected_player_id':str(i),'embedding':v,'windows':[v]*3} for i,v in enumerate([[1.,0.,0.],[0.,1.,0.]]) for _ in range(2)]
    probes += [{'expected_player_id':None,'embedding':[0.,0.,1.],'windows':[[0.,0.,1.]]*3} for _ in range(2)]
    probes[0]['windows']=[[0.,1.,0.]]*3
    result=calibrate(profiles,probes);outcomes=[decide(p['embedding'],profiles,result['threshold'],result['margin'],p['windows']) for p in probes]
    assert result['metrics']['known_coverage']==.75 and result['metrics']['correct_matches']==3
    assert sum(o['state']=='matched' for o in outcomes)==result['metrics']['accepted']==3
    for p in probes[:4]:p['windows']=[profiles[1-int(p['expected_player_id'])]['samples'][0]['embedding']]*3
    with pytest.raises(LibraryError,match='cannot safely separate'):calibrate(profiles,probes)


def test_api_calibration_uses_saved_windows_and_old_protocol_requires_recalibration(speakers):
    ctx,s,p,session=speakers;client=ctx[0];sid=session['id'];enroll(speakers,p)
    other=checked(client.post(f"/api/campaigns/{p['campaign_id']}/players",json={'label':'Other private player'}));checked(client.post(f'/api/table-sessions/{sid}/castings',json={'player_id':other['id']}));enroll(speakers,other,1,5)
    known=[probe(speakers,i,player,seed=400+j)['id'] for j,(i,player) in enumerate([(0,p['id']),(0,p['id']),(1,other['id']),(1,other['id'])])];guests=[probe(speakers,2,seed=410+j)['id'] for j in range(2)]
    with s.library.transaction() as db:
        for index,rid in enumerate(known):db.execute('UPDATE speaker_probes SET windows_json=? WHERE id=?',(json.dumps([vector(1-index//2)]*3),rid))
    path=f'/api/table-sessions/{sid}/speaker-calibration';assert client.post(path,json={'probe_ids':known+guests}).status_code==409
    with s.library.transaction() as db:
        for index,rid in enumerate(known):db.execute('UPDATE speaker_probes SET windows_json=? WHERE id=?',(json.dumps([vector(index//2)]*3),rid))
    calibrated=checked(client.post(path,json={'probe_ids':known+guests}));assert calibrated['metrics']['known_coverage']==1
    with s.library.db.connect() as db:source=s.settings.data_dir/db.execute('SELECT normalized_path FROM speaker_probes WHERE id=?',(known[0],)).fetchone()[0]
    s.engine.next=vector(0);decision=client.portal.call(s.analyze_capture,sid,source);assert s.validate_decision(decision)
    with s.library.transaction() as db:
        metrics={k:v for k,v in calibrated['metrics'].items() if k!='protocol_version'};db.execute('UPDATE speaker_calibrations SET metrics_json=? WHERE id=?',(json.dumps(metrics),calibrated['id']))
    result=checked(client.post(f'/api/table-sessions/{sid}/speaker-identification',json={'probe_id':known[0]}));assert result['matching_basis']=='enrolled-voices-v1' and not s.validate_decision(decision)
    assert s.list(p['campaign_id'])['profiles'] # Existing vectors are not deleted.


def test_npc_reference_and_generated_audio_never_enroll_a_player(speakers):
    ctx,s,p,_=speakers;client,app,*_=ctx
    assign_voice(ctx)
    with app.state.db.connect() as db:asset=dict(db.execute('SELECT * FROM voice_assets').fetchone())
    path=f"/api/players/{p['id']}/speaker-enrollments"
    assert client.post(path,content=(s.settings.data_dir/asset['original_path']).read_bytes()).status_code==422
    active=activate(ctx);submit(ctx,active);drain(ctx);client.portal.call(app.state.speech.queue.join)
    with app.state.db.connect() as db:artifact=db.execute('SELECT artifact_path,metadata_json FROM speech_jobs WHERE artifact_path IS NOT NULL').fetchone()
    assert json.loads(artifact['metadata_json'])['artifact_sha256']
    assert client.post(path,content=(s.settings.data_dir/artifact['artifact_path']).read_bytes()).status_code==422
    decision=client.portal.call(s.analyze_capture,ctx[0].get(f"/api/campaigns/{p['campaign_id']}/table-roster").json()['sessions'][0]['id'],s.settings.data_dir/artifact['artifact_path'])
    assert decision['state']=='excluded_echo' and not decision.get('anonymous_id')
    assert s.engine.calls==0


def test_missing_speaker_runtime_keeps_manual_dialogue_available(speakers):
    from dataclasses import replace
    from rpg_platform.speaker_engine import ProcessSpeakerEngine
    ctx,s,p,_=speakers;client=ctx[0]
    s.engine=ProcessSpeakerEngine(replace(s.settings,speaker_python=s.settings.data_dir/'not-installed.exe'))
    response=client.post('/api/speaker-engine/prepare');assert response.status_code==503 and 'manual attribution' in response.text
    active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    assert ctx[1].state.conversations.turn(turn['id'])['state']=='completed'


def test_bounded_serial_worker_and_failure_cleanup(speakers):
    from dataclasses import replace
    ctx,s,p,_=speakers;client=ctx[0];s.settings=replace(s.settings,speaker_queue_limit=2)
    async def queue_check():
        gate=asyncio.Event();active=0;maximum=0
        async def prepare():
            nonlocal active,maximum
            active+=1;maximum=max(maximum,active)
            try:await gate.wait()
            finally:active-=1
        s.engine.prepare=prepare
        tasks=[asyncio.create_task(s.prepare()) for _ in range(2)]
        await asyncio.sleep(.01)
        with pytest.raises(LibraryError) as error:await s.prepare()
        assert error.value.status==429 and s.pending==2
        gate.set();await asyncio.gather(*tasks)
        assert maximum==1 and s.pending==0
    client.portal.call(queue_check)
    async def fail(*args,**kwargs):raise RuntimeError('Test worker crash')
    s.engine.embed=fail
    response=client.post(f"/api/players/{p['id']}/speaker-enrollments",content=wav(201))
    assert response.status_code==503 and 'manual attribution' in response.text
    assert not list((s.settings.data_dir/'assets/speaker-enrollment').iterdir())
    assert not s.list(p['campaign_id'])['samples']
