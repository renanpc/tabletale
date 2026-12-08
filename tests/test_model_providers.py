import asyncio
import copy
from dataclasses import FrozenInstanceError,replace
import json
from pathlib import Path

import httpx
import pytest

from rpg_platform.config import Settings
from rpg_platform.app import create_app
from rpg_platform.model_providers.contracts import ModelCompleted,ModelSelection,ProviderError,TextDelta
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.streams import closing_stream,completed_text
from rpg_platform.npc_request import build_npc_request
from rpg_platform.turn_engines import LocalLanguageModel
from test_conversations import ctx,activate,assign_voice,drain,submit,uid,Speech,Transcriber
from fastapi.testclient import TestClient


CASES=json.loads((Path(__file__).parent/'fixtures/lmstudio_pre_provider_payloads.json').read_text('utf-8'))
CONFIG=CASES[0]['config']


async def collect(iterator):return [item async for item in iterator]


@pytest.mark.parametrize('case',CASES,ids=lambda c:c['name'])
def test_original_payloads_are_preserved_exactly_through_router_and_legacy_interface(case):
    async def scenario():
        sent=[]
        def respond(request):
            assert str(request.url)=='http://127.0.0.1:1234/v1/chat/completions'
            sent.append(json.loads(request.content))
            return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"São dez moedas. Aceita?"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            for kind in (LanguageModelRouter,LocalLanguageModel):
                assert ''.join(await collect(kind(Settings(),http).stream(case['config'],case['history'],case['text'])))=='São dez moedas. Aceita?'
        assert sent==[case['expected_payload']]*2
    asyncio.run(scenario())


def test_canonical_context_is_immutable_provider_neutral_and_keeps_public_group_evidence():
    case=copy.deepcopy(CASES[1]);request=build_npc_request(case['config'],case['history'],case['text'])
    assert '/no_think' not in request.system and 'chat_template_kwargs' not in request.system
    assert 'PRIVATE_' not in request.system+request.user_text
    directed=json.loads(request.user_text)['contributions'];assert len(directed)==2
    assert [m['text'] for m in directed]==['Quanto você paga?','Qual é o destino?']
    assert directed[0]['simultaneous_groups']==directed[1]['simultaneous_groups']==['overlap-1']
    assert request.max_words==110 and request.max_sentences==6 and request.max_output_tokens==1024
    assert 'Earlier question 1.' not in request.system and 'Earlier question 2.' in request.system
    assert 'npc_heard_text": ""' in request.system and 'interrupted_or_incomplete' in request.system
    assert 'corrected' in request.system and 'PENDING DIRECTED INPUT' in request.system
    assert 'Hire reliable escorts' in request.system and 'Ten gold per escort' in request.system
    case['config']['profile']='CHANGED';case['config']['group_utterances'][0]['text']='CHANGED'
    assert 'CHANGED' not in request.system+request.user_text
    with pytest.raises(FrozenInstanceError):request.user_text='changed'


def frame(content=None,reason=None,**extra):
    delta={} if content is None else {'content':content}
    return 'data: '+json.dumps({'choices':[{'delta':delta,'finish_reason':reason}],**extra},ensure_ascii=False)+'\n\n'


class Fragmented(httpx.AsyncByteStream):
    def __init__(self,body):self.body=body.encode('utf-8');self.closed=False
    async def __aiter__(self):
        for i in range(0,len(self.body),3):yield self.body[i:i+3]
    async def aclose(self):self.closed=True


def test_fragmented_unicode_sse_only_emits_text_and_explicit_normalized_completion():
    async def scenario():
        thinking='data: {"choices":[{"delta":{"reasoning_content":"PRIVATE_THINKING"}}]}\n\n'
        usage='data: {"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":7,"prompt_tokens_details":{"cached_tokens":3},"completion_tokens_details":{"reasoning_tokens":2}}}\n\n'
        stream=Fragmented(': ping\n\nevent: message\ndata: {"choices":\ndata: [{"delta":{"role":"assistant"}}]}\n\n'+thinking+frame('São dez ')+frame('moedas. Aceita?','stop')+usage+'data: [DONE]\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,headers={'x-request-id':'fixture-id'},stream=stream))) as http:
            router=LanguageModelRouter(Settings(),http);events=await collect(router.stream_events(CONFIG,[],'Question?'))
        assert stream.closed and len(events)==3 and isinstance(events[-1],ModelCompleted)
        assert ''.join(e.text for e in events if isinstance(e,TextDelta))=='São dez moedas. Aceita?'
        done=events[-1];assert done.finish_reason=='stop' and done.request_id=='fixture-id'
        assert done.usage.input_tokens==12 and done.usage.output_tokens==7 and done.usage.cached_input_tokens==3 and done.usage.reasoning_tokens==2
        assert 0<=done.first_text_seconds<=done.total_seconds
    asyncio.run(scenario())


@pytest.mark.parametrize('body,code',[
    (frame('Complete punctuation?')+'data: [DONE]\n','incomplete'),
    (frame('Incomplete','stop'),'incomplete'),
    (frame('.','stop'),'incomplete'),
    (frame('Cut off','length'),'incomplete'),
    ('data: [DONE]\n','incomplete'),
    ('data: {"choices":[{"delta":{"tool_calls":[{"function":{"name":"x"}}]},"finish_reason":"tool_calls"}]}\n\n','unsupported_output'),
    ('data: {"choices":[{"delta":{"refusal":"No"},"finish_reason":"stop"}]}\n\n','unsupported_output'),
    ('data: {"choices":[{"delta":{"content":[{"text":"Wrong type"}]}}]}\n\n','invalid_response'),
    ('data: not json\n\n','invalid_response'),
    (frame('Finished?','stop')+frame('More?'),'invalid_response'),
    (frame('Finished?','stop')+'data: {"error":{"message":"PRIVATE_REQUEST_BODY"}}\n\n','generation_failed'),
])
def test_legacy_and_router_do_not_accept_invalid_or_incomplete_streams(body,code):
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,text=body))) as http:
            with pytest.raises(ProviderError) as caught:await collect(LocalLanguageModel(Settings(),http).stream(CONFIG,[],'Question?'))
        assert caught.value.code==code and 'PRIVATE_REQUEST_BODY' not in str(caught.value)
    asyncio.run(scenario())


