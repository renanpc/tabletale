import json
from test_live_speakers import speakers,capture,wait_recordings
from test_conversations import ctx,activate,uid,drain
from test_table import checked
from rpg_platform.portability import Portability

def test_unused_unidentified_field_preserves_nested_legacy_command_encoding():
    from rpg_platform.conversation_models import CorrectInput
    body={'client_id':uid(),'command_id':uid(),'expected_attempt':1,'expected_attribution_version':1,'attribution':{'table_session_id':uid(),'casting_id':uid(),'expected_casting_version':1,'anonymous_id':None,'role':'player_character'},'corrected_text':None,'reason':'GM correction','later_turns':'keep_heard','confirm_retcon':True}
    assert CorrectInput.model_validate(body).model_dump(mode='json')==body

def unknown(speakers):
    ctx,service,_,session=speakers
    async def uncertain(*args,**kwargs):return {'state':'uncertain','reason':'No usable voice evidence. Select manually.','candidates':[]}
    service.analyze_capture=uncertain
    active=activate(ctx);recording=checked(capture(speakers,active));wait_recordings(ctx)
    return ctx,active,ctx[1].state.conversations.recording(recording['id']),session

def test_unidentified_source_is_explicit_scoped_private_and_idempotent(speakers):
    ctx,active,recording,session=unknown(speakers);client,app=ctx[:2]
    selection={'table_session_id':session['id'],'unidentified_id':recording['id'],'role':'player_character'}
    preview=checked(client.post('/api/table-attribution/preview',json={'npc_id':active['character_id'],'selection':selection}))
    assert preview['method']=='manual_unidentified' and preview['public']['name_known_to_npc'] is None
    with app.state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM npc_contacts').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM speaker_clusters').fetchone()[0]==0
    path=f"/api/activations/{active['id']}/recordings/{recording['id']}/submit"
    body={'client_id':active['client_id'],'command_id':uid(),'text':'What is the job?','attribution':selection}
    turn=checked(client.post(path,json=body));drain(ctx)
    assert turn['attribution']['method']=='manual_unidentified'
    assert turn['recording_id']==recording['id']
    assert turn['attribution']['public']['name_known_to_npc'] is None
    assert checked(client.post(path,json=body))['id']==turn['id']
    assert client.post(path,json={**body,'attribution':{**selection,'role':'gm_narration'}}).status_code==409
    assert 'PRIVATE_' not in json.dumps(ctx[4].calls)
    with app.state.db.connect() as db:assert db.execute('SELECT count(*) FROM speaker_clusters').fetchone()[0]==0
    other=ctx[2][1]['id']
    assert client.post('/api/table-attribution/preview',json={'npc_id':other,'selection':selection}).status_code==422
    assert client.post('/api/table-attribution/preview',json={'npc_id':active['character_id'],'selection':{**selection,'unidentified_id':uid()}}).status_code==422
    package=Portability(app.state.library,app.state.settings.data_dir)
    exported=package.export(session['campaign_id'],include_audio=True,include_biometrics=False)
    preview=package.preview(exported)
    imported=package.apply_import(exported,preview['sha256'])
    assert imported['campaign_id']!=session['campaign_id']

def test_unidentified_choice_cannot_reuse_a_different_recording(speakers):
    ctx,active,first,session=unknown(speakers)
    second=checked(capture(speakers,active,sequence=2));wait_recordings(ctx)
    response=ctx[0].post(f"/api/activations/{active['id']}/recordings/{second['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':'A different utterance.','attribution':{'table_session_id':session['id'],'unidentified_id':first['id'],'role':'player_character'}})
    assert response.status_code==422
    assert ctx[1].state.conversations.recording(second['id'])['turn_id'] is None
