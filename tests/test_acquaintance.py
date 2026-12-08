import json
import asyncio

import pytest

from rpg_platform.introduction_extractor import extract_introductions
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked,speak


@pytest.mark.parametrize('text,name',[
    ('My name is Mira.','Mira'),('You can call me Ash.','Ash'),
    ('Meu nome é João da Silva.','João da Silva'),('Eu me chamo Ana.','Ana'),
    ('Pode me chamar de Corvo, por enquanto.','Corvo'),('Call me Red for now.','Red'),
])
def test_exact_bilingual_introduction(text,name):
    claim=extract_introductions(text)[0]
    assert claim['name']==name and claim['confidence']=='direct'
    assert text[claim['start']:claim['end']]==name


@pytest.mark.parametrize('text',[
    'I am a wizard.','Eu sou um mago.','She said, my name is Mira.',
    'If anyone asks, my name is Mira.','Se perguntarem, meu nome é João.',
    '"My name is Mira," she said.','My character says my name is Mira.',
    'My name is not Mira.','Meu nome não é João.','His name is a mystery.',
    "Don't call me Mira.",'Never call me Mira.',
    "'My name is Mira,' he said.",
    'She said that, my name is Mira.',
    'If anyone asks around the inn tomorrow evening after the festivities, my name is Mira.',
    '"This very long passage includes a complete sentence. My name is Mira," she read.',
])
def test_ambiguous_names_never_automatically_committed(text):
    assert not any(c['confidence']=='direct' for c in extract_introductions(text))