@pytest.mark.parametrize('events',[
    [TextDelta('Sounds complete?')],
    [TextDelta('Sounds complete?'),{'type':'thinking','text':'PRIVATE_REASONING'}],
    [TextDelta('Sounds complete?'),ModelCompleted('fixture','fixture','stop'),TextDelta('More?')],
    [TextDelta('Sounds complete?'),ModelCompleted('fixture','fixture','stop'),ModelCompleted('fixture','fixture','stop')],
    [TextDelta('Sounds complete?'),ModelCompleted('fixture','fixture','length')],
])
def test_fake_provider_must_finish_once_and_cannot_emit_untyped_or_post_completion_output(events):
    async def source():
        for event in events:yield event
    with pytest.raises(ProviderError):asyncio.run(collect(completed_text(source())))


def test_check_uses_frozen_model_and_discovery_never_loads_or_generates():
    async def scenario():
        seen=[]
        def response(request):
            seen.append(request)
            return httpx.Response(200,json={'models':[{'type':'llm','key':'downloaded-key','loaded_instances':[{'id':'frozen-model'}]},{'type':'embedding','key':'exclude','loaded_instances':[]}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as http:
            router=LanguageModelRouter(Settings(lm_studio_model='different-current-setting'),http)
            await router.check({**CONFIG,'model':'frozen-model'})
            catalogue=await router.discover_models(CONFIG)
        assert [(m.id,m.loaded) for m in catalogue.models]==[('frozen-model',True),('downloaded-key',False)]
        assert len(seen)==2 and all(r.method=='GET' and r.url.path=='/api/v1/models' for r in seen)
    asyncio.run(scenario())


@pytest.mark.parametrize('provider',['unknown_provider',None,{}])
def test_unknown_provider_has_no_implicit_local_fallback_or_network_request(provider):
    async def scenario():
        calls=[]
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:calls.append(req))) as http:
            with pytest.raises(ProviderError,match='not configured'):await collect(LanguageModelRouter(Settings(),http).stream({**CONFIG,'model_provider':provider},[],'Question?'))
        assert not calls
    asyncio.run(scenario())


def test_another_registered_adapter_receives_the_same_context_without_lm_studio_options():
    class Adapter:
        async def stream(self,request,selection):
            assert selection.provider=='fixture' and request.language=='pt-BR'
            assert '/no_think' not in request.system
            yield TextDelta('Qual é sua proposta?');yield ModelCompleted('fixture',selection.model,'stop')
    async def scenario():
        router=LanguageModelRouter(Settings(),None,adapters={'fixture':Adapter()})
        assert ''.join(await collect(router.stream({**CONFIG,'model_provider':'fixture'},[],'Question?')))=='Qual é sua proposta?'
    asyncio.run(scenario())


@pytest.mark.parametrize('cancel',[False,True])
def test_http_stream_is_closed_on_consumer_exit_or_task_cancellation(cancel):
    async def scenario():
        entered=asyncio.Event();closed=asyncio.Event();hold=asyncio.Event()
        class Gate(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield frame('Partial?').encode();entered.set();await hold.wait()
            async def aclose(self):closed.set()
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Gate()))) as http:
            router=LanguageModelRouter(Settings(),http)
            if cancel:
                task=asyncio.create_task(collect(router.stream(CONFIG,[],'Question?')));await entered.wait();task.cancel()
                with pytest.raises(asyncio.CancelledError):await task
            else:
                async with closing_stream(router.stream(CONFIG,[],'Question?')) as iterator:assert await anext(iterator)=='Partial?'
            assert closed.is_set()
    asyncio.run(scenario())


