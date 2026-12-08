import asyncio
import copy
import json

from test_conversations import ctx,activate,drain,uid,assign_voice,submit
from test_table import table,checked
from test_input_groups import group,member
from test_input_corrections import second_cast,correction


def pending(ctx,active):return checked(ctx[0].get(f"/api/conversations/{active['conversation_id']}/pending-inputs"))


def settings(ctx,active,mode,close_ms=600):
    old=pending(ctx,active)['settings']
    return checked(ctx[0].put(f"/api/conversations/{active['conversation_id']}/reply-settings",json={'expected_version':old['version'],'mode':mode,'close_ms':close_ms}))


def interrupt(ctx,active):return checked(ctx[0].post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':uid()}))


def answer(ctx,active,command=None):
    body={'client_id':active['client_id'],'command_id':command or uid()}
    return ctx[0].post(f"/api/activations/{active['id']}/answer-pending",json=body),body


def resolve(ctx,active,source,action='dismissed'):
    return ctx[0].post(f"/api/activations/{active['id']}/inputs/{source['source_id']}/resolve",json={'client_id':active['client_id'],'command_id':uid(),'expected_source_revision':source['revision'],'action':action,'reason':'PRIVATE_GM_RESOLUTION_REASON','confirm':True})


def test_interrupted_a_then_collected_b_c_are_all_in_one_reply_without_duplicate_identity(ctx):
    *_,session,_,a=table(ctx);b=second_cast(ctx,session);c=second_cast(ctx,session);active=activate(ctx);language=ctx[4]
    async def gate():language.gate=asyncio.Event();language.started=asyncio.Event()
    ctx[0].portal.call(gate)
    first=checked(group(ctx,active,[member('What do you pay?',a)])[0]);ctx[0].portal.call(language.started.wait)
    interrupt(ctx,active);settings(ctx,active,'paused')
    second=checked(group(ctx,active,[member('Where is the wagon going?',b)])[0]);third=checked(group(ctx,active,[member('When should we leave?',c)])[0])
    sources=pending(ctx,active)['sources'];assert [s['source_id'] for s in sources]==[first['id'],second['id'],third['id']]
    result,body=answer(ctx,active);reply=checked(result);ctx[0].portal.call(language.gate.set);drain(ctx)
    config,history,text=language.calls[-1]
    assert text=='What do you pay?\nWhere is the wagon going?\nWhen should we leave?'
    assert len({m['speaker']['contact_ref'] for m in config['group_utterances']})==3
    assert config['carried_input'] and len(config['allowed_reply_contacts'])==3
    assert 'PRIVATE_' not in json.dumps(language.calls)
    assert not pending(ctx,active)['sources']
    assert checked(ctx[0].post(f"/api/activations/{active['id']}/answer-pending",json=body))['id']==reply['id']
    assert len(language.calls)==2
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM npc_contacts').fetchone()[0]==3
        assert db.execute('SELECT sum(accepted_count) FROM npc_contacts').fetchone()[0]==3
        assert db.execute('SELECT count(*) FROM reply_source_snapshots WHERE reply_turn_id=?',(reply['id'],)).fetchone()[0]==3


def test_generated_voice_is_not_delivered_until_all_complete_chunks_are_confirmed(ctx):
    *_,selection=table(ctx);assign_voice(ctx);active=activate(ctx)
    first=checked(group(ctx,active,[member('What do you pay?',selection)])[0]);drain(ctx);first=ctx[1].state.conversations.turn(first['id'])
    assert len(pending(ctx,active)['sources'])==1
    clip=first['audio_chunks'][0]
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{first['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':.4,'complete':False}))
    assert len(pending(ctx,active)['sources'])==1
    second=checked(group(ctx,active,[member('Where is the wagon going?',selection)])[0]);drain(ctx)
    assert ctx[1].state.conversations.turn(first['id'])['state']=='interrupted'
    assert ctx[4].calls[-1][2]=='What do you pay?\nWhere is the wagon going?'
    second=ctx[1].state.conversations.turn(second['id'])
    for clip in second['audio_chunks']:checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{second['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':clip['duration_seconds'],'complete':True}))
    assert not pending(ctx,active)['sources']


def test_dismiss_and_reopen_use_new_delivery_epoch_and_preserve_name_evidence(ctx):
    *_,selection=table(ctx);active=activate(ctx);settings(ctx,active,'paused')
    original=checked(group(ctx,active,[member('My name is Mira. What do you pay?',selection)])[0])
    source=pending(ctx,active)['sources'][0];checked(resolve(ctx,active,source))
    assert not pending(ctx,active)['sources'] and not ctx[4].calls
    checked(resolve(ctx,active,source,'reopened'));checked(answer(ctx,active)[0]);drain(ctx)
    assert not pending(ctx,active)['sources']
    checked(resolve(ctx,active,source,'reopened'));assert len(pending(ctx,active)['sources'])==1
    checked(answer(ctx,active)[0]);drain(ctx)
    with ctx[1].state.db.connect() as db:
        assert db.execute("SELECT count(*) FROM identity_events WHERE kind='self_introduction'").fetchone()[0]==1
        assert db.execute('SELECT accepted_count FROM npc_contacts').fetchone()[0]==1
    assert 'PRIVATE_GM_RESOLUTION_REASON' not in json.dumps(ctx[4].calls)


