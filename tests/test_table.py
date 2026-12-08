import asyncio
import io
import json
import zipfile

import httpx
import pytest

from rpg_platform.portability import Portability, unpack, digest, LEGACY_TABLES
from rpg_platform.turn_engines import LocalLanguageModel
from test_conversations import ctx, activate, drain, uid


def checked(response):
    assert response.status_code < 300, response.text
    return response.json()


def table(ctx):
    client, _, chars, *_ = ctx
    campaign=chars[0]['campaign_id']
    player=checked(client.post(f'/api/campaigns/{campaign}/players',json={'label':'PRIVATE_HUMAN_CANARY'}))
    pc=checked(client.post(f'/api/campaigns/{campaign}/player-characters',json={'name':'PRIVATE_PC_CANARY','notes':'PRIVATE_SHEET_CANARY'}))
    session=checked(client.post(f'/api/campaigns/{campaign}/table-sessions',json={'title':'Table'}))
    session=checked(client.put(f"/api/table-sessions/{session['id']}",json={'expected_version':session['version'],'title':'Table','enabled':True}))
    casting=checked(client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}))
    selection={'table_session_id':session['id'],'casting_id':casting['id'],'expected_casting_version':casting['version'],'role':'player_character'}
    return player,pc,session,casting,selection


def speak(ctx,active,selection,text='Hello, friend.',command=None):
    return ctx[0].post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':command or uid(),'text':text,'attribution':selection})


def test_private_roster_scope_versioning_and_disabled_table_guard(ctx):
    client,app,chars,*_=ctx
    player,pc,session,casting,selection=table(ctx)
    roster=checked(client.get(f"/api/campaigns/{chars[0]['campaign_id']}/table-roster"))
    assert roster['players'][0]['label']=='PRIVATE_HUMAN_CANARY'
    assert roster['player_characters'][0]['notes']=='PRIVATE_SHEET_CANARY'
    other=checked(client.post('/api/campaigns',json={'name':'Other'}))
    foreign=checked(client.post(f"/api/campaigns/{other['id']}/players",json={'label':'Other player'}))
    assert client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':foreign['id']}).status_code==422
    assert client.put(f"/api/table-sessions/{session['id']}/castings/{casting['id']}",json={'expected_version':7,'role':'gm_narration','player_character_id':None}).status_code==409
    assert client.post('/api/table-attribution/preview',json={'npc_id':chars[0]['id'],'selection':{**selection,'name_known_to_npc':'cheat'}}).status_code==422
    checked(client.put(f"/api/table-sessions/{session['id']}",json={'expected_version':session['version'],'title':'Table','enabled':False}))
    active=activate(ctx)
    assert speak(ctx,active,selection).status_code==409
    assert not app.state.conversations.history(active['conversation_id'])


def test_anonymous_contact_is_stable_npc_specific_and_acceptance_is_idempotent(ctx):
    client,app,chars,_,language,*_=ctx
    player,pc,session,casting,selection=table(ctx)
    preview=checked(client.post('/api/table-attribution/preview',json={'npc_id':chars[0]['id'],'selection':selection}))
    assert preview['public']['contact_ref'] is None
    active=activate(ctx);command=uid()
    first=checked(speak(ctx,active,selection,command=command));drain(ctx)
    repeated=checked(speak(ctx,active,selection,command=command))
    assert first['id']==repeated['id']
    context=language.calls[0][0]['speaker_context']
    assert context['familiarity']=='new_unnamed' and context['name_known_to_npc'] is None
    assert context['contact_ref'] not in {player['id'],pc['id'],casting['id']}
    second=checked(speak(ctx,active,selection));drain(ctx)
    assert second['reply_to']==first['reply_to'] and second['attribution']['public']['familiarity']=='heard_before'
    contacts=checked(client.get(f"/api/characters/{chars[0]['id']}/acquaintances"))
    assert contacts[0]['accepted_count']==2
    other=activate(ctx,1)
    next_turn=checked(speak(ctx,other,selection));drain(ctx)
    assert next_turn['reply_to']!=first['reply_to'] and next_turn['attribution']['public']['familiarity']=='new_unnamed'
    assert len(language.calls)==3