@pytest.mark.parametrize('terminal',[False,True])
def test_coordinator_requires_completed_event_before_local_tts_and_preserves_question(ctx,terminal):
    class Engine:
        async def stream_events(self,config,history,text):
            yield TextDelta('Preciso de escoltas. Aceitam?')
            if terminal:yield ModelCompleted('fixture',config['model'],'stop')
        async def stream(self,*args):raise AssertionError('New engines must use the event boundary');yield ''
    assign_voice(ctx);ctx[1].state.coordinator.language=Engine();active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    after=ctx[1].state.conversations.turn(turn['id'])
    assert after['state']==('completed' if terminal else 'failed')
    if terminal:
        assert after['assistant_text']=='Preciso de escoltas. Aceitam?' and ctx[6].calls
        assert any('Aceitam?' in s.text for s in ctx[6].calls)
    else:assert not ctx[6].calls and not after['audio_chunks']


def test_new_event_engine_switch_closes_generation_and_cannot_synthesize_obsolete_reply(ctx):
    class Engine:
        def __init__(self):self.entered=asyncio.Event();self.closed=asyncio.Event();self.hold=asyncio.Event()
        async def stream_events(self,config,history,text):
            try:
                yield TextDelta('Old NPC asks?');self.entered.set();await self.hold.wait();yield ModelCompleted('fixture',config['model'],'stop')
            finally:self.closed.set()
    assign_voice(ctx);engine=Engine();ctx[1].state.coordinator.language=engine;owner=uid();active=activate(ctx,client_id=owner)
    turn=submit(ctx,active);ctx[0].portal.call(engine.entered.wait);activate(ctx,1,owner,2);drain(ctx)
    assert engine.closed.is_set() and not ctx[6].calls
    assert ctx[1].state.conversations.turn(turn['id'])['state']=='obsolete'


def test_legacy_model_snapshot_retry_keeps_original_model_and_same_accepted_input(ctx):
    class Engine:
        def __init__(self):self.calls=[]
        async def stream_events(self,config,history,text):
            self.calls.append((copy.deepcopy(config),text));yield TextDelta('The wagon waits?')
            if len(self.calls)>1:yield ModelCompleted('fixture',config['model'],'stop')
    engine=Engine();ctx[1].state.coordinator.language=engine;active=activate(ctx);turn=submit(ctx,active,'Original accepted question.');drain(ctx)
    assert ctx[1].state.conversations.turn(turn['id'])['state']=='failed'
    ctx[1].state.conversations.settings=replace(ctx[1].state.settings,lm_studio_model='changed-after-activation')
    response=ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1})
    assert response.status_code==202,response.text
    drain(ctx);after=ctx[1].state.conversations.turn(turn['id'])
    assert after['state']=='completed' and after['attempt']==2
    assert len(engine.calls)==2 and all(c['model']==active['config']['model'] and 'model_provider' not in c for c,_ in engine.calls)
    assert [text for _,text in engine.calls]==['Original accepted question.']*2


def test_default_application_uses_router_and_only_the_existing_local_endpoint(tmp_path):
    calls=[]
    def respond(request):
        calls.append(request);assert request.url.host=='127.0.0.1' and request.url.port==1234
        if request.method=='GET':return httpx.Response(200,json={'models':[{'type':'llm','loaded_instances':[{'id':'frozen-model'}]}]})
        return httpx.Response(200,text=frame('Qual é sua proposta?','stop')+'data: [DONE]\n')
    app=create_app(Settings(data_dir=tmp_path,lm_studio_model='frozen-model'),transport=httpx.MockTransport(respond),speech_engine=Speech(tmp_path),transcriber=Transcriber())
    with TestClient(app) as client:
        assert isinstance(app.state.coordinator.language,LanguageModelRouter)
        campaign=client.post('/api/campaigns',json={'name':'Fixture','language':'pt-BR'}).json()
        character=client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Gundren'}).json()
        conversation=client.post(f"/api/characters/{character['id']}/conversations",json={'title':'Fixture'}).json()
        active=client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':character['id'],'conversation_id':conversation['id']}).json()
        turn=client.post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':uid(),'text':'Quanto você paga?'}).json()
        client.portal.call(app.state.coordinator.queue.join)
        result=app.state.conversations.turn(turn['id']);assert result['state']=='completed' and result['assistant_text']=='Qual é sua proposta?'
    posts=[json.loads(r.content) for r in calls if r.method=='POST'];assert len(posts)==1
    assert posts[0]['model']=='frozen-model' and 'natural Brazilian Portuguese' in posts[0]['messages'][0]['content']


@pytest.mark.parametrize('failure,code',[(httpx.ReadTimeout('PRIVATE_TRANSPORT_CONTEXT'),'timeout'),(httpx.ConnectError('PRIVATE_TRANSPORT_CONTEXT'),'unavailable'),(503,'http_error')])
def test_transport_errors_are_typed_and_do_not_leak_request_details(failure,code):
    async def scenario():
        def respond(request):
            if isinstance(failure,Exception):raise failure
            return httpx.Response(failure,text='PRIVATE_TRANSPORT_CONTEXT')
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),http).stream(CONFIG,[],'Question?'))
        assert caught.value.code==code and 'PRIVATE_TRANSPORT_CONTEXT' not in str(caught.value)
    asyncio.run(scenario())
