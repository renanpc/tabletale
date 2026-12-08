import asyncio
import copy
import json

import httpx
import pytest

from rpg_platform.portability import Portability,digest,unpack
from rpg_platform.turn_engines import LocalLanguageModel
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked,speak
from test_input_corrections import second_cast,correction


def member(text,selection=None,**extra):return {'id':uid(),'text':text,'attribution':selection,**extra}


def group(ctx,active,members,command=None):
    body={'client_id':active['client_id'],'command_id':command or uid(),'members':members}
    return ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body),body


def test_ordered_group_keeps_both_questions_with_private_boundary_and_retry(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    result,body=group(ctx,active,[member('What do you pay?',selection),member('Where is the wagon going?',other)])
    turn=checked(result);drain(ctx)
    config,history,text=ctx[4].calls[-1]
    assert not history and text=='What do you pay?\nWhere is the wagon going?'
    members=config['group_utterances']
    assert len(members)==2 and members[0]['speaker']['contact_ref']!=members[1]['speaker']['contact_ref']
    assert turn['reply_to']==members[-1]['speaker']['contact_ref']
    serialized=json.dumps(ctx[4].calls)
    assert not any(secret in serialized for secret in ['PRIVATE_HUMAN_CANARY','PRIVATE_PC_CANARY','SECOND_PRIVATE_PLAYER','SECOND_PRIVATE_PC',selection['casting_id'],other['casting_id']])
    repeated=checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body))
    assert repeated['id']==turn['id'] and len(ctx[4].calls)==1
    changed=copy.deepcopy(body);changed['members'][-1]['text']='Different.'
    assert ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=changed).status_code==409
    assert checked(ctx[0].get(f"/api/characters/{ctx[2][0]['id']}/acquaintances"))[0]['accepted_count']==1
    assert correction(ctx[0],active,ctx[1].state.conversations.turn(turn['id']),other)[0].status_code==409
    checked(speak(ctx,active,selection,'Can you repeat the destination?'));drain(ctx)
    prior=ctx[4].calls[-1][1][0]
    assert [m['text'] for m in prior['group_utterances']]==[m['text'] for m in members]