def test_casting_changes_keep_old_snapshots_and_pc_identity_follows_character_not_human(ctx):
    client,app,chars,*_=ctx
    player,pc,session,casting,selection=table(ctx)
    active=activate(ctx)
    first=checked(speak(ctx,active,selection));drain(ctx)
    second_pc=checked(client.post(f"/api/campaigns/{chars[0]['campaign_id']}/player-characters",json={'name':'Different private PC'}))
    changed=checked(client.put(f"/api/table-sessions/{session['id']}/castings/{casting['id']}",json={'expected_version':casting['version'],'role':'player_character','player_character_id':second_pc['id']}))
    assert speak(ctx,active,selection).status_code==409
    current={**selection,'expected_casting_version':changed['version']}
    second=checked(speak(ctx,active,current));drain(ctx)
    assert second['reply_to']!=first['reply_to']
    assert app.state.conversations.turn(first['id'])['attribution']['private']['character_name']=='PRIVATE_PC_CANARY'
    other_player=checked(client.post(f"/api/campaigns/{chars[0]['campaign_id']}/players",json={'label':'Different human'}))
    other_cast=checked(client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':other_player['id'],'player_character_id':pc['id']}))
    third=checked(speak(ctx,active,{**selection,'casting_id':other_cast['id'],'expected_casting_version':other_cast['version']}));drain(ctx)
    assert third['reply_to']==first['reply_to']


def test_out_of_character_never_generates_or_enters_history_context(ctx):
    client,app,_,_,language,*_=ctx
    *_,selection=table(ctx);active=activate(ctx)
    note=checked(speak(ctx,active,{**selection,'role':'out_of_character'},'OOC_PRIVATE_CANARY'))
    drain(ctx)
    assert note['state']=='completed' and not note['assistant_text'] and not language.calls
    turn=checked(speak(ctx,active,{**selection,'role':'gm_narration'},'The tavern is quiet.'));drain(ctx)
    assert not language.calls[-1][1]
    assert language.calls[-1][0]['speaker_context']['role']=='gm_narration'
    assert not checked(client.get(f"/api/characters/{ctx[2][0]['id']}/acquaintances"))


def test_exact_llm_payloads_and_context_recaps_never_receive_private_attribution(ctx):
    client,app,chars,*_=ctx
    player,pc,session,casting,selection=table(ctx);payloads=[]
    def respond(request):
        if request.method=='GET':return httpx.Response(200,json={'models':[{'type':'llm','loaded_instances':[{'id':app.state.settings.lm_studio_model}]}]})
        payloads.append(json.loads(request.content))
        return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Aye, friend. What brings you here?'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
    async def install():
        http=httpx.AsyncClient(transport=httpx.MockTransport(respond));app.state.coordinator.language=LocalLanguageModel(app.state.settings,http);return http
    http=client.portal.call(install)
    try:
        active=activate(ctx)
        for i in range(10):checked(speak(ctx,active,selection,f'Question {i}.'));drain(ctx)
        serialized=json.dumps(payloads)
        for forbidden in ('PRIVATE_HUMAN_CANARY','PRIVATE_PC_CANARY','PRIVATE_SHEET_CANARY',player['id'],pc['id'],session['id'],casting['id'],'player_label','attribution_json'):
            assert forbidden not in serialized,forbidden
        assert 'CHRONOLOGICAL CONVERSATION DATA' in serialized
        assert 'contact_ref' in serialized
        history,summary=app.state.conversations.context(app.state.conversations.history(active['conversation_id'])[-1]['id'])
        assert 'PRIVATE_' not in json.dumps(history)+summary
        assert all('attribution' not in turn and 'config' not in turn for turn in history)
    finally:client.portal.call(http.aclose)


def test_reviewed_audio_freezes_manual_selection_and_preserves_retry(ctx):
    client,app,*_=ctx
    *_,selection=table(ctx);active=activate(ctx)
    capture=checked(client.post(f"/api/activations/{active['id']}/recordings?client_id={active['client_id']}&command_id={uid()}",content=b'audio'))
    async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
    client.portal.call(wait)
    body={'client_id':active['client_id'],'command_id':uid(),'text':'A complete player utterance.','attribution':selection}
    endpoint=f"/api/activations/{active['id']}/recordings/{capture['id']}/submit"
    turn=checked(client.post(endpoint,json=body));drain(ctx)
    assert checked(client.post(endpoint,json=body))['id']==turn['id']
    assert client.post(endpoint,json={**body,'attribution':None}).status_code==409
    with app.state.library.transaction() as db:db.execute("UPDATE conversation_turns SET state='failed' WHERE id=?",(turn['id'],))
    checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert app.state.conversations.turn(turn['id'])['attribution']==turn['attribution']


def test_campaign_character_export_remaps_contacts_and_retains_roster_scope(ctx):
    client,app,chars,*_=ctx
    *_,selection=table(ctx);active=activate(ctx);checked(speak(ctx,active,selection));drain(ctx)
    campaign=chars[0]['campaign_id']
    checked(client.post(f'/api/campaigns/{campaign}/players',json={'label':'UNRELATED_PLAYER_CANARY'}))
    packages=Portability(app.state.library,app.state.settings.data_dir)
    raw=packages.export(campaign,chars[0]['id'])
    assert b'UNRELATED_PLAYER_CANARY' not in unpack(raw)[1]['records.json']
    result=packages.apply_import(raw,digest(raw))
    imported=checked(client.get(f"/api/campaigns/{result['campaign_id']}/characters"))[0]
    conv=checked(client.get(f"/api/characters/{imported['id']}/conversations"))[0]
    turn=checked(client.get(f"/api/conversations/{conv['id']}/turns"))[0]
    contact=checked(client.get(f"/api/characters/{imported['id']}/acquaintances"))[0]
    assert turn['reply_to']==contact['public_ref']
    assert turn['attribution']['private']['player_character_id']==contact['player_character_id']
    with app.state.db.connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_schema8_package_import_gets_empty_roster_and_legacy_gm_turns(ctx):
    client,app,chars,*_=ctx;active=activate(ctx)
    checked(speak(ctx,active,None));drain(ctx)
    packages=Portability(app.state.library,app.state.settings.data_dir)
    manifest,files=unpack(packages.export(chars[0]['campaign_id']))
    rows=json.loads(files['records.json']);rows={k:v for k,v in rows.items() if k in LEGACY_TABLES}
    from legacy_model_packages import without_model_configuration
    without_model_configuration(rows)
    for row in rows['conversation_turns']:row.pop('attribution_json')
    [r.pop('language',None) for r in rows['campaigns']]
    files['records.json']=json.dumps(rows).encode();manifest['schema_version']=8
    manifest['files']['records.json']={'sha256':digest(files['records.json']),'bytes':len(files['records.json'])}
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w') as archive:
        archive.writestr('manifest.json',json.dumps(manifest))
        for name,value in files.items():archive.writestr(name,value)
    raw=output.getvalue();result=packages.apply_import(raw,digest(raw))
    assert checked(client.get(f"/api/campaigns/{result['campaign_id']}/table-roster"))=={'players':[],'player_characters':[],'sessions':[],'castings':[]}
