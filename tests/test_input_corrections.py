import asyncio
import json

from test_conversations import ctx,activate,drain,uid,assign_voice
from test_table import table,checked,speak


def second_cast(ctx,session):
    client=ctx[0];campaign=ctx[2][0]['campaign_id']
    player=checked(client.post(f'/api/campaigns/{campaign}/players',json={'label':'SECOND_PRIVATE_PLAYER'}))
    pc=checked(client.post(f'/api/campaigns/{campaign}/player-characters',json={'name':'SECOND_PRIVATE_PC'}))
    cast=checked(client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}))
    return {'table_session_id':session['id'],'casting_id':cast['id'],'expected_casting_version':cast['version'],'role':'player_character'}


def correction(client,active,turn,selection=None,**extra):
    body={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':turn['attempt'],'expected_attribution_version':turn['attribution_version'],'attribution':selection,'reason':'PRIVATE_CORRECTION_REASON','confirm_retcon':True,**extra}
    return client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/correct-input",json=body),body


def test_speaker_correction_preserves_heard_audio_and_requires_explicit_retry(ctx):
    client,app,*_=ctx;_,_,session,_,selection=table(ctx);other=second_cast(ctx,session);assign_voice(ctx)
    active=activate(ctx);turn=checked(speak(ctx,active,selection));drain(ctx);client.portal.call(app.state.speech.queue.join);turn=app.state.conversations.turn(turn['id'])
    chunk=turn['audio_chunks'][0]
    checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':chunk['chunk_id'],'seconds':chunk['duration_seconds'],'complete':True}))
    before=app.state.conversations.turn(turn['id']);calls=len(ctx[4].calls)
    response,body=correction(client,active,before,other);changed=checked(response)['turn']
    assert changed['state']=='interrupted' and changed['attribution_version']==2 and changed['reply_to']!=before['reply_to']
    assert changed['assistant_text']==before['assistant_text'] and changed['audio_chunks']==before['audio_chunks']
    assert len(ctx[4].calls)==calls and not app.state.conversations.can_output(turn['id'])
    audit=checked(client.get(f"/api/turns/{turn['id']}/input-corrections"));assert len(audit)==1
    assert audit[0]['before']['attribution']['private']['player_label']=='PRIVATE_HUMAN_CANARY'
    assert audit[0]['before']['audio_chunks'][0]['playback_complete']
    assert audit[0]['playback_receipts'][0]['playback_complete']
    assert audit[0]['after']['attribution']['private']['player_label']=='SECOND_PRIVATE_PLAYER'
    repeated=checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/correct-input",json=body));assert not repeated['created']
    assert correction(client,active,before,selection)[0].status_code==409
    checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert len(ctx[4].calls)==calls+1
    assert ctx[4].calls[-1][0]['speaker_context']['contact_ref']==changed['reply_to']
    assert 'PRIVATE_' not in json.dumps(ctx[4].calls[-1])
    assert app.state.conversations.turn(turn['id'])['attempt']==2


def test_inflight_reply_cancels_without_automatic_regeneration_or_self_training(ctx):
    client,app,_,_,language,*_=ctx;_,_,session,_,selection=table(ctx);other=second_cast(ctx,session)
    language.gate=asyncio.Event();language.started=asyncio.Event();active=activate(ctx)
    turn=checked(speak(ctx,active,selection));assert language.started.is_set();current=app.state.conversations.turn(turn['id'])
    response,_=correction(client,active,current,other);checked(response);drain(ctx)
    after=app.state.conversations.turn(turn['id']);assert after['assistant_text']=='' and after['state']=='interrupted' and len(language.calls)==1
    with app.state.db.connect() as db:assert db.execute('SELECT count(*) FROM speaker_enrollments').fetchone()[0]==0


def test_older_input_correction_policy_preserves_later_heard_reply_and_excludes_future_from_retry(ctx):
    client,app,*_=ctx;_,_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    first=checked(speak(ctx,active,selection,'First line.'));drain(ctx)
    second=checked(speak(ctx,active,selection,'Later line.'));drain(ctx)
    before=app.state.conversations.turn(second['id'])
    checked(correction(client,active,app.state.conversations.turn(first['id']),other)[0])
    kept=app.state.conversations.turn(second['id']);assert kept['assistant_text']==before['assistant_text'] and kept['state']=='completed'
    assert kept['context']['input_correction_dependency']['policy']=='keep_heard'
    checked(client.post(f"/api/activations/{active['id']}/turns/{first['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    history=ctx[4].calls[-1][1]
    # Its own earlier delivered reply remains evidence; future input stays out.
    assert len(history)==1 and history[0]['id']==first['id'] and history[0]['user_text']==''
    assert 'Later line.' not in json.dumps(history) and second['id'] not in json.dumps(history)
    third=checked(speak(ctx,active,selection,'Third line.'));drain(ctx)
    checked(correction(client,active,app.state.conversations.turn(first['id']),selection,later_turns='invalidate_replies')[0])
    assert app.state.conversations.turn(third['id'])['state']=='interrupted'


def test_transcript_correction_keeps_original_asr_and_original_acceptance_idempotent(ctx):
    from test_live_speakers import wait_recordings
    from test_speakers import wav
    client,app,*_=ctx;_,_,_,_,selection=table(ctx);active=activate(ctx)
    recording=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid()},content=wav(22)));wait_recordings(ctx)
    body={'client_id':active['client_id'],'command_id':uid(),'text':'Meu nome é Alaric.','attribution':selection}
    path=f"/api/activations/{active['id']}/recordings/{recording['id']}/submit";turn=checked(client.post(path,json=body));drain(ctx);turn=app.state.conversations.turn(turn['id'])
    changed=checked(correction(client,active,turn,corrected_text='Meu nome é Álaric.')[0])['turn']
    assert changed['original_transcript']==turn['original_transcript'] and changed['user_text']=='Meu nome é Álaric.'
    assert checked(client.post(path,json=body))['id']==turn['id']
    ooc={**selection,'role':'out_of_character'}
    result=checked(correction(client,active,changed,ooc)[0])['turn'];assert result['state']=='completed' and not app.state.conversations.can_output(turn['id'])


def test_correction_audit_round_trip_keeps_original_and_current_roster_and_deletes_cleanly(ctx):
    from rpg_platform.portability import Portability,digest
    client,app,*_=ctx;_,_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    turn=checked(speak(ctx,active,selection));drain(ctx)
    checked(correction(client,active,app.state.conversations.turn(turn['id']),other)[0])
    packages=Portability(app.state.library,app.state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id'])
    _,_,rows=packages.validate_import(raw);assert len(rows['campaign_players'])==2 and len(rows['input_corrections'])==1
    result=packages.apply_import(raw,digest(raw))
    with app.state.db.connect() as db:
        imported=db.execute('SELECT c.* FROM input_corrections c JOIN conversation_turns t ON t.id=c.turn_id JOIN characters n ON n.id=t.character_id WHERE n.campaign_id=?',(result['campaign_id'],)).fetchone()
        before=json.loads(imported['before_json']);after=json.loads(imported['after_json'])
        assert before['id']!=turn['id'] and before['attribution']['private']['casting_id']!=selection['casting_id']
        assert after['attribution']['private']['casting_id']!=other['casting_id']
    checked(client.post(f"/api/activations/{active['id']}/deactivate",json={'client_id':active['client_id']}))
    checked(client.request('DELETE',f"/api/conversations/{active['conversation_id']}",json={'expected_version':1}))
    with app.state.db.connect() as db:
        assert not db.execute('SELECT 1 FROM input_corrections WHERE turn_id=?',(turn['id'],)).fetchone()
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
