import asyncio
import json

from test_conversations import ctx,activate,uid,drain
from test_speakers import speakers,wav
from test_table import checked


def capture(fixture,active,sequence=1,command=None,**extra):
    ctx,s,p,session=fixture
    metadata={'table_session_id':session['id'],'sequence':sequence,'source':'automatic',**extra}
    return ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':command or uid(),'capture':json.dumps(metadata)},content=wav(sequence+700))


def wait_recordings(ctx):
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait)


def install_suggestion(fixture):
    ctx,s,p,session=fixture
    with s.library.db.connect() as db:casting=dict(db.execute('SELECT * FROM session_castings WHERE session_id=?',(session['id'],)).fetchone())
    selection={'table_session_id':session['id'],'casting_id':casting['id'],'expected_casting_version':casting['version'],'role':'player_character'}
    calls=[]
    async def analyze(session_id,path):
        calls.append((session_id,path))
        return {'state':'matched','player_id':p['id'],'suggested_selection':selection,'model_id':s.identity,'calibration_id':None,'candidates':[]}
    s.analyze_capture=analyze
    s.validate_decision=lambda decision:True # This fixture tests orchestration, not biometric calibration.
    return selection,calls


def test_parallel_join_private_preview_acceptance_and_idempotency(speakers):
    ctx,s,p,session=speakers;client,app,*_=ctx
    selection,calls=install_suggestion(speakers);active=activate(ctx);command=uid()
    recording=checked(capture(speakers,active,command=command));wait_recordings(ctx)
    recording=app.state.conversations.recording(recording['id'])
    assert recording['state']=='review' and len(calls)==1
    speaker=recording['speaker'];assert speaker['version']==2
    assert speaker['decision']['preview']['private']['player_label']=='PRIVATE_HUMAN_CANARY'
    assert speaker['decision']['preview']['public']['name_known_to_npc'] is None
    assert not client.get(f"/api/characters/{ctx[2][0]['id']}/acquaintances").json() # preview has no side effects
    assert checked(capture(speakers,active,command=command))['id']==recording['id']
    assert capture(speakers,active,command=command,sequence=2).status_code==409
    path=f"/api/activations/{active['id']}/recordings/{recording['id']}/submit"
    body={'client_id':active['client_id'],'command_id':uid(),'text':'A complete player question.','use_speaker_suggestion':True,'expected_speaker_version':1}
    assert client.post(path,json=body).status_code==409
    body['expected_speaker_version']=2
    turn=checked(client.post(path,json=body));drain(ctx)
    assert turn['attribution']['method']=='voice_match' and turn['attribution']['selection']==selection
    assert checked(client.post(path,json=body))['id']==turn['id']
    assert not app.state.conversations.speaker_decision(recording['id'],{'state':'matched','suggested_selection':{}})
    config,history,text=ctx[4].calls[0]
    assert 'PRIVATE_' not in json.dumps(config)+json.dumps(history)
    assert config['speaker_context']['contact_ref']==turn['reply_to']


