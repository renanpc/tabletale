import asyncio
import json
import httpx
import pytest
from rpg_platform.config import Settings
from rpg_platform.model_providers.basalt import BasaltAdapter
from rpg_platform.model_providers.contracts import ModelCompleted,ModelSelection,NpcRequest,ProviderError,TextDelta
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.readiness import CatalogueCache
from rpg_platform.model_providers.settings import endpoint_for
from test_conversations import ctx,activate,submit,drain
from test_model_settings import connection,selection
from test_table import checked

CHOICE=ModelSelection('basalt','qwen4-35b-a3b','http://127.0.0.1:8080')
REQUEST=NpcRequest(('NPC profile. ','Private scene context.'),'Quanto paga?','pt-BR',50,3,512,.5)
MODELS={'object':'list','data':[{'id':CHOICE.model,'owned_by':'basalt','status':{'value':'loaded'},'asleep':False,'meta':{'n_ctx':32768},'architecture':{'output_modalities':['text']}}]}
HEALTH={'status':'ok','service':'basalt','model':CHOICE.model,'loaded':True,'loading':False}
STREAM='data: {"choices":[{"delta":{"reasoning_content":"PRIVATE_THINKING"}}]}\n\ndata: {"model":"qwen4-35b-a3b","choices":[{"delta":{"content":"São dez moedas. Aceita?"},"finish_reason":"stop"}],"usage":{"prompt_tokens":12,"completion_tokens":7}}\n\ndata: [DONE]\n\n'


def test_native_discovery_health_and_stream_with_basalt_thinking_controls():
    async def run():
        sent=[]
        def respond(req):
            sent.append(req)
            if req.url.path=='/v1/models':return httpx.Response(200,json=MODELS)
            if req.url.path=='/health':return httpx.Response(200,json=HEALTH)
            assert req.url.path=='/v1/chat/completions'
            return httpx.Response(200,text=STREAM)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            adapter=BasaltAdapter(Settings(),http)
            assert (await adapter.check(CHOICE)).state=='ready'
            events=[e async for e in adapter.stream(REQUEST,CHOICE)]
            assert ''.join(e.text for e in events if isinstance(e,TextDelta))=='São dez moedas. Aceita?'
            done=events[-1];assert isinstance(done,ModelCompleted) and done.provider=='basalt' and done.usage.output_tokens==7
        body=json.loads(sent[-1].content)
        assert body['messages'][0]['content']==REQUEST.system
        assert body['reasoning_effort']=='none' and body['enable_thinking'] is False
        assert 'chat_template_kwargs' not in body and '/no_think' not in str(body)
        assert body['temperature']==.5 and body['max_tokens']==512
        assert [r.url.path for r in sent]==['/health','/v1/models','/v1/chat/completions']
    asyncio.run(run())


@pytest.mark.parametrize('models,state',[
    (MODELS,'ready'),({'data':[{'id':CHOICE.model}]},'ready'),
    ({'data':[{'id':CHOICE.model,'status':{'value':'loading'}}]},'loading'),
    ({'data':[{'id':CHOICE.model,'status':{'value':'unloaded'},'asleep':True}]},'ready'),
    ({'data':[{'id':'other'}]},'unavailable'),({'data':[]},'unavailable'),
    ({'data':[{'id':CHOICE.model,'architecture':{'output_modalities':['audio']}}]},'unavailable')])
def test_selected_model_readiness_without_loading_or_waking_models(models,state):
    async def run():
        calls=[]
        def respond(req):
            calls.append(req);return httpx.Response(200,json=HEALTH if req.url.path=='/health' else models)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            assert (await BasaltAdapter(Settings(),http).check(CHOICE)).state==state
        assert all(r.method=='GET' for r in calls)
    asyncio.run(run())


@pytest.mark.parametrize('status,state',[(503,'loading'),(401,'unavailable'),(404,'unavailable')])
def test_health_failure_does_not_generate_or_fallback(status,state):
    async def run():
        calls=[]
        def respond(req):calls.append(req.url.path);return httpx.Response(status)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            assert (await BasaltAdapter(Settings(),http).check(CHOICE)).state==state
        assert calls==['/health']
    asyncio.run(run())