def test_text_reply_is_delivered_and_reply_only_heard_text_remains_in_history(ctx):
    active=activate(ctx);settings(ctx,active,'paused');first=submit(ctx,active,'What is your goal?')
    checked(answer(ctx,active)[0]);drain(ctx);assert not pending(ctx,active)['sources']
    settings(ctx,active,'immediate');submit(ctx,active,'What happens next?');drain(ctx)
    assert any(h['assistant_text'] for h in ctx[4].calls[-1][1])


def test_retry_retains_earlier_heard_chunk_context_and_late_receipt_delivery(ctx):
    assign_voice(ctx);active=activate(ctx);first=submit(ctx,active,'What do you pay?');drain(ctx)
    first=ctx[1].state.conversations.turn(first['id']);clip=first['audio_chunks'][0]
    # Keep one full sentence as heard, leave a later chunk unconfirmed.
    with ctx[1].state.library.transaction() as db:
        envelope=json.loads(db.execute('SELECT envelope_json FROM turn_audio_chunks WHERE id=?',(clip['chunk_id'],)).fetchone()[0])
        envelope.update(text='Aye. ',text_start=0,text_end=5)
        db.execute('UPDATE turn_audio_chunks SET envelope_json=? WHERE id=?',(json.dumps(envelope),clip['chunk_id']))
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{first['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':1,'complete':True}))
    interrupt(ctx,active)
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{first['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert any(h['assistant_text']=='Aye. ' and h['user_text']=='' for h in ctx[4].calls[-1][1])
    latest=ctx[1].state.conversations.turn(first['id'])
    interrupt(ctx,active)
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{first['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':2}));drain(ctx)
    # The receipt for attempt 2 arrives after attempt 3 has already started.
    for c in latest['audio_chunks']:checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{first['id']}/playback",json={'client_id':active['client_id'],'chunk_id':c['chunk_id'],'seconds':c['duration_seconds'],'complete':True}))
    assert not pending(ctx,active)['sources']


def test_reply_ledger_package_roundtrip_and_delete_with_resolution_audit(ctx,tmp_path):
    from test_portability import service
    from rpg_platform.portability import Portability,digest,unpack,pack,TABLES_V16
    from rpg_platform.library import LibraryError
    import pytest
    active=activate(ctx);settings(ctx,active,'paused');submit(ctx,active,'What do you pay?')
    source=pending(ctx,active)['sources'][0];checked(resolve(ctx,active,source));checked(resolve(ctx,active,source,'reopened'))
    checked(answer(ctx,active)[0]);drain(ctx)
    raw=service(ctx).export(ctx[2][0]['campaign_id']);preview=service(ctx).preview(raw)
    assert preview['counts']['reply_source_snapshots']==1 and preview['counts']['reply_delivery_events']==1 and preview['counts']['input_resolution_events']==2
    result=service(ctx).apply_import(raw,digest(raw));chars=checked(ctx[0].get(f"/api/campaigns/{result['campaign_id']}/characters"));npc=next(c for c in chars if c['name']=='Gundren')
    conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0]
    assert not checked(ctx[0].get(f"/api/conversations/{conv['id']}/pending-inputs"))['sources']
    checked(ctx[0].request('DELETE',f"/api/conversations/{conv['id']}",json={'expected_version':conv['version']}))
    manifest,files=unpack(raw);records=json.loads(files['records.json']);records['reply_source_snapshots'][0]['projection_json']=json.dumps({'members':[{'speaker':{'role':'gm_narration','private_player':'PRIVATE_LEAK'},'text':'Question'}],'is_group':False});files['records.json']=json.dumps(records).encode()
    with pytest.raises(LibraryError):service(ctx).preview(pack({'kind':'campaign','name':'Invalid'},files))
    # A schema-16 package upgrades without inventing delivered coverage.
    manifest,files=unpack(raw);records={k:v for k,v in json.loads(files['records.json']).items() if k in TABLES_V16};[r.pop('language',None) for r in records['campaigns']];files['records.json']=json.dumps(records).encode()
    import io,zipfile
    from legacy_model_packages import without_model_configuration
    without_model_configuration(records);files['records.json']=json.dumps(records).encode()
    current=pack({'kind':'campaign','name':'Old'},files);old=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(current)) as archive,zipfile.ZipFile(old,'w') as dest:
        for name in archive.namelist():
            data=archive.read(name)
            if name=='manifest.json':value=json.loads(data);value['schema_version']=16;data=json.dumps(value).encode()
            dest.writestr(name,data)
    assert service(ctx).preview(old.getvalue())['counts']['reply_delivery_events']==0
    restored=tmp_path/'restored';Portability.restore(service(ctx).backup(),restored)