def test_captures_survive_interrupts_order_and_visible_backpressure(speakers):
    ctx,s,p,session=speakers;client,app,_,_,_,transcriber,*_=ctx
    _,calls=install_suggestion(speakers);active=activate(ctx)
    transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
    first=checked(capture(speakers,active,sequence=1));assert transcriber.started.is_set()
    assert len(calls)==1 # Speaker analysis ran while ASR was still gated.
    second=checked(capture(speakers,active,sequence=2))
    checked(client.post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':uid()}))
    assert app.state.conversations.recording(first['id'])['state']=='transcribing'
    assert app.state.conversations.recording(second['id'])['state']=='queued'
    client.portal.call(transcriber.gate.set);wait_recordings(ctx)
    state=checked(client.get('/api/coordinator/state',params={'client_id':active['client_id']}))
    assert [r['speaker']['capture_sequence'] for r in state['recordings']]==[1,2]
    # ctx turn_queue_limit defaults to four; completed reviews still occupy the
    # bounded durable table queue until explicitly submitted/discarded.
    checked(capture(speakers,active,sequence=3));wait_recordings(ctx)
    checked(capture(speakers,active,sequence=4));wait_recordings(ctx)
    assert capture(speakers,active,sequence=5).status_code==429
    checked(client.post(f"/api/activations/{active['id']}/recordings/{first['id']}/discard",json={'client_id':active['client_id']}))
    checked(capture(speakers,active,sequence=5));wait_recordings(ctx)


def test_playback_overlap_never_calls_matcher_and_scope_switch_holds_late_result(speakers):
    ctx,s,p,session=speakers;client,app,_,_,_,transcriber,*_=ctx
    selection,calls=install_suggestion(speakers);active=activate(ctx)
    echo=checked(capture(speakers,active,playback_active=True));wait_recordings(ctx)
    decision=app.state.conversations.recording(echo['id'])['speaker']['decision']
    assert decision['state']=='uncertain_echo' and not calls
    transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
    pending=checked(capture(speakers,active,sequence=2));activate(ctx,index=1)
    client.portal.call(transcriber.gate.set);wait_recordings(ctx)
    old=app.state.conversations.recording(pending['id']);assert old['state']=='failed' and 'retained' in old['error']
    assert not any(t['user_text'] for t in app.state.conversations.history(ctx[3][1]['id']))
    resumed=activate(ctx,index=0,client_id=active['client_id'],sequence=2)
    path=f"/api/activations/{resumed['id']}/recordings/{pending['id']}/retry"
    checked(client.post(path,json={'client_id':active['client_id']}));wait_recordings(ctx)
    retried=app.state.conversations.recording(pending['id']);assert retried['state']=='review' and retried['activation_id']==resumed['id']
    assert checked(client.post(path,json={'client_id':active['client_id']}))['id']==pending['id']


def test_anonymous_contact_projection_is_stable_and_never_uses_cluster_as_public_id(speakers):
    from rpg_platform.library import identifier,timestamp
    ctx,s,p,session=speakers;client=ctx[0];active=activate(ctx);cluster=identifier();now=timestamp()
    with s.library.transaction() as db:db.execute('INSERT INTO speaker_clusters(id,session_id,model_id,embedding_json,created_at,updated_at) VALUES (?,?,?,?,?,?)',(cluster,session['id'],s.identity,json.dumps([1.]+[0.]*255),now,now))
    selection={'table_session_id':session['id'],'anonymous_id':cluster,'role':'player_character'}
    turns=[]
    for i in range(2):
        turns.append(checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':uid(),'text':'Hello again, friend.','attribution':selection})));drain(ctx)
    assert turns[0]['reply_to']==turns[1]['reply_to'] and turns[0]['reply_to']!=cluster
    assert turns[1]['attribution']['public']['familiarity']=='heard_before'
    assert turns[1]['attribution']['private']['player_id'] is None


def test_capture_portability_and_conversation_delete_have_no_dangling_rows(speakers):
    from rpg_platform.portability import Portability,digest
    ctx,s,p,session=speakers;client,app,*_=ctx
    install_suggestion(speakers);active=activate(ctx)
    recording=checked(capture(speakers,active));wait_recordings(ctx)
    portability=Portability(s.library,s.settings.data_dir)
    raw=portability.export(p['campaign_id'],ctx[2][0]['id'])
    _,_,rows=portability.validate_import(raw)
    assert len(rows['recording_speakers'])==1 and len(rows['table_sessions'])==1 and len(rows['session_castings'])==1
    imported=portability.apply_import(raw,digest(raw));assert imported['campaign_id']!=p['campaign_id']
    checked(client.post(f"/api/activations/{active['id']}/deactivate",json={'client_id':active['client_id']}))
    checked(client.request('DELETE',f"/api/conversations/{active['conversation_id']}",json={'expected_version':1}))
    with s.library.db.connect() as db:
        assert not db.execute('SELECT 1 FROM recording_speakers WHERE recording_id=?',(recording['id'],)).fetchone()
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_unconfirmed_upload_recovery_requires_original_scope_and_reuses_command(speakers):
    ctx,s,p,session=speakers;client=ctx[0];install_suggestion(speakers)
    first=activate(ctx);command=uid();metadata={'table_session_id':session['id'],'sequence':81,'source':'automatic'}
    checked(client.post(f"/api/activations/{first['id']}/deactivate",json={'client_id':first['client_id']}))
    char=checked(client.get(f"/api/characters/{ctx[2][0]['id']}"));values={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')}
    from test_languages import change_language
    checked(change_language(client,char,'pt-BR'))
    active=activate(ctx,client_id=first['client_id'],sequence=2)
    assert active['config']['preferences']['language']=='pt-BR'
    args={'client_id':first['client_id'],'command_id':command,'capture':json.dumps(metadata),'origin_activation_id':first['id']}
    path=f"/api/activations/{active['id']}/recordings"
    accepted=checked(client.post(path,params=args,content=wav(891)));wait_recordings(ctx)
    repeated=checked(client.post(path,params=args,content=wav(891)));assert repeated['id']==accepted['id']
    assert repeated['speaker']['capture']['origin_activation_id']==first['id']
    assert repeated['speaker']['capture']['language']=='en' and ctx[5].languages[-1]=='en'
    wrong=activate(ctx,index=1,client_id=first['client_id'],sequence=3)
    assert client.post(f"/api/activations/{wrong['id']}/recordings",params=args,content=wav(891)).status_code==409
    with s.library.db.connect() as db:assert db.execute('SELECT count(*) FROM recordings').fetchone()[0]==1
