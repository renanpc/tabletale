import asyncio
import json
import sqlite3
import pytest
from test_conversations import ctx, activate, submit, drain, uid

def entry(ctx,**changes):
    client,_,chars,*_=ctx
    values={'title':'Secret','text':'The private password is amber.','visibility':'selected','recipients':[chars[0]['id']],'status':'approved',**changes}
    response=client.post(f"/api/campaigns/{chars[0]['campaign_id']}/knowledge",json=values)
    assert response.status_code==201,response.text
    return response.json()

def revise(ctx,item,**changes):
    keys=('title','text','kind','classification','visibility','recipients','status','position','provenance')
    return ctx[0].put(f"/api/knowledge/{item['id']}",json={**{k:item[k] for k in keys},'change_note':'GM correction','expected_version':item['version'],**changes})

def test_private_common_gm_suggestions_and_future_events_never_leak(ctx):
    client,app,chars,_,language,*_=ctx;campaign=chars[0]['campaign_id']
    secret=entry(ctx);entry(ctx,title='GM spoiler',text='The villain is a glass dragon.',visibility='gm',recipients=[])
    common=entry(ctx,title='Weather',text='It is raining.',visibility='common',recipients=[])
    entry(ctx,title='Suggestion',text='Unapproved prophecy.',status='suggested')
    future=entry(ctx,title='Future event',text='A bridge was destroyed.',kind='event',classification='outcome',position=5,visibility='common',recipients=[])
    for index in (0,1):
        active=activate(ctx,index);turn=submit(ctx,active);drain(ctx)
        context=language.calls[-1][0]['knowledge'];texts=json.dumps(context)
        assert 'raining' in texts and 'glass dragon' not in texts and 'prophecy' not in texts and 'destroyed' not in texts
        assert ('amber' in texts)==(index==0)
        assert app.state.conversations.turn(turn['id'])['config']['knowledge']==context
    assert revise(ctx,secret,recipients=[c['id'] for c in chars[:2]]).status_code==200
    active=activate(ctx,1);submit(ctx,active);drain(ctx);assert 'amber' in json.dumps(language.calls[-1][0]['knowledge'])
    response=client.put(f'/api/campaigns/{campaign}/scene',json={'position':5,'label':'After the bridge fell','expected_version':1});assert response.status_code==200
    assert future['revision_id'] in [v['id'] for v in client.get(f"/api/characters/{chars[1]['id']}/knowledge-context").json()['entries']]
    assert common['revision_id']!=common['id']

def test_corrections_have_immutable_provenance_and_do_not_rewrite_turns(ctx):
    client,app,chars,_,language,*_=ctx;active=activate(ctx)
    original=submit(ctx,active,'The bridge may have collapsed; this is only a rumor.');drain(ctx)
    suggestion=client.post(f"/api/campaigns/{chars[0]['campaign_id']}/knowledge/suggest",json={'turn_id':original['id']}).json()
    assert suggestion['status']=='suggested' and suggestion['classification']=='belief'
    assert not client.get(f"/api/characters/{chars[0]['id']}/knowledge-context").json()['entries']
    corrected=revise(ctx,suggestion,text='The bridge is intact.',status='approved',classification='fact').json()
    turn=submit(ctx,active,'Is the bridge passable?');drain(ctx)
    assert corrected['revision_id'] in [x['id'] for x in language.calls[-1][0]['knowledge']['entries']]
    assert suggestion['source_quote']==corrected['source_quote']==original['user_text']
    assert app.state.conversations.turn(original['id'])['user_text']==original['user_text']
    assert revise(ctx,corrected,status='rejected').status_code==200
    assert app.state.conversations.turn(turn['id'])['config']['knowledge']['entries'][0]['text']=='The bridge is intact.'
    history=client.get(f"/api/knowledge/{suggestion['id']}/revisions").json();assert len(history)==3
    with app.state.db.connect() as db:
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE knowledge_revisions SET text='changed' WHERE id=?",(history[0]['id'],))
    assert revise(ctx,suggestion,text='Stale edit').status_code==409

def test_npc_suggestions_are_intentions_not_established_outcomes(ctx):
    client,_,chars,*_=ctx;active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    result=client.post(f"/api/campaigns/{chars[0]['campaign_id']}/knowledge/suggest",json={'turn_id':turn['id'],'source_role':'npc'}).json()
    assert result['classification']=='intent' and result['status']=='suggested' and result['source_role']=='npc'
    assert result['source_quote'] and result['recipients']==[chars[0]['id']]

def test_context_is_frozen_when_turn_is_accepted_not_after_generation_starts(ctx):
    client,app,_,_,language,*_=ctx;item=entry(ctx);active=activate(ctx)
    async def gate():language.gate=asyncio.Event();language.started=asyncio.Event()
    client.portal.call(gate);turn=submit(ctx,active);client.portal.call(language.started.wait)
    assert revise(ctx,item,text='The password is violet.').status_code==200
    client.portal.call(language.gate.set);drain(ctx)
    assert 'amber' in json.dumps(app.state.conversations.turn(turn['id'])['config']['knowledge'])
    submit(ctx,active);drain(ctx);assert 'violet' in json.dumps(language.calls[-1][0]['knowledge'])

def test_scope_validation_archival_scene_conflicts_and_context_bounds(ctx):
    client,_,chars,*_=ctx;campaign=chars[0]['campaign_id']
    other=client.post('/api/campaigns',json={'name':'Other'}).json();char=client.post(f"/api/campaigns/{other['id']}/characters",json={'name':'Other NPC'}).json()
    assert client.post(f'/api/campaigns/{campaign}/knowledge',json={'title':'Bad','text':'Bad','visibility':'selected','recipients':[char['id']]}).status_code==422
    assert client.post(f'/api/campaigns/{campaign}/knowledge',json={'title':'Bad','text':'Bad','visibility':'selected'}).status_code==422
    assert client.put(f'/api/campaigns/{campaign}/scene',json={'position':2,'label':'Now','expected_version':9}).status_code==409
    for i in range(8):entry(ctx,title=str(i),text='Long reference. '*120)
    context=client.get(f"/api/characters/{chars[0]['id']}/knowledge-context").json()
    assert context['omitted_count']>0 and len(json.dumps(context['entries'],ensure_ascii=False))<10100

def test_actual_model_request_has_only_allowed_facts_and_one_system_message(ctx):
    import httpx
    from rpg_platform.turn_engines import LocalLanguageModel
    client,app,chars,*_=ctx;entry(ctx);entry(ctx,title='Hidden',text='Never reveal sapphire',visibility='gm',recipients=[])
    requests=[]
    def transport(request):
        requests.append(json.loads(request.content));return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Aye.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
            adapter=LocalLanguageModel(app.state.settings,http)
            config={'profile':'Gundren','preferences':{'max_sentences':3,'max_words':55,'temperature':.65},'model':'local','knowledge':client_context}
            return ''.join([x async for x in adapter.stream(config,[],'What do you know?')])
    client_context=client.get(f"/api/characters/{chars[0]['id']}/knowledge-context").json();assert client.portal.call(run)=='Aye.'
    prompt=json.dumps(requests[0]);assert 'amber' in prompt and 'sapphire' not in prompt
    assert [m['role'] for m in requests[0]['messages']]==['system','user']
