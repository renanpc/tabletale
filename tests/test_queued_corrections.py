import asyncio,copy,json
from test_conversations import ctx,activate,drain,uid,submit
from test_table import table,checked
from test_input_corrections import second_cast,correction
from test_input_groups import group,member
from test_reply_sources import settings,pending,answer

def correct_group(ctx,active,turn,members,command=None):
    body={'client_id':active['client_id'],'command_id':command or uid(),'expected_attempt':turn['attempt'],'expected_group_revision':turn['input_group']['revision'],'members':members,'reason':'PRIVATE_QUEUED_CORRECTION_REASON','confirm_retcon':True}
    return ctx[0].post(f"/api/activations/{active['id']}/input-groups/{turn['id']}/correct",json=body),body

def test_queued_a_replaced_atomically_without_stopping_b_c_or_repeating_names(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);settings(ctx,active,'paused')
    a_members=[member('My name is Mira. What do you pay?',selection)];a=checked(group(ctx,active,a_members)[0]);b=checked(group(ctx,active,[member('Where are we going?',other)])[0]);c=checked(group(ctx,active,[member('When do we leave?',selection)])[0])
    changed=copy.deepcopy(a_members);changed[0]['text']='Meu nome é Corvo. Quanto você paga?'
    result,body=correct_group(ctx,active,a,changed);value=checked(result)['turn']
    assert value['id']==a['id'] and value['state']=='queued' and value['attempt']==1 and value['context']['input_correction']['mode']=='queued_replace'
    assert not value['context']['input_correction']['needs_resolution']
    for tid in (b['id'],c['id']):
        later=ctx[1].state.conversations.turn(tid);assert later['state']=='queued' and 'input_correction_dependency' not in later['context']
    assert checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups/{a['id']}/correct",json=body))['created'] is False
    assert not ctx[4].calls;checked(answer(ctx,active)[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='Meu nome é Corvo. Quanto você paga?\nWhere are we going?\nWhen do we leave?'
    assert 'Mira' not in json.dumps(ctx[4].calls[-1]) and 'PRIVATE_' not in json.dumps(ctx[4].calls)
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT sum(accepted_count) FROM npc_contacts').fetchone()[0]==3
        assert db.execute('SELECT count(*) FROM input_corrections').fetchone()[0]==1
        assert db.execute('SELECT close_now FROM turn_reply_controls WHERE turn_id=?',(a['id'],)).fetchone()[0]==1

def test_queued_single_input_role_roundtrip_and_budget_are_transactional(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);settings(ctx,active,'paused')
    turn=checked(ctx[0].post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':uid(),'text':'Meu nome é Corvo.','attribution':selection}))
    ooc=checked(correction(ctx[0],active,turn,{**selection,'role':'out_of_character'})[0])['turn'];assert ooc['state']=='completed' and not ooc['context']['input_correction']['needs_resolution']
    back=checked(correction(ctx[0],active,ooc,selection,corrected_text='My name is Mira. What do you pay?')[0])['turn'];assert back['state']=='queued' and back['attempt']==1
    assert not ctx[4].calls;checked(answer(ctx,active)[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='My name is Mira. What do you pay?' and 'Corvo' not in json.dumps(ctx[4].calls[-1])
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT accepted_count FROM npc_contacts').fetchone()[0]==1

def test_queued_window_correction_preserves_close_policy_and_one_answer(ctx):
    active=activate(ctx);settings(ctx,active,'window',close_ms=1500)
    turns=[]
    for text in ('Original A?','Question B?'):
        turns.append(checked(ctx[0].post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':uid(),'text':text,'close_now':False})))
    changed=checked(correction(ctx[0],active,turns[0],corrected_text='Corrected A?')[0])['turn']
    assert changed['state']=='queued' and changed['created_at']==turns[0]['created_at']
    drain(ctx);assert len(ctx[4].calls)==1 and ctx[4].calls[0][2]=='Corrected A?\nQuestion B?'
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT close_now FROM turn_reply_controls WHERE turn_id=?',(changed['id'],)).fetchone()[0]==0

def test_queued_correction_overflow_rolls_back_text_contacts_and_audit(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);settings(ctx,active,'paused')
    a_members=[member('Old question? '+'a'*2900,selection)];a=checked(group(ctx,active,a_members)[0]);checked(group(ctx,active,[member('Other question? '+'b'*2900,selection)])[0])
    bad=copy.deepcopy(a_members);bad[0]['text']='My name is MUST_NOT_COMMIT. '+'c'*5900
    result,_=correct_group(ctx,active,a,bad);assert result.status_code==429
    now=ctx[1].state.conversations.turn(a['id']);assert now['user_text']==a['user_text'] and now['input_group']['revision']==1 and now['state']=='queued'
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM input_corrections').fetchone()[0]==0
        assert not db.execute("SELECT 1 FROM identity_events WHERE evidence_json LIKE '%MUST_NOT_COMMIT%'").fetchone()

def test_correction_after_close_before_freeze_cancels_without_calling_model(ctx):
    active=activate(ctx);speech=ctx[1].state.speech
    async def configure():
        speech.freeze_entered=asyncio.Event();speech.freeze_gate=asyncio.Event();speech.first_discard=True;original=speech.discard_obsolete
        async def hold_once():
            if speech.first_discard:
                speech.first_discard=False;speech.freeze_entered.set();await speech.freeze_gate.wait()
            await original()
        speech.discard_obsolete=hold_once
    ctx[0].portal.call(configure);turn=submit(ctx,active,'Original question.');ctx[0].portal.call(speech.freeze_entered.wait)
    current=ctx[1].state.conversations.turn(turn['id']);assert current['state']=='generating'
    result=checked(correction(ctx[0],active,current,corrected_text='Corrected question.')[0])['turn'];assert result['state']=='interrupted' and result['context']['input_correction']['needs_resolution']
    ctx[0].portal.call(speech.freeze_gate.set);drain(ctx);assert not ctx[4].calls
    assert pending(ctx,active)['sources'][0]['members'][0]['text']=='Corrected question.'


def test_same_attempt_late_asr_is_archived_without_overwriting_manual_correction(ctx):
    active=activate(ctx);transcriber=ctx[5]
    async def configure():transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
    ctx[0].portal.call(configure)
    turn=checked(ctx[0].post(f"/api/activations/{active['id']}/audio-turns",params={'client_id':active['client_id'],'command_id':uid()},content=b'original audio'))
    ctx[0].portal.call(transcriber.started.wait)
    current=ctx[1].state.conversations.turn(turn['id']);changed=checked(correction(ctx[0],active,current,corrected_text='Complete manually corrected speech.')[0])['turn'];assert changed['context']['input_correction']['mode']=='retained_reply'
    ctx[0].portal.call(transcriber.gate.set);drain(ctx)
    current=ctx[1].state.conversations.turn(turn['id']);assert current['user_text']=='Complete manually corrected speech.' and current['original_transcript']=='First sentence. Second sentence.' and not ctx[4].calls
