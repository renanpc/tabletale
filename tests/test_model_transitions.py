import json
import asyncio
import pytest
from test_model_settings import configured,connection,selection,pc
from test_conversations import ctx,activate,assign_voice,submit,drain,uid
from test_table import checked
from rpg_platform.portability import Portability,digest


def choice(ctx,model='next-model'):
    c=connection(ctx);return selection(ctx,'/api/model-selections/application',c['id'],model)['effective']


def apply(ctx,active,selected,command=None,sequence=2):
    return ctx[0].post(f"/api/activations/{active['id']}/apply-model",json={'client_id':active['client_id'],'command_id':command or uid(),'selection_sequence':sequence,'expected_selection':selected})


def test_model_only_apply_keeps_conversation_frozen_profile_voice_and_sources(configured):
    ctx,_=configured;assign_voice(ctx);active=activate(ctx);old_profile=active['config']['profile_revision_id'];old_voice=active['config']['voice_revision_id']
    char=checked(ctx[0].get(f"/api/characters/{ctx[2][0]['id']}"));char=checked(ctx[0].post(f"/api/characters/{char['id']}/publish",json={'expected_version':char['version'],'name':char['name'],'description':char['description'],'tags':char['tags'],'favorite':char['favorite'],'draft_profile':'A changed published profile.','response_overrides':char['response_overrides']}))
    selected=choice(ctx);changed=checked(apply(ctx,active,selected));assert changed['config']['profile_revision_id']==old_profile!=char['profile_revision_id'] and changed['config']['voice_revision_id']==old_voice
    assert changed['conversation_id']==active['conversation_id'] and changed['config']['model_selection']==selected
    assert not ctx[4].calls and not ctx[6].calls
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM conversations').fetchone()[0]==len(ctx[3]) and db.execute('SELECT count(*) FROM conversation_turns').fetchone()[0]==0
    turn=submit(ctx,changed);drain(ctx);assert ctx[1].state.conversations.turn(turn['id'])['config']['model']==selected['model']


def test_model_apply_idempotency_stale_choice_and_controller_boundaries(configured):
    ctx,_=configured;active=activate(ctx);selected=choice(ctx);command=uid()
    next_choice=choice(ctx,'newer-model');assert apply(ctx,active,selected).status_code==409
    assert ctx[1].state.conversations.is_current(active['id'])
    changed=checked(apply(ctx,active,next_choice,command));again=checked(apply(ctx,active,next_choice,command));assert changed['id']==again['id']
    assert apply(ctx,active,selected,command).status_code==409
    assert apply(ctx,active,next_choice,sequence=1).status_code==409
    stranger={**active,'client_id':uid()};assert apply(ctx,stranger,next_choice,sequence=3).status_code==409


def test_model_apply_cancels_old_output_and_retains_all_pending_player_words(configured):
    ctx,_=configured;assign_voice(ctx);active=activate(ctx);ctx[4].started=asyncio.Event();ctx[4].gate=asyncio.Event();old=submit(ctx,active,'First player asks about payment.')
    async def started():await asyncio.wait_for(ctx[4].started.wait(),3)
    ctx[0].portal.call(started);selected=choice(ctx);changed=checked(apply(ctx,active,selected));drain(ctx)
    assert ctx[1].state.conversations.turn(old['id'])['state']=='obsolete' and not ctx[6].calls
    ctx[4].gate=None;ctx[4].started=None;submit(ctx,changed,'Second player asks about the destination.');drain(ctx)
    assert 'First player asks about payment.' in ctx[4].calls[-1][2] and 'Second player asks about the destination.' in ctx[4].calls[-1][2]


def test_current_model_retry_audits_choice_preserves_input_and_lost_ack(configured):
    ctx,_=configured;active=activate(ctx);ctx[4].failure='Fixture outage';turn=submit(ctx,active,'Answer all these saved words.');drain(ctx)
    before=ctx[1].state.conversations.turn(turn['id']);selected=choice(ctx);command=uid();path=f"/api/activations/{active['id']}/turns/{turn['id']}/retry-current-model"
    body={'client_id':active['client_id'],'command_id':command,'expected_attempt':1,'expected_selection':selected}
    ctx[4].failure=None;checked(ctx[0].post(path,json=body));drain(ctx);again=checked(ctx[0].post(path,json=body));assert again['attempt']==2
    after=ctx[1].state.conversations.turn(turn['id']);assert after['user_text']==before['user_text'] and after['config']['profile_revision_id']==before['config']['profile_revision_id'] and after['config']['model']==selected['model']
    attempts=checked(ctx[0].get(f"/api/turns/{turn['id']}/attempts"));assert attempts[0]['config']['model']==before['config']['model'] and attempts[0]['context']['model_retry']['choice']==selected
    assert ctx[0].post(path.removesuffix('retry-current-model')+'retry',json={k:v for k,v in body.items() if k!='expected_selection'}).status_code==409
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id']);assert packages.apply_import(raw,digest(raw))['campaign_id']!=ctx[2][0]['campaign_id']


