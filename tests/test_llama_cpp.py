import asyncio
import json
import httpx
import pytest
from rpg_platform.config import Settings
from rpg_platform.model_providers.contracts import ModelCompleted,ModelSelection,NpcRequest,ProviderError,TextDelta
from rpg_platform.model_providers.llama_cpp import LlamaCppAdapter
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.readiness import CatalogueCache
from rpg_platform.model_providers.settings import endpoint_for
from test_conversations import ctx,activate,submit,drain
from test_model_settings import connection,selection
from test_table import checked

CHOICE=ModelSelection('llama_cpp','gundren','http://127.0.0.1:8080')
REQUEST=NpcRequest(('NPC profile. ','Private scene context.'),'Quanto paga?','pt-BR',50,3,512,.5)
MODELS={'data':[{'id':'gundren','meta':{'n_ctx_train':32768},'architecture':{'output_modalities':['text']}}]}
STREAM='data: {"model":"gundren","choices":[{"delta":{"reasoning_content":"PRIVATE_THINKING"}}]}\n\ndata: {"choices":[{"delta":{"content":"São dez moedas. Aceita?"},"finish_reason":"stop"}],"usage":{"prompt_tokens":12,"completion_tokens":7}}\n\ndata: [DONE]\n\n'


def test_native_discovery_health_and_stream_use_llama_endpoints_without_lmstudio_directive():
    async def run():
        sent=[]
        def respond(req):
            sent.append(req)
            if req.url.path=='/v1/models':return httpx.Response(200,json=MODELS)
            if req.url.path=='/health':return httpx.Response(200,json={'status':'ok'})
            assert req.url.path=='/v1/chat/completions'
            return httpx.Response(200,text=STREAM)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            adapter=LlamaCppAdapter(Settings(),http)
            assert (await adapter.check(CHOICE)).state=='ready'
            events=[e async for e in adapter.stream(REQUEST,CHOICE)]
            assert ''.join(e.text for e in events if isinstance(e,TextDelta))=='São dez moedas. Aceita?'
            done=events[-1];assert isinstance(done,ModelCompleted) and done.provider=='llama_cpp' and done.usage.output_tokens==7
        body=json.loads(sent[-1].content)
        assert body['messages'][0]['content']==REQUEST.system and '/no_think' not in body['messages'][0]['content']
        assert body['reasoning_effort']=='none' and body['chat_template_kwargs']=={'enable_thinking':False}
        assert all('/api/' not in req.url.path for req in sent)
    asyncio.run(run())


@pytest.mark.parametrize('models,state',[
    (MODELS,'ready'),({'data':[{'id':'gundren'}]},'ready'),({'data':[{'id':'gundren','meta':None}]},'unavailable'),
    ({'data':[{'id':'other'}]},'unavailable'),({'data':[]},'unavailable'),
    ({'data':[{'id':'gundren','architecture':{'output_modalities':['audio']}}]},'unavailable')])
def test_selected_model_readiness_and_legacy_catalogues(models,state):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'status':'ok'} if req.url.path=='/health' else models))) as http:
            assert (await LlamaCppAdapter(Settings(),http).check(CHOICE)).state==state
    asyncio.run(run())


@pytest.mark.parametrize('status,state',[(503,'loading'),(401,'unavailable'),(404,'unavailable')])
def test_health_loading_and_failure_do_not_generate_or_fallback(status,state):
    async def run():
        calls=[]
        def respond(req):calls.append(req.url.path);return httpx.Response(status)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            assert (await LlamaCppAdapter(Settings(),http).check(CHOICE)).state==state
        assert calls==['/health']
    asyncio.run(run())


@pytest.mark.parametrize('body',[{}, {'data':{}},{'data':[{'id':''}]},{'data':[{'id':'a','architecture':[]}]}])
def test_malformed_catalogue_is_rejected_without_raw_body(body):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,json=body))) as http:
            with pytest.raises(ProviderError) as error:await LlamaCppAdapter(Settings(),http).discover_models(CHOICE)
            assert error.value.provider=='llama_cpp' and 'PRIVATE_BODY' not in str(error.value)
    asyncio.run(run())


def test_local_only_root_endpoint_policy():
    assert endpoint_for('llama_cpp','local')=='http://127.0.0.1:8080'
    from rpg_platform.library import LibraryError
    for mode,url in [('cloud',None),('local','http://localhost:8080/v1'),('local','https://example.com'),('local','http://user:key@localhost:8080')]:
        with pytest.raises(LibraryError):endpoint_for('llama_cpp',mode,url)


def test_cloud_sample_still_requires_acknowledgement_before_credential_lookup(ctx,monkeypatch):
    c=connection(ctx,'openai','cloud')
    def forbidden(*args):raise AssertionError('Credentials must not be inspected before acknowledgement.')
    monkeypatch.setattr(ctx[1].state.models.credentials,'status',forbidden)
    result=ctx[0].post(f"/api/model-connections/{c['id']}/test-reply",json={'expected_version':1,'model':'fixture-cloud'})
    assert result.status_code==422


def test_api_selection_npc_execution_and_frozen_provenance(ctx):
    app=ctx[1];c=connection(ctx,'llama_cpp');assert c['endpoint']==CHOICE.endpoint and not c['credential']['required']
    selection(ctx,'/api/model-selections/application',c['id'],'gundren');sent=[]
    def respond(req):
        sent.append(req)
        if req.url.path=='/health':return httpx.Response(200,json={'status':'ok'})
        if req.url.path=='/v1/models':return httpx.Response(200,json=MODELS)
        assert req.url.path=='/v1/chat/completions';return httpx.Response(200,text=STREAM)
    async def install():
        http=httpx.AsyncClient(transport=httpx.MockTransport(respond));engine=LanguageModelRouter(app.state.settings,http,models=app.state.models)
        app.state.coordinator.language=engine;app.state.model_catalogue=CatalogueCache(app.state.models,engine);return http
    http=ctx[0].portal.call(install)
    try:
        catalogue=checked(ctx[0].get(f"/api/model-connections/{c['id']}/catalogue"));assert catalogue['state']=='ready' and catalogue['models'][0]['id']=='gundren'
        assert all(r.method=='GET' for r in sent)
        # A local sample requires no cloud billing acknowledgement.
        sample=checked(ctx[0].post(f"/api/model-connections/{c['id']}/test-reply",json={'expected_version':1,'model':'gundren'}));assert sample['state']=='ready' and sample['result']['provider']=='llama_cpp'
        wrong=checked(ctx[0].post(f"/api/model-connections/{c['id']}/check",json={'expected_version':1,'model':'missing'}));assert wrong['state']=='unavailable'
        active=activate(ctx);turn=submit(ctx,active);drain(ctx)
        details=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"))
        assert details[0]['selection']['provider']=='llama_cpp' and details[0]['result']['provider']=='llama_cpp' and details[0]['state']=='completed'
        assert all(r.url.port==8080 for r in sent)
    finally:ctx[0].portal.call(http.aclose)