def test_complete_same_actor_fragments_fuse_before_learning_names_in_source_order(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    inputs=[member('Hello.',selection),member('What work have you?',other),member('My name',selection),member('is Mira.',selection),member('Meu nome é Corvo.',other)]
    turn=checked(group(ctx,active,inputs)[0]);drain(ctx)
    saved=ctx[1].state.conversations.turn(turn['id']);members=saved['input_group']['members']
    assert len(members)==4 and members[2]['user_text']=='My name is Mira.'
    assert len(members[2]['source']['contributions'])==2
    model=ctx[4].calls[-1][0]['group_utterances']
    assert model[0]['speaker']['name_known_to_npc'] is None
    assert model[1]['speaker']['name_known_to_npc'] is None
    assert model[2]['speaker']['name_known_to_npc']['value']=='Mira'
    assert model[3]['speaker']['name_known_to_npc']['value']=='Corvo'
    with ctx[1].state.db.connect() as db:
        assert db.execute("SELECT count(*) FROM identity_events WHERE kind IN ('self_introduction','alias')").fetchone()[0]==2
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE conversation_turns SET state='failed' WHERE id=?",(turn['id'],))
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert ctx[4].calls[-1][0]['group_utterances']==model


def test_incomplete_name_does_not_cross_speakers_and_ooc_or_inaudible_never_reaches_model(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    inputs=[member('My name',selection),member('is Mira.',other),member('SECRET_OOC_CANARY',selection|{'role':'out_of_character'}),member('SECRET_INAUDIBLE_CANARY',other,audible=False),member('PRIVATE_GM_OOC_CANARY',role='out_of_character'),member('A wagon stands beside the inn.')]
    checked(group(ctx,active,inputs)[0]);drain(ctx)
    config,_,text=ctx[4].calls[-1]
    assert len(config['group_utterances'])==3 and 'A wagon' in text
    assert 'CANARY' not in json.dumps(ctx[4].calls)
    assert all(not m['speaker'].get('name_known_to_npc') for m in config['group_utterances'])
    checked(speak(ctx,active,selection,'What work have you?'));drain(ctx)
    assert 'CANARY' not in json.dumps(ctx[4].calls)
    assert not ctx[4].calls[-1][1][0]['accepted_introductions']


def test_stale_final_member_rolls_back_whole_group(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    before=ctx[1].state.conversations.history(active['conversation_id'])
    result,_=group(ctx,active,[member('My name is Mira.',selection),member('Hello.',other|{'expected_casting_version':100})])
    assert result.status_code==409
    assert ctx[1].state.conversations.history(active['conversation_id'])==before
    with ctx[1].state.db.connect() as db:
        assert not db.execute('SELECT * FROM identity_events').fetchall()
        assert not db.execute('SELECT * FROM npc_contacts').fetchall()
        assert not db.execute('SELECT * FROM input_groups').fetchall()


def test_queued_groups_are_fifo_without_dropping_accepted_contributions(ctx):
    *_,selection=table(ctx);active=activate(ctx);language=ctx[4]
    async def gate():language.gate=asyncio.Event();language.started=asyncio.Event()
    ctx[0].portal.call(gate)
    a=checked(group(ctx,active,[member('Question A?',selection)])[0]);ctx[0].portal.call(language.started.wait)
    b=checked(group(ctx,active,[member('Question B?',selection)])[0])
    c=checked(group(ctx,active,[member('Question C?',selection)])[0])
    assert ctx[1].state.conversations.turn(b['id'])['state']=='queued'
    ctx[0].portal.call(language.gate.set);drain(ctx)
    assert [call[2] for call in language.calls]==['Question A?','Question B?','Question C?']
    assert all(ctx[1].state.conversations.turn(t['id'])['state']=='completed' for t in (a,b,c))


def test_all_ooc_group_is_saved_without_generation_and_duplicate_ids_rejected(ctx):
    active=activate(ctx)
    turn=checked(group(ctx,active,[member('Private table talk.',role='out_of_character')])[0]);drain(ctx)
    assert turn['state']=='completed' and not ctx[4].calls
    m=member('Hello.')
    assert group(ctx,active,[m,m])[0].status_code==422


def test_each_group_third_party_introduction_keeps_its_own_frozen_target(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    inputs=[member('This is Mira.',None,introduction_subject=selection),member('Esta é Corvo.',None,introduction_subject=other)]
    turn=checked(group(ctx,active,inputs)[0]);drain(ctx)
    members=ctx[4].calls[-1][0]['group_utterances']
    assert members[0]['accepted_introductions'][0]['name']=='Mira'
    assert members[1]['accepted_introductions'][0]['name']=='Corvo'
    assert members[0]['accepted_introductions'][0]['contact_ref']!=members[1]['accepted_introductions'][0]['contact_ref']
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id']);packages.validate_import(raw)
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE conversation_turns SET state='failed' WHERE id=?",(turn['id'],))
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert ctx[4].calls[-1][0]['group_utterances']==members


def test_character_package_keeps_all_group_participants_and_remaps_member_evidence(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    checked(group(ctx,active,[member('My name is Mira.',selection),member('Meu nome é Corvo.',other)])[0]);drain(ctx)
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id']);result=packages.apply_import(raw,digest(raw))
    imported=result['character_ids'][0];conv=checked(ctx[0].get(f'/api/characters/{imported}/conversations'))[0]
    turn=checked(ctx[0].get(f"/api/conversations/{conv['id']}/turns"))[0]
    roster=checked(ctx[0].get(f"/api/campaigns/{result['campaign_id']}/table-roster"))
    assert len(roster['players'])==2 and len(roster['castings'])==2
    members=turn['input_group']['members']
    with ctx[1].state.db.connect() as db:
        claims=[json.loads(r[0]) for r in db.execute("SELECT receipt_json FROM identity_events WHERE npc_id=? AND kind='self_introduction'",(imported,))]
        assert {c['source_member_id'] for c in claims}=={m['member_key'] for m in members}
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_lm_uses_allowlisted_group_payload_for_current_input_and_history(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    checked(group(ctx,active,[member('What do you pay?',selection),member('Where are we going?',other)])[0]);drain(ctx)
    config,_,text=ctx[4].calls[-1];requests=[]
    poisoned=[{**m,'private':'PRIVATE_METADATA_CANARY'} for m in config['group_utterances']]
    async def run():
        def respond(req):
            requests.append(json.loads(req.content));return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Ten gold each, bound for Phandalin.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]')
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            model=LocalLanguageModel(ctx[1].state.settings,http)
            async for _ in model.stream({**config,'group_utterances':poisoned},[{'user_text':'PRIVATE_RAW_CANARY','assistant_text':'Complete reply.','group_utterances':poisoned}],text):pass
    asyncio.run(run())
    request=requests[0];payload=json.loads(request['messages'][-1]['content'])
    assert len(payload['contributions'])==2 and request['max_tokens']>512
    assert 'PRIVATE_' not in json.dumps(request)


def test_group_correction_appends_revision_preserves_reply_and_relearns_only_current_sources(ctx):
    from test_conversations import assign_voice
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);assign_voice(ctx);active=activate(ctx)
    inputs=[member('My name is Mira.',selection),member('What do you pay?',other)]
    turn=checked(group(ctx,active,inputs)[0]);drain(ctx);turn=ctx[1].state.conversations.turn(turn['id'])
    before_calls=len(ctx[4].calls);before_audio=copy.deepcopy(turn['audio_chunks'])
    corrected=copy.deepcopy(inputs);corrected[0]['text']='Meu nome é Corvo.';corrected[0]['attribution']=other
    body={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1,'expected_group_revision':1,'members':corrected,'reason':'GM fixes mistaken transcription and speaker.','confirm_retcon':True}
    path=f"/api/activations/{active['id']}/input-groups/{turn['id']}/correct"
    result=checked(ctx[0].post(path,json=body));changed=result['turn']
    assert changed['input_group']['revision']==2 and changed['attribution_version']==2
    assert changed['assistant_text']==turn['assistant_text'] and changed['audio_chunks']==before_audio
    assert changed['state']=='interrupted' and len(ctx[4].calls)==before_calls
    assert checked(ctx[0].post(path,json=body))['created'] is False
    assert ctx[0].post(path,json=body|{'reason':'Different intent'}).status_code==409
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM input_group_members').fetchone()[0]==3
        assert db.execute('SELECT count(*) FROM input_corrections').fetchone()[0]==1
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert 'Mira' not in json.dumps(ctx[4].calls[-1])
    assert ctx[4].calls[-1][0]['group_utterances'][0]['speaker']['name_known_to_npc']['value']=='Corvo'
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id']);packages.validate_import(raw)


def test_group_text_correction_keeps_original_portrayal_after_casting_changes_and_rejects_dropped_sources(ctx):
    _,_,session,casting,selection=table(ctx);active=activate(ctx)
    inputs=[member('Hello.',selection),member('A wagon is outside.')];turn=checked(group(ctx,active,inputs)[0]);drain(ctx)
    checked(ctx[0].put(f"/api/table-sessions/{session['id']}/castings/{casting['id']}",json={'expected_version':1,'player_character_id':None,'role':'gm_narration'}))
    body={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1,'expected_group_revision':1,'members':inputs,'reason':'Correct first transcript.','confirm_retcon':True}
    body['members'][0]['text']='My name is Mira.'
    path=f"/api/activations/{active['id']}/input-groups/{turn['id']}/correct"
    assert ctx[0].post(path,json=body|{'members':body['members'][:1]}).status_code==422
    changed=checked(ctx[0].post(path,json=body))['turn']
    first=changed['input_group']['members'][0]
    assert first['attribution']['private']['player_character_id']==turn['input_group']['members'][0]['attribution']['private']['player_character_id']
    assert first['attribution']['public']['role']=='player_character' and first['public']['name_known_to_npc']['value']=='Mira'