def test_current_retry_rejects_stale_choice_before_changing_attempt_or_sources(configured):
    ctx,_=configured;active=activate(ctx);ctx[4].failure='Fixture outage';turn=submit(ctx,active);drain(ctx);selected=choice(ctx);choice(ctx,'newer')
    response=ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry-current-model",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1,'expected_selection':selected})
    assert response.status_code==409 and ctx[1].state.conversations.turn(turn['id'])['attempt']==1


@pytest.mark.parametrize('use_current',[False,True])
def test_retry_from_another_tab_uses_activation_owner_without_rewriting_input_identity(configured,use_current):
    ctx,_=configured;assign_voice(ctx);first=activate(ctx);command=uid()
    ctx[4].failure='Original model unavailable';turn=submit(ctx,first,'Keep both sentences. What is the destination?',command);drain(ctx)
    selected=choice(ctx,'qwen/qwen3.5-9b');second=activate(ctx,client_id=uid())
    path=f"/api/activations/{second['id']}/turns/{turn['id']}/"+('retry-current-model' if use_current else 'retry')
    body={'client_id':second['client_id'],'command_id':uid(),'expected_attempt':1,**({'expected_selection':selected} if use_current else {})}
    assert ctx[0].post(path,json={**body,'client_id':first['client_id']}).status_code==409
    ctx[4].failure=None;checked(ctx[0].post(path,json=body));drain(ctx)
    result=ctx[1].state.conversations.turn(turn['id'])
    assert result['state']=='completed' and result['audio_chunks'] and result['attempt']==2
    assert result['client_id']==first['client_id'] and result['command_id']==command and result['activation_id']==second['id']
    assert ctx[4].calls[-1][0]['model']==(selected['model'] if use_current else first['config']['model'])
    assert str(ctx[6].calls[-1].context.client_id)==second['client_id']
    assert ctx[1].state.speech.scope_current(ctx[6].calls[-1])
    assert checked(ctx[0].post(path,json=body))['attempt']==2
    assert submit(ctx,first,'Keep both sentences. What is the destination?',command)['id']==turn['id']
    assert len(checked(ctx[0].get(f"/api/conversations/{first['conversation_id']}/turns")))==1
    activate(ctx,index=1,client_id=second['client_id'],sequence=2)
    assert not ctx[1].state.speech.scope_current(ctx[6].calls[-1])


def test_connection_ui_authorization_and_capabilities_never_generate(configured):
    ctx,_=configured;c=connection(ctx,'openai','cloud')
    assert checked(ctx[0].get('/api/model-connections'))['can_manage_credentials'] is False
    assert checked(pc(ctx,'/api/model-connections',None,method='GET'))['can_manage_credentials'] is True
    # Install native policy without granting a key or making network requests.
    from rpg_platform.model_providers.router import LanguageModelRouter
    ctx[1].state.coordinator.language=LanguageModelRouter(ctx[1].state.settings,None,models=ctx[1].state.models)
    policy=checked(ctx[0].get(f"/api/model-connections/{c['id']}/capabilities?model=gpt-4.1-mini"));assert policy['temperature'] and policy['api_mode']=='responses'
    assert not ctx[4].calls


@pytest.mark.parametrize('scope',['campaign','npc'])
def test_archived_scope_cannot_change_model(configured,scope):
    ctx,_=configured;cid=ctx[2][0]['campaign_id'];char=ctx[2][0]['id'];c=connection(ctx)
    campaign=checked(ctx[0].get('/api/campaigns'))[0];checked(ctx[0].put(f'/api/campaigns/{cid}',json={'expected_version':campaign['version'],'name':campaign['name'],'description':campaign['description'],'language':campaign['language'],'archived':True}))
    path=f'/api/campaigns/{cid}/model-selection' if scope=='campaign' else f'/api/characters/{char}/model-selection'
    assert ctx[0].put(path,json={'expected_version':0,'connection_id':c['id'],'model':'new'}).status_code==409