def test_window_coalesces_queued_automatic_inputs_but_explicit_close_is_immediate(ctx):
    *_,selection=table(ctx);active=activate(ctx);settings(ctx,active,'window',close_ms=400)
    values=[]
    for text in ['Question A?','Question B?','Question C?']:
        body={'client_id':active['client_id'],'command_id':uid(),'members':[member(text,selection)],'close_now':False}
        values.append(checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body)))
    drain(ctx)
    assert len(ctx[4].calls)==1 and ctx[4].calls[0][2]=='Question A?\nQuestion B?\nQuestion C?'
    assert not pending(ctx,active)['sources']


def test_window_holds_received_unreviewed_capture_until_explicit_close(ctx):
    *_,selection=table(ctx);active=activate(ctx);settings(ctx,active,'window',close_ms=100)
    recording=checked(ctx[0].post(f"/api/activations/{active['id']}/recordings?client_id={active['client_id']}&command_id={uid()}",content=b'original audio'))
    async def finish_recordings():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(finish_recordings)
    checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':[member('What do you pay?',selection)],'close_now':False}))
    ctx[0].portal.call(asyncio.sleep,.25)
    assert not ctx[4].calls and ctx[1].state.coordinator.status()['phase']=='waiting_input'
    checked(answer(ctx,active)[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='What do you pay?'
    assert ctx[1].state.conversations.recording(recording['id'])['state']=='review'


def test_transcript_finishing_after_interruption_stays_original_unanswered_input(ctx):
    active=activate(ctx);transcriber=ctx[5]
    async def configure():transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
    ctx[0].portal.call(configure)
    turn=checked(ctx[0].post(f"/api/activations/{active['id']}/audio-turns?client_id={active['client_id']}&command_id={uid()}",content=b'original audio'))
    ctx[0].portal.call(transcriber.started.wait);interrupt(ctx,active);ctx[0].portal.call(transcriber.gate.set);drain(ctx)
    assert not ctx[4].calls
    source=pending(ctx,active)['sources'][0];assert source['source_id']==turn['id'] and source['members'][0]['text']=='First sentence. Second sentence.'
    checked(answer(ctx,active)[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='First sentence. Second sentence.'


def test_corrected_input_revision_is_unanswered_even_if_old_reply_was_delivered(ctx):
    *_,selection=table(ctx);active=activate(ctx);turn=submit(ctx,active,'Old scene.');drain(ctx)
    assert not pending(ctx,active)['sources']
    response,_=correction(ctx[0],active,ctx[1].state.conversations.turn(turn['id']),corrected_text='Corrected scene.');checked(response)
    sources=pending(ctx,active)['sources'];assert sources[0]['revision']==2
    checked(answer(ctx,active)[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='Corrected scene.' and not pending(ctx,active)['sources']


def test_retry_after_correction_keeps_delivered_text_as_old_reply_evidence(ctx):
    active=activate(ctx);turn=submit(ctx,active,'Original question.');drain(ctx)
    original=ctx[1].state.conversations.turn(turn['id']);checked(correction(ctx[0],active,original,corrected_text='Corrected question.')[0])
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    history=ctx[4].calls[-1][1]
    assert len(history)==1 and history[0]['user_text']=='' and history[0]['assistant_text']==original['assistant_text']
    assert history[0]['reply_status']=='interrupted_or_incomplete'


def test_pending_budget_rejects_complete_new_group_without_partial_names_or_word_loss(ctx):
    *_,selection=table(ctx);active=activate(ctx);settings(ctx,active,'paused')
    for _ in range(2):checked(group(ctx,active,[member('Question. '+'x'*2900,selection)])[0])
    response,_=group(ctx,active,[member('My name is SHOULD_NOT_COMMIT. '+'y'*2900,selection)])
    assert response.status_code==429 and len(pending(ctx,active)['sources'])==2
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM input_groups').fetchone()[0]==2
        assert db.execute("SELECT count(*) FROM identity_events WHERE kind='self_introduction'").fetchone()[0]==0


def test_reopening_delivered_input_cannot_overflow_unanswered_budget(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    checked(group(ctx,active,[member('Original question? '+'x'*5900,selection)])[0]);drain(ctx)
    source=pending(ctx,active)['resolved'][0];settings(ctx,active,'paused')
    checked(group(ctx,active,[member('Pending question? '+'y'*2900,selection)])[0])
    assert resolve(ctx,active,source,'reopened').status_code==429
    assert len(pending(ctx,active)['sources'])==1
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM input_resolution_events').fetchone()[0]==0