def send(ctx,active,selection,text,**extra):
    result=checked(ctx[0].post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':uid(),'text':text,'attribution':selection,**extra}));drain(ctx)
    return ctx[1].state.conversations.turn(result['id'])


def personal(ctx,index=0):return checked(ctx[0].get(f"/api/characters/{ctx[2][index]['id']}/personal-acquaintance"))


def test_name_is_immediately_reported_npc_specific_and_idempotent(ctx):
    *_,selection=table(ctx);active=activate(ctx);command=uid()
    result=checked(speak(ctx,active,selection,'My name is Mira.',command));drain(ctx)
    assert result['attribution']['public']['name_known_to_npc']['value']=='Mira'
    assert ctx[4].calls[-1][0]['speaker_context']['name_known_to_npc']['certainty']=='reported'
    assert not personal(ctx,1)['contacts']
    before=personal(ctx);checked(speak(ctx,active,selection,'My name is Mira.',command))
    assert personal(ctx)==before
    result=send(ctx,active,selection,'Call me Ash.')
    assert result['attribution']['public']['name_known_to_npc']['value']=='Ash'
    assert result['attribution']['public']['known_aliases']==['Mira','Ash']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM knowledge_entries').fetchone()[0]==0
    other=activate(ctx,1);result=send(ctx,other,selection,'Do you know my name?')
    assert result['attribution']['public']['name_known_to_npc'] is None
    assert 'Mira' not in json.dumps(ctx[4].calls[-1])


def test_ooc_inaudible_gm_and_absent_npc_do_not_learn(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    for role,extra in [('out_of_character',{}),('player_character',{'audible':False}),('gm_narration',{})]:
        send(ctx,active,{**selection,'role':role},'My name is SECRET.',**extra)
    assert not personal(ctx)['contacts'] or all(not c['public']['name_known_to_npc'] for c in personal(ctx)['contacts'])
    assert len(ctx[4].calls)==1
    result=send(ctx,active,selection,'Hello.',listening_npc_ids=[ctx[2][1]['id']])
    assert len(personal(ctx,1)['contacts'])==1 and not personal(ctx,2)['contacts']
    assert not ctx[4].calls[-1][0]['speaker_context']['name_known_to_npc']
    assert all(item['speaker_context']['role']=='gm_narration' for item in ctx[4].calls[-1][1])


def test_third_party_requires_explicit_target_and_review_can_be_approved(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    send(ctx,active,selection,'This is Mira.')
    record=personal(ctx)['contacts'][0]
    assert record['public']['name_known_to_npc'] is None
    suggestion=next(e for e in record['events'] if e['kind']=='suggestion')
    response=checked(ctx[0].post(f"/api/identity-events/{suggestion['id']}/approve",json={'command_id':uid(),'reason':'GM confirms who was pointed to.','selection':selection}))
    assert response['public']['name_known_to_npc']['value']=='Mira'
    assert ctx[0].post(f"/api/identity-events/{suggestion['id']}/approve",json={'command_id':uid(),'reason':'Again','selection':selection}).status_code==409
    send(ctx,active,selection,'What work have you?')
    prior=ctx[4].calls[-1][1][0]
    assert prior['user_text']=='This is Mira.' and not prior['unresolved_introductions']
    assert prior['accepted_introductions'][0]['name']=='Mira'


def test_retcon_masks_source_history_and_heard_reply_without_destroying_it(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    first=send(ctx,active,selection,'My name is Mira. I seek work.')
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE conversation_turns SET assistant_text='Welcome, Mira.' WHERE id=?",(first['id'],))
    claim=next(e for e in personal(ctx)['contacts'][0]['events'] if e['kind']=='self_introduction')
    checked(ctx[0].post(f"/api/identity-events/{claim['id']}/retcon",json={'command_id':uid(),'reason':'The name was misheard.'}))
    assert personal(ctx)['contacts'][0]['public']['name_known_to_npc'] is None
    send(ctx,active,selection,'What work have you?')
    config,history,text=ctx[4].calls[-1]
    assert 'Mira' not in json.dumps((config,history,text))
    assert 'I seek work.' in history[0]['user_text']
    assert ctx[1].state.conversations.turn(first['id'])['assistant_text']=='Welcome, Mira.'
    assert ctx[1].state.conversations.turn(first['id'])['user_text']=='My name is Mira. I seek work.'


def test_prior_acquaintance_and_disguise_do_not_copy_private_name(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    prior=checked(ctx[0].post(f"/api/characters/{ctx[2][0]['id']}/prior-acquaintance",json={'command_id':uid(),'reason':'Old caravan companions.','selection':selection,'name':'Corvo','position':0}))
    result=send(ctx,active,selection,'Hello.')
    assert result['attribution']['public']['name_known_to_npc']['value']=='Corvo'
    separate=checked(ctx[0].post(f"/api/characters/{ctx[2][0]['id']}/perception",json={'command_id':uid(),'reason':'Unrecognized magical disguise.','selection':selection,'expected_version':0,'mode':'separate'}))
    result=send(ctx,active,selection,'Good evening.')
    assert result['reply_to']!=prior['public']['contact_ref'] and result['attribution']['public']['name_known_to_npc'] is None
    recognized=checked(ctx[0].post(f"/api/characters/{ctx[2][0]['id']}/perception",json={'command_id':uid(),'reason':'Disguise removed in sight.','selection':selection,'expected_version':separate['version'],'mode':'recognize'}))
    assert recognized['public']['contact_ref']==prior['public']['contact_ref']


def test_timeline_rewind_excludes_future_introduction_and_history(ctx):
    *_,selection=table(ctx);active=activate(ctx);campaign=ctx[2][0]['campaign_id']
    from rpg_platform.knowledge import KnowledgeStore
    knowledge=KnowledgeStore(ctx[1].state.library)
    knowledge.set_scene(campaign,{'expected_version':1,'position':10,'label':'Later'})
    send(ctx,active,selection,'Meu nome é João.')
    knowledge.set_scene(campaign,{'expected_version':2,'position':1,'label':'Earlier'})
    turn=send(ctx,active,selection,'Você sabe meu nome?')
    assert turn['attribution']['public']['name_known_to_npc'] is None
    assert 'João' not in json.dumps(ctx[4].calls[-1])


@pytest.mark.parametrize('policy,known',[('keep','Mira'),('retcon',None)])
def test_source_deletion_requires_choice_and_preserves_audited_policy(ctx,policy,known):
    *_,selection=table(ctx);active=activate(ctx)
    first=send(ctx,active,selection,'My name is Mira.')
    from test_conversation_delete import suspend
    suspend(ctx,active);endpoint=f"/api/conversations/{active['conversation_id']}"
    impact=checked(ctx[0].get(endpoint+'/identity-impact'))
    assert impact['requires_policy'] and impact['name_claims'][0]['name']=='Mira'
    assert ctx[0].request('DELETE',endpoint,json={'expected_version':1}).status_code==409
    checked(ctx[0].request('DELETE',endpoint,json={'expected_version':1,'identity_policy':policy,'expected_identity_etag':impact['expected_etag']}))
    contact=personal(ctx)['contacts'][0]
    assert (contact['public']['name_known_to_npc'] or {}).get('value')==known
    assert all(not e['source_live'] for e in contact['events'])
    assert any(e['receipt'].get('accepted_text')=='My name is Mira.' for e in contact['events'])
    with ctx[1].state.db.connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_corrected_source_moves_name_to_corrected_participant_without_regenerating(ctx):
    from test_input_corrections import second_cast,correction
    _,_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    first=send(ctx,active,selection,'My name is Mira.')
    count=len(ctx[4].calls)
    result,_=correction(ctx[0],active,first,other,corrected_text='Meu nome é Corvo.')
    changed=checked(result)['turn']
    contacts=personal(ctx)['contacts']
    by_ref={c['public']['contact_ref']:c for c in contacts}
    assert by_ref[first['reply_to']]['public']['name_known_to_npc'] is None
    assert by_ref[changed['reply_to']]['public']['name_known_to_npc']['value']=='Corvo'
    assert len(ctx[4].calls)==count
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{first['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert 'Mira' not in json.dumps(ctx[4].calls[-1])
    assert ctx[4].calls[-1][0]['speaker_context']['name_known_to_npc']['value']=='Corvo'


def test_identity_package_roundtrip_and_restart_preserve_claims_without_private_leak(ctx):
    from rpg_platform.portability import Portability,digest
    *_,selection=table(ctx);active=activate(ctx)
    send(ctx,active,selection,'Pode me chamar de Corvo.')
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id'])
    result=packages.apply_import(raw,digest(raw));npc_id=result['character_ids'][0]
    copied=checked(ctx[0].get(f'/api/characters/{npc_id}/personal-acquaintance'))
    assert copied['contacts'][0]['public']['name_known_to_npc']['value']=='Corvo'
    assert copied['contacts'][0]['public']['contact_ref']!=personal(ctx)['contacts'][0]['public']['contact_ref']
    from rpg_platform.acquaintance import AcquaintanceStore
    before=personal(ctx);AcquaintanceStore(ctx[1].state.library).backfill()
    assert personal(ctx)==before


def test_gm_third_party_introduction_has_explicit_subject_and_listeners(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    send(ctx,active,None,'This is Mira.',introduction_subject=selection,listening_npc_ids=[ctx[2][1]['id']])
    assert personal(ctx)['contacts'][0]['public']['name_known_to_npc']['value']=='Mira'
    assert personal(ctx,1)['contacts'][0]['public']['name_known_to_npc']['value']=='Mira'
    assert not personal(ctx,2)['contacts']
    from rpg_platform.portability import Portability,digest
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][1]['id']);result=packages.apply_import(raw,digest(raw))
    copied=checked(ctx[0].get(f"/api/characters/{result['character_ids'][0]}/personal-acquaintance"))
    assert copied['contacts'][0]['public']['name_known_to_npc']['value']=='Mira'
    assert not any(e['source_live'] for e in copied['contacts'][0]['events'])


def test_unresolved_gm_introduction_is_reviewable_without_creating_a_fake_person(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    send(ctx,active,None,'This is Mira.')
    result=personal(ctx)
    assert not result['contacts'] and len(result['unresolved'])==1
    event=result['unresolved'][0]
    checked(ctx[0].post(f"/api/identity-events/{event['id']}/approve",json={'command_id':uid(),'reason':'GM confirms who entered.','selection':selection}))
    result=personal(ctx)
    assert result['contacts'][0]['public']['name_known_to_npc']['value']=='Mira'
    assert not any(e['active'] for e in result['unresolved'])


def test_unresolved_third_party_binding_remains_flagged_in_history_and_recaps(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    send(ctx,active,selection,'This is Mira.')
    send(ctx,active,selection,'Do you know my name?')
    prior=ctx[4].calls[-1][1][0]
    assert prior['unresolved_introductions'][0]['name_candidate']=='Mira' and not prior['accepted_introductions']
    for i in range(9):send(ctx,active,selection,f'Another question {i}.')
    assert 'Unresolved mentions' in ctx[4].calls[-1][0]['context_summary'] and 'Mira' in ctx[4].calls[-1][0]['context_summary']
    assert not personal(ctx)['contacts'][0]['public']['name_known_to_npc']


def test_listener_uses_frozen_character_during_transcript_correction_after_recasting(ctx):
    from test_input_corrections import correction
    _,_,session,casting,selection=table(ctx);active=activate(ctx)
    first=send(ctx,active,selection,'My name is Mira.',listening_npc_ids=[ctx[2][1]['id']])
    checked(ctx[0].put(f"/api/table-sessions/{session['id']}/castings/{casting['id']}",json={'expected_version':1,'player_character_id':None,'role':'player_character'}))
    response,_=correction(ctx[0],active,first,corrected_text='My name is Corvo.')
    checked(response)
    assert personal(ctx,1)['contacts'][0]['public']['name_known_to_npc']['value']=='Corvo'
    assert len(personal(ctx,1)['contacts'])==1


def test_disguise_is_timeline_scoped(ctx):
    from rpg_platform.knowledge import KnowledgeStore
    *_,selection=table(ctx);active=activate(ctx);campaign=ctx[2][0]['campaign_id'];knowledge=KnowledgeStore(ctx[1].state.library)
    initial=send(ctx,active,selection,'My name is Mira.')
    knowledge.set_scene(campaign,{'expected_version':1,'position':10,'label':'Disguised'})
    checked(ctx[0].post(f"/api/characters/{ctx[2][0]['id']}/perception",json={'command_id':uid(),'reason':'New disguise','selection':selection,'expected_version':0,'mode':'separate'}))
    hidden=send(ctx,active,selection,'Hello.')
    assert hidden['reply_to']!=initial['reply_to'] and hidden['attribution']['public']['name_known_to_npc'] is None
    knowledge.set_scene(campaign,{'expected_version':2,'position':1,'label':'Before disguise'})
    visible=send(ctx,active,selection,'Hello again.')
    assert visible['reply_to']==initial['reply_to'] and visible['attribution']['public']['name_known_to_npc']['value']=='Mira'


def test_withdrawal_blocks_generated_but_not_fully_heard_audio(ctx):
    from test_conversations import assign_voice
    *_,selection=table(ctx);assign_voice(ctx);active=activate(ctx)
    turn=send(ctx,active,selection,'My name is Mira.')
    assert turn['state']=='completed' and turn['audio'] and not turn['playback_complete']
    assert ctx[1].state.conversations.can_output(turn['id'])
    claim=next(e for e in personal(ctx)['contacts'][0]['events'] if e['kind']=='self_introduction')
    checked(ctx[0].post(f"/api/identity-events/{claim['id']}/retcon",json={'command_id':uid(),'reason':'Mistaken name.'}))
    assert not ctx[1].state.conversations.can_output(turn['id'])
    assert ctx[1].state.conversations.turn(turn['id'])['audio_chunks']==turn['audio_chunks']


def test_third_party_target_is_frozen_across_recasting_and_source_correction(ctx):
    from test_input_corrections import second_cast,correction
    _,_,session,_,speaker=table(ctx);subject=second_cast(ctx,session);active=activate(ctx)
    first=send(ctx,active,speaker,'This is Mira.',introduction_subject=subject,listening_npc_ids=[ctx[2][1]['id']])
    checked(ctx[0].put(f"/api/table-sessions/{session['id']}/castings/{subject['casting_id']}",json={'expected_version':1,'player_character_id':None,'role':'player_character'}))
    response,_=correction(ctx[0],active,first,corrected_text='This is Corvo.');checked(response)
    for index in (0,1):
        names=[c for c in personal(ctx,index)['contacts'] if c['public']['name_known_to_npc']]
        assert len(names)==1 and names[0]['public']['known_aliases']==['Corvo']
        assert names[0]['contact']['player_character_id'] is not None


def test_archived_evidence_never_resurrects_a_spelling_amendment_from_an_old_input_revision(ctx):
    from test_input_corrections import correction
    from test_conversation_delete import suspend
    *_,selection=table(ctx);active=activate(ctx);first=send(ctx,active,selection,'My name is Mira.')
    claim=next(e for e in personal(ctx)['contacts'][0]['events'] if e['kind']=='self_introduction')
    checked(ctx[0].post(f"/api/identity-events/{claim['id']}/retcon",json={'command_id':uid(),'reason':'Spelling correction.','replacement':'Miran'}))
    response,_=correction(ctx[0],active,ctx[1].state.conversations.turn(first['id']),corrected_text='My name is Corvo.');checked(response)
    assert personal(ctx)['contacts'][0]['public']['known_aliases']==['Corvo']
    suspend(ctx,active);endpoint=f"/api/conversations/{active['conversation_id']}";impact=checked(ctx[0].get(endpoint+'/identity-impact'))
    checked(ctx[0].request('DELETE',endpoint,json={'expected_version':1,'identity_policy':'keep','expected_identity_etag':impact['expected_etag']}))
    assert personal(ctx)['contacts'][0]['public']['known_aliases']==['Corvo']


def test_deletion_rejects_stale_identity_dependency_preview(ctx):
    from test_conversation_delete import suspend
    *_,selection=table(ctx);active=activate(ctx);send(ctx,active,selection,'My name is Mira.');suspend(ctx,active)
    endpoint=f"/api/conversations/{active['conversation_id']}";impact=checked(ctx[0].get(endpoint+'/identity-impact'))
    claim=next(e for e in personal(ctx)['contacts'][0]['events'] if e['kind']=='self_introduction')
    checked(ctx[0].post(f"/api/identity-events/{claim['id']}/retcon",json={'command_id':uid(),'reason':'Correct spelling.','replacement':'Miran'}))
    result=ctx[0].request('DELETE',endpoint,json={'expected_version':1,'identity_policy':'retcon','expected_identity_etag':impact['expected_etag']})
    assert result.status_code==409 and 'evidence changed' in result.text
    assert checked(ctx[0].get(endpoint+'/turns'))
    assert personal(ctx)['contacts'][0]['public']['known_aliases']==['Miran']


def test_interrupting_the_reply_keeps_accepted_introduction(ctx):
    *_,selection=table(ctx);active=activate(ctx);language=ctx[4]
    language.gate=asyncio.Event();language.started=asyncio.Event()
    first=checked(speak(ctx,active,selection,'My name is Mira.'))
    assert language.started.is_set()
    checked(ctx[0].post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':uid()}));drain(ctx)
    assert ctx[1].state.conversations.turn(first['id'])['state']=='interrupted'
    assert personal(ctx)['contacts'][0]['public']['known_aliases']==['Mira']


def test_discarded_transcript_is_not_an_introduction(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    async def transcribe(path,language='en'):return 'My name is Mira.'
    ctx[5].transcribe=transcribe
    capture=checked(ctx[0].post(f"/api/activations/{active['id']}/recordings?client_id={active['client_id']}&command_id={uid()}",content=b'audio'))
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait)
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{capture['id']}/discard",json={'client_id':active['client_id']}))
    assert not personal(ctx)['contacts'] and not personal(ctx)['unresolved']


def test_real_app_restart_and_full_backup_restore_preserve_acquaintance(tmp_path):
    import httpx
    from fastapi.testclient import TestClient
    from rpg_platform.app import create_app
    from rpg_platform.config import Settings
    from rpg_platform.portability import Portability
    from test_conversations import Language,Transcriber,Speech
    def app(root):return create_app(Settings(data_dir=root),language_engine=Language(),transcriber=Transcriber(),speech_engine=Speech(root),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
    root=tmp_path/'original'
    with TestClient(app(root)) as client:
        campaign=checked(client.post('/api/campaigns',json={'name':'Restart test'}))
        npc=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Gundren','template_id':'blank'}))
        conversation=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':'An introduction'}))
        local=(client,client.app,[npc],[conversation],client.app.state.coordinator.language)
        *_,selection=table(local);active=activate(local);turn=send(local,active,selection,'Pode me chamar de Corvo.')
    with TestClient(app(root)) as client:
        known=checked(client.get(f"/api/characters/{npc['id']}/personal-acquaintance"))
        assert known['contacts'][0]['public']['known_aliases']==['Corvo']
        assert checked(client.get(f"/api/conversations/{conversation['id']}/turns"))[0]['id']==turn['id']
        backup=Portability(client.app.state.library,root).backup(include_biometrics=False)
    restored=tmp_path/'restored';Portability.restore(backup,restored)
    with TestClient(app(restored)) as client:
        known=checked(client.get(f"/api/characters/{npc['id']}/personal-acquaintance"))
        assert known['contacts'][0]['public']['known_aliases']==['Corvo']
        assert not client.app.state.db.health().get('error')