@pytest.mark.parametrize('body',[{}, {'data':{}},{'data':[{'id':''}]},{'data':[{'id':'a','architecture':[]}]},{'data':[{'id':'a','status':{'value':[]}}]}])
def test_invalid_catalogue_has_safe_provider_error(body):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,json=body))) as http:
            with pytest.raises(ProviderError) as error:await BasaltAdapter(Settings(),http).discover_models(CHOICE)
            assert error.value.provider=='basalt' and 'PRIVATE_BODY' not in str(error.value)
    asyncio.run(run())


@pytest.mark.parametrize('stream',[STREAM.replace('"stop"','"length"'),'data: [DONE]\n\n','data: {"error":{"message":"PRIVATE_BODY"}}\n\n'])
def test_incomplete_or_failed_stream_never_completes(stream):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,text=stream))) as http:
            events=[]
            with pytest.raises(ProviderError) as error:
                async for event in BasaltAdapter(Settings(),http).stream(REQUEST,CHOICE):events.append(event)
            assert error.value.provider=='basalt' and 'PRIVATE_BODY' not in str(error.value)
            assert not any(isinstance(e,ModelCompleted) for e in events)
    asyncio.run(run())


def test_loopback_only_and_no_cloud_mode():
    assert endpoint_for('basalt','local')==CHOICE.endpoint
    from rpg_platform.library import LibraryError
    for mode,url in [('cloud',None),('local','http://localhost:8080/v1'),('local','https://example.com'),('local','http://user:key@localhost:8080')]:
        with pytest.raises(LibraryError):endpoint_for('basalt',mode,url)


def test_authenticated_catalogue_is_rejected_with_actionable_safe_message():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(401,text='PRIVATE_BODY'))) as http:
            with pytest.raises(ProviderError) as error:await BasaltAdapter(Settings(),http).discover_models(CHOICE)
            assert error.value.status==401 and 'API key' in str(error.value) and 'PRIVATE_BODY' not in str(error.value)
    asyncio.run(run())


def test_health_loading_flag_applies_only_to_selected_model():
    async def run():
        for model,state in [(CHOICE.model,'loading'),('another','ready')]:
            def respond(req):return httpx.Response(200,json=HEALTH|{'model':model,'loading':True} if req.url.path=='/health' else MODELS)
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
                assert (await BasaltAdapter(Settings(),http).check(CHOICE)).state==state
    asyncio.run(run())


def test_api_selection_sample_and_actual_npc_execution_provenance(ctx):
    app=ctx[1];c=connection(ctx,'basalt');assert c['endpoint']==CHOICE.endpoint and not c['credential']['required']
    selection(ctx,'/api/model-selections/application',c['id'],CHOICE.model);sent=[]
    def respond(req):
        sent.append(req)
        if req.url.path=='/health':return httpx.Response(200,json=HEALTH)
        if req.url.path=='/v1/models':return httpx.Response(200,json=MODELS)
        assert req.url.path=='/v1/chat/completions';return httpx.Response(200,text=STREAM)
    async def install():
        http=httpx.AsyncClient(transport=httpx.MockTransport(respond));engine=LanguageModelRouter(app.state.settings,http,models=app.state.models)
        app.state.coordinator.language=engine;app.state.model_catalogue=CatalogueCache(app.state.models,engine);return http
    http=ctx[0].portal.call(install)
    try:
        catalogue=checked(ctx[0].get(f"/api/model-connections/{c['id']}/catalogue"));assert catalogue['state']=='ready' and catalogue['models'][0]['id']==CHOICE.model
        assert all(r.method=='GET' for r in sent)
        sample=checked(ctx[0].post(f"/api/model-connections/{c['id']}/test-reply",json={'expected_version':1,'model':CHOICE.model}));assert sample['state']=='ready' and sample['result']['provider']=='basalt'
        wrong=checked(ctx[0].post(f"/api/model-connections/{c['id']}/check",json={'expected_version':1,'model':'missing'}));assert wrong['state']=='unavailable'
        active=activate(ctx);turn=submit(ctx,active);drain(ctx)
        details=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"))
        assert details[0]['selection']['provider']=='basalt' and details[0]['result']['provider']=='basalt' and details[0]['state']=='completed'
        assert all(r.url.port==8080 for r in sent)
    finally:ctx[0].portal.call(http.aclose)
