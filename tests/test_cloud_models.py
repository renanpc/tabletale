"""Deterministic native-cloud protocol, security and coordinator regressions."""
import asyncio
import copy
from dataclasses import asdict,replace
import json
from pathlib import Path
from types import SimpleNamespace
import httpx
import pytest
from rpg_platform.config import Settings
from rpg_platform.library import LibraryError
from rpg_platform.model_providers.contracts import ModelCompleted,TextDelta,ProviderError
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.streams import closing_stream
from rpg_platform.model_providers.readiness import SelectedModelProbe,CatalogueCache
from test_model_settings import configured,connection,selection,pc
from test_conversations import ctx,activate,assign_voice,submit,drain,uid
from test_table import checked

PROVIDERS=['openai','anthropic','ollama']
HOSTS={'openai':'api.openai.com','anthropic':'api.anthropic.com','ollama':'ollama.com'}
MODELS={'openai':'gpt-4.1-mini','anthropic':'claude-sonnet-4-5','ollama':'npc-hosted'}
ANSWER='São dez moedas. Aceita?'
SECRET='SYNTHETIC_CLOUD_SECRET'


def config(provider):
    model=MODELS[provider]
    return {'profile':'Gundren needs trustworthy escorts for cargo. Keep the mine secret.','model':model,'preferences':{'language':'pt-BR','temperature':.65,'max_words':55,'max_sentences':3},
            'model_selection':{'provider':provider,'mode':'cloud','endpoint':'https://'+HOSTS[provider],'model':model,'options':{},'connection_id':'fixture-connection','connection_revision_id':'fixture-revision'}}


class Binding:
    def __init__(self):self.credentials=SimpleNamespace(get=lambda row:SECRET)
    def check_frozen(self,snapshot):
        assert snapshot['mode']=='cloud' and snapshot['endpoint']=='https://'+HOSTS[snapshot['provider']]
        return snapshot


def sse(item):return 'event: '+item.get('type','invalid')+'\r\ndata: '+json.dumps(item,ensure_ascii=False)+'\r\n\r\n'


def openai_events(text=ANSWER,status='completed'):
    final={'id':'resp_fixture','model':MODELS['openai'],'status':status,'usage':{'input_tokens':20,'output_tokens':7,'input_tokens_details':{'cached_tokens':3},'output_tokens_details':{'reasoning_tokens':2}},
           'output':[{'type':'message','role':'assistant','content':[{'type':'output_text','text':text}]}]}
    return [{'type':'response.created','response':{'id':'resp_fixture','model':MODELS['openai']}},
            {'type':'response.output_item.added','item':{'type':'reasoning','summary':[{'text':'PRIVATE_REASONING'}]}},
            {'type':'response.output_text.delta','output_index':0,'content_index':0,'delta':text},
            {'type':'response.'+status,'response':final}]


def anthropic_events(text=ANSWER,reason='end_turn'):
    return [{'type':'message_start','message':{'id':'msg_fixture','role':'assistant','model':MODELS['anthropic'],'content':[],'usage':{'input_tokens':20,'output_tokens':0,'cache_read_input_tokens':3,'cache_creation_input_tokens':4}}},
            {'type':'ping'}, {'type':'content_block_start','index':0,'content_block':{'type':'thinking','thinking':''}},
            {'type':'content_block_delta','index':0,'delta':{'type':'thinking_delta','thinking':'PRIVATE_REASONING'}},
            {'type':'content_block_stop','index':0},
            {'type':'content_block_start','index':1,'content_block':{'type':'text','text':''}},
            {'type':'content_block_delta','index':1,'delta':{'type':'text_delta','text':text}},
            {'type':'content_block_stop','index':1},
            {'type':'message_delta','delta':{'stop_reason':reason},'usage':{'output_tokens':7}},
            {'type':'message_stop'}]


def ollama_events(text=ANSWER,reason='stop'):
    return [{'model':MODELS['ollama'],'done':False,'message':{'role':'assistant','thinking':'PRIVATE_REASONING','content':text}},
            {'model':MODELS['ollama'],'done':True,'done_reason':reason,'message':{'role':'assistant','content':''},'prompt_eval_count':20,'eval_count':7,'prompt_eval_cached_count':3,'total_duration':500000000}]


FACTORIES={'openai':openai_events,'anthropic':anthropic_events,'ollama':ollama_events}
def encode(provider,events):return ''.join(json.dumps(e,ensure_ascii=False)+'\n' if provider=='ollama' else sse(e) for e in events)


class Fragmented(httpx.AsyncByteStream):
    def __init__(self,body):self.body=body.encode('utf-8');self.closed=False
    async def __aiter__(self):
        for i in range(0,len(self.body),3):yield self.body[i:i+3]
    async def aclose(self):self.closed=True


class Server:
    def __init__(self,provider,events=None):
        self.provider=provider;self.events=events if events is not None else FACTORIES[provider]();self.requests=[];self.stream=None;self.status=200;self.error=None;self.pages=None;self.key=SECRET
    def __call__(self,request):
        self.requests.append(request)
        assert request.url.host==HOSTS[self.provider] and request.url.scheme=='https'
        assert request.headers['authorization']=='Bearer '+self.key
        if self.provider=='anthropic':assert request.headers['anthropic-version']=='2026-10-21'
        assert SECRET not in str(request.url)
        if request.method=='GET':
            if self.pages is not None:return httpx.Response(200,json=self.pages.pop(0))
            if request.url.path.startswith('/v1/models/'):return httpx.Response(200,json={'id':MODELS[self.provider]})
            return httpx.Response(200,json={'models':[{'name':MODELS[self.provider],'capabilities':['completion','thinking']}]}
                                  if self.provider=='ollama' else {'data':[{'id':MODELS[self.provider]}],**({'has_more':False} if self.provider=='anthropic' else {})})
        assert request.url.path=={'openai':'/v1/responses','anthropic':'/v1/messages','ollama':'/api/chat'}[self.provider]
        self.stream=self.stream or Fragmented(encode(self.provider,self.events))
        if self.error is not None:return httpx.Response(self.status,json=self.error,headers={'retry-after':'17','x-request-id':'request_fixture'})
        return httpx.Response(self.status,stream=self.stream,headers={'x-request-id':'request_fixture'})
    def payloads(self):return [json.loads(r.content) for r in self.requests if r.method=='POST']


async def collect(iterator):return [v async for v in iterator]


@pytest.mark.parametrize('provider',PROVIDERS)
def test_native_fragmented_cloud_payloads_completion_usage_and_discovery(provider):
    async def run():
        server=Server(provider)
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            engine=LanguageModelRouter(Settings(),client,models=Binding());c=config(provider)
            found=await engine.discover_models(c);assert found.models[0].id==MODELS[provider] and found.models[0].provenance=='cloud'
            await engine.check(c);assert not server.payloads()
            events=await collect(engine.stream_events(c,[],'Quanto você paga?'))
        assert ''.join(e.text for e in events if isinstance(e,TextDelta))==ANSWER
        done=events[-1];assert isinstance(done,ModelCompleted) and done.usage.input_tokens==20 and done.usage.output_tokens==7 and done.usage.cached_input_tokens==3
        assert done.request_id=='request_fixture' and done.provenance=='cloud' and 0<=done.first_text_seconds<=done.total_seconds
        if provider=='anthropic':assert done.usage.cache_creation_input_tokens==4
        payload=server.payloads()[0];assert payload['model']==MODELS[provider] and payload['stream'] is True
        assert 'Brazilian Portuguese' in json.dumps(payload) and '/no_think' not in json.dumps(payload) and 'PRIVATE_REASONING' not in json.dumps(asdict(done))
        assert all(k not in payload for k in ['chat_template_kwargs','reasoning_effort','previous_response_id','tools','keep_alive'])
        if provider=='openai':assert payload['store'] is False and payload['temperature']==.65 and payload['max_output_tokens']==512
        elif provider=='anthropic':assert 'temperature' not in payload and payload['max_tokens']==512 and payload['messages'][0]['role']=='user'
        else:assert payload['options']=={'num_predict':512} and done.native_timings.total_seconds==.5
        assert server.stream.closed
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
def test_cloud_payload_canaries_keep_all_speakers_and_only_public_identity(provider):
    case=json.loads((Path(__file__).parent/'fixtures/lmstudio_pre_provider_payloads.json').read_text('utf-8'))[1]
    async def run():
        server=Server(provider);c=case['config']|{'model':MODELS[provider],'model_selection':config(provider)['model_selection']}
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:await collect(LanguageModelRouter(Settings(),client,models=Binding()).stream(c,case['history'],case['text']))
        payload=server.payloads()[0];assert 'PRIVATE_' not in json.dumps(payload) and SECRET not in json.dumps(payload)
        user=payload['input'][0]['content'] if provider=='openai' else payload['messages'][-1]['content']
        assert [x['text'] for x in json.loads(user)['contributions']]==['Quanto você paga?','Qual é o destino?']
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('kind',['missing_terminal','empty','punctuation','truncated','tool','malformed','after_terminal','reasoning_markup'])
def test_invalid_cloud_output_never_becomes_a_completed_reply(provider,kind):
    events=FACTORIES[provider]()
    if kind=='missing_terminal':events=events[:-1]
    if kind in {'empty','punctuation','reasoning_markup'}:events=FACTORIES[provider]({'empty':'','punctuation':'.','reasoning_markup':'<think>PRIVATE_REASONING</think>Finished?'}[kind])
    if kind=='truncated':events=openai_events(status='incomplete') if provider=='openai' else anthropic_events(reason='max_tokens') if provider=='anthropic' else ollama_events(reason='length')
    if kind=='tool':
        events.insert(1,{'type':'response.output_item.added','item':{'type':'function_call'}} if provider=='openai' else {'type':'content_block_start','index':3,'content_block':{'type':'tool_use'}} if provider=='anthropic' else {'model':MODELS[provider],'done':False,'message':{'tool_calls':[{'name':'bad'}]}})
    if kind=='malformed':events=[{'unexpected':'PRIVATE_PROVIDER_MESSAGE'}]
    if kind=='after_terminal':events+=FACTORIES[provider]()
    async def run():
        server=Server(provider,events)
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),client,models=Binding()).stream(config(provider),[],'Question?'))
        assert 'PRIVATE_' not in str(caught.value) and SECRET not in str(caught.value) and server.stream.closed
        assert len(server.payloads())==1
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('status,body,code',[(401,{},'authentication'),(403,{},'permission'),(404,{},'model_unavailable'),(429,{},'rate_limit'),(429,{'error':{'code':'insufficient_quota'}},'quota'),(400,{'error':{'code':'context_length_exceeded'}},'context_limit'),(400,{'error':{'details':{'error_code':'organization_on_hold'}}},'permission'),(422,{},'unsupported_parameters'),(529,{},'overloaded'),(302,{},'http_error')])
def test_http_errors_redacted_with_retry_after_no_redirect_or_automatic_retry(provider,status,body,code):
    async def run():
        server=Server(provider);server.status=status;server.error=body|{'message':'PRIVATE_PROVIDER_MESSAGE '+SECRET}
        async with httpx.AsyncClient(transport=httpx.MockTransport(server),follow_redirects=True) as client:
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),client,models=Binding()).stream(config(provider),[],'Question?'))
        error=caught.value;assert error.code==code and error.retry_after==17 and error.completion.request_id=='request_fixture'
        assert 'PRIVATE_' not in str(error) and SECRET not in str(error) and len(server.payloads())==1
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('action',['early_exit','cancel','idle_timeout','overall_timeout'])
def test_cloud_stream_closes_for_exit_cancel_and_deadlines(provider,action):
    async def run():
        entered=asyncio.Event();closed=asyncio.Event();hold=asyncio.Event()
        start=encode(provider,FACTORIES[provider]()[:-1])
        class Gate(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield start.encode();entered.set()
                if action=='overall_timeout':
                    while True:
                        await asyncio.sleep(.003)
                        yield b'\n' if provider=='ollama' else b': ping\n\n'
                await hold.wait()
            async def aclose(self):closed.set()
        server=Server(provider);server.stream=Gate()
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            engine=LanguageModelRouter(Settings(),client,models=Binding());adapter=engine.adapters[provider]
            if provider=='ollama':adapter=adapter.cloud
            if action.endswith('timeout'):
                if action=='idle_timeout':adapter.idle_timeout=.02
                else:adapter.generation_timeout=.02
                with pytest.raises(ProviderError) as caught:await collect(engine.stream(config(provider),[],'Question?'))
                assert caught.value.code=='timeout'
            elif action=='cancel':
                task=asyncio.create_task(collect(engine.stream(config(provider),[],'Question?')));await entered.wait();task.cancel()
                with pytest.raises(asyncio.CancelledError):await task
            else:
                async with closing_stream(engine.stream(config(provider),[],'Question?')) as iterator:assert await anext(iterator)==ANSWER
            assert closed.is_set() and len(server.payloads())==1
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
def test_cloud_context_budget_and_missing_binding_fail_without_network(provider):
    async def run():
        server=Server(provider)
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            c=config(provider);c['profile']='Mandatory rule. '*5000
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),client,models=Binding()).stream(c,[],'Question?'))
            assert caught.value.code=='context_limit'
            with pytest.raises(ProviderError):await collect(LanguageModelRouter(Settings(),client).stream(config(provider),[],'Question?'))
        assert not server.requests
    asyncio.run(run())


def test_anthropic_pagination_is_bounded_and_not_a_generation_check():
    async def run():
        server=Server('anthropic');server.pages=[{'data':[{'id':'claude-first'}],'has_more':True,'last_id':'claude-first'},{'data':[{'id':'claude-last','lifecycle':'retired'}],'has_more':False}]
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            engine=LanguageModelRouter(Settings(),client,models=Binding());found=await engine.discover_models(config('anthropic'))
            assert [x.id for x in found.models]==['claude-first','claude-last'] and not found.models[1].usable
            assert server.requests[1].url.params['after_id']=='claude-first'
            server.pages=[{'data':[],'has_more':True,'last_id':'repeat'}]*3
            with pytest.raises(ProviderError):await engine.discover_models(config('anthropic'))
        assert not server.payloads()
    asyncio.run(run())


def test_openai_unknown_families_omit_unverified_tuning_and_check_final_text():
    async def run():
        server=Server('openai');server.events[-1]['response']['output'][0]['content'][0]['text']='Different?'
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            engine=LanguageModelRouter(Settings(),client,models=Binding());c=config('openai');c['model']=c['model_selection']['model']='gpt-5.2'
            with pytest.raises(ProviderError):await collect(engine.stream(c,[],'Question?'))
        assert 'temperature' not in server.payloads()[0] and server.payloads()[0]['reasoning']=={'effort':'none'}
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('kind',['reflected_key','huge_line','invalid_utf8','broken_json','read_failure','status_error_in_stream'])
def test_untrusted_cloud_bodies_are_bounded_and_do_not_leak_secrets(provider,kind):
    async def run():
        server=Server(provider)
        if kind=='status_error_in_stream':
            server.events=[{'type':'error','error':{'type':'rate_limit_error','code':'rate_limit_exceeded','message':'PRIVATE_PROVIDER_ERROR'}}] if provider!='ollama' else [{'error':'PRIVATE_PROVIDER_ERROR'}]
        elif kind=='reflected_key':server.events=FACTORIES[provider](SECRET+'?')
        else:
            body=('data: '+('x'*1048577)+'\n\n' if provider!='ollama' else 'x'*1048577+'\n') if kind=='huge_line' else 'data: {broken}\n\n' if provider!='ollama' else '{broken}\n'
            class Broken(httpx.AsyncByteStream):
                def __init__(self):self.closed=False
                async def __aiter__(self):
                    if kind=='read_failure':raise httpx.ReadError('PRIVATE_TRANSPORT_ERROR '+SECRET)
                    yield b'\xff\n' if kind=='invalid_utf8' else body.encode()
                async def aclose(self):self.closed=True
            server.stream=Broken()
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),client,models=Binding()).stream(config(provider),[],'Question?'))
        error=caught.value;assert SECRET not in str(error)+json.dumps(asdict(error.completion)) and 'PRIVATE_' not in str(error)
        assert server.stream.closed and len(server.payloads())==1
        if kind=='status_error_in_stream' and provider!='ollama':assert error.code=='rate_limit'
    asyncio.run(run())


@pytest.mark.parametrize('provider',PROVIDERS)
def test_stream_header_and_metadata_deadlines_and_reflected_metadata_keys(provider):
    async def run():
        async def hold(request):await asyncio.Event().wait()
        async with httpx.AsyncClient(transport=httpx.MockTransport(hold)) as client:
            engine=LanguageModelRouter(Settings(),client,models=Binding());adapter=engine.adapters[provider]
            if provider=='ollama':adapter=adapter.cloud
            adapter.generation_timeout=.02;adapter.metadata_timeout=.02
            with pytest.raises(ProviderError) as caught:await collect(engine.stream(config(provider),[],'Question?'))
            assert caught.value.code=='timeout'
            with pytest.raises(ProviderError) as caught:await engine.discover_models(config(provider))
            assert caught.value.code=='timeout'
        server=Server(provider);server.pages=[{'models':[{'name':SECRET}]} if provider=='ollama' else {'data':[{'id':SECRET}],'has_more':False}]
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(ProviderError) as caught:await LanguageModelRouter(Settings(),client,models=Binding()).discover_models(config(provider))
            assert SECRET not in str(caught.value)
    asyncio.run(run())


def test_anthropic_uses_low_effort_only_when_model_metadata_explicitly_supports_it():
    async def run():
        server=Server('anthropic');server.pages=[{'id':MODELS['anthropic'],'capabilities':{'effort':{'low':{'supported':True}}}}]
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            engine=LanguageModelRouter(Settings(),client,models=Binding());await engine.check(config('anthropic'))
            events=await collect(engine.stream_events(config('anthropic'),[],'Question?'))
        assert server.payloads()[0]['output_config']=={'effort':'low'}
        assert ['reasoning_effort','low'] in [list(x) for x in events[-1].effective_options]
    asyncio.run(run())


@pytest.mark.parametrize('provider',['openai','anthropic'])
def test_exact_account_specific_model_readiness_does_not_depend_on_catalogue_membership(provider):
    async def run():
        server=Server(provider);c=config(provider);c['model']=c['model_selection']['model']='account-specific:my-model'
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:await LanguageModelRouter(Settings(),client,models=Binding()).check(c)
        assert len(server.requests)==1 and server.requests[0].method=='GET' and server.requests[0].url.path.endswith('/account-specific:my-model')
        assert not server.payloads()
    asyncio.run(run())


def install(ctx,server):
    async def setup():
        http=httpx.AsyncClient(transport=httpx.MockTransport(server));app=ctx[1]
        engine=LanguageModelRouter(app.state.settings,http,models=app.state.models);app.state.coordinator.language=engine
        app.state.readiness.probe=SelectedModelProbe(app.state.models,engine);app.state.model_catalogue=CatalogueCache(app.state.models,engine)
        return http
    return ctx[0].portal.call(setup)


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('valid',[True,False])
def test_cloud_conversation_uses_local_tts_and_records_success_or_failure_evidence(configured,provider,valid):
    ctx,_=configured;assign_voice(ctx);c=connection(ctx,provider,'cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':SECRET}))
    selection(ctx,'/api/model-selections/application',c['id'],MODELS[provider]);server=Server(provider)
    if not valid:server.events=openai_events(status='incomplete') if provider=='openai' else anthropic_events(reason='max_tokens') if provider=='anthropic' else ollama_events(reason='length')
    http=install(ctx,server)
    try:
        active=activate(ctx);assert active['state']=='ready';turn=submit(ctx,active,'Quanto você paga?');drain(ctx)
        after=ctx[1].state.conversations.turn(turn['id']);evidence=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"))[0]
        assert after['state']==('completed' if valid else 'failed') and bool(ctx[6].calls)==valid
        assert evidence['state']==('completed' if valid else 'failed') and evidence['result']['usage']['output_tokens']==7
        assert evidence['result']['provenance']=='cloud' and SECRET not in json.dumps(evidence)
        assert len(server.payloads())==1 and all(r.url.host==HOSTS[provider] for r in server.requests)
    finally:ctx[0].portal.call(http.aclose)


@pytest.mark.parametrize('provider',PROVIDERS)
def test_metadata_check_and_acknowledged_neutral_test_reply_are_separate_and_versioned(configured,provider):
    ctx,_=configured;c=connection(ctx,provider,'cloud');c=checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':SECRET}));server=Server(provider);http=install(ctx,server)
    path=f"/api/model-connections/{c['id']}"
    try:
        modes=checked(ctx[0].get('/api/model-connections'))['adapter_modes'];assert modes['openai']==modes['anthropic']==['cloud'] and modes['ollama']==['local','cloud']
        result=checked(ctx[0].post(path+'/check',json={'expected_version':c['version']}));assert result['state']=='ready' and result['generation_verified'] is False
        assert not server.payloads()
        for body in [{'expected_version':c['version'],'model':MODELS[provider]}, {'expected_version':c['version'],'allow_billable':True}]:assert ctx[0].post(path+'/test-reply',json=body).status_code==422
        assert not server.payloads()
        assert ctx[0].post(path+'/test-reply',json={'expected_version':1,'model':MODELS[provider],'allow_billable':True}).status_code==409
        result=checked(ctx[0].post(path+'/test-reply',json={'expected_version':c['version'],'model':MODELS[provider],'allow_billable':True}));assert result['state']=='ready' and result['text']==ANSWER
        payload=json.dumps(server.payloads()[0]);assert 'neutral connection test' in payload and 'Gundren' not in payload and SECRET not in json.dumps(result)
        with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM conversation_turns').fetchone()[0]==0
    finally:ctx[0].portal.call(http.aclose)


def test_real_credential_bindings_do_not_cross_provider_hosts(configured):
    ctx,_=configured;cases=[];servers={}
    for provider in PROVIDERS:
        key='SYNTHETIC_KEY_FOR_'+provider.upper();c=connection(ctx,provider,'cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':key}))
        chosen=selection(ctx,'/api/model-selections/application',c['id'],MODELS[provider]);cases.append(config(provider)|{'model_selection':chosen['effective']})
        server=Server(provider);server.key=key;servers[HOSTS[provider]]=server
    async def run():
        def respond(request):return servers[request.url.host](request)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            engine=LanguageModelRouter(ctx[1].state.settings,http,models=ctx[1].state.models)
            for case in cases:assert ''.join(await collect(engine.stream(case,[],'Question?')))==ANSWER
        assert all(len(s.payloads())==1 for s in servers.values())
    ctx[0].portal.call(run)


@pytest.mark.parametrize('provider',PROVIDERS)
def test_switching_npc_cancels_cloud_stream_and_suppresses_stale_speech(configured,provider):
    ctx,_=configured;assign_voice(ctx);c=connection(ctx,provider,'cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':SECRET}))
    selection(ctx,'/api/model-selections/application',c['id'],MODELS[provider]);server=Server(provider)
    entered=asyncio.Event();closed=asyncio.Event()
    class Gate(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield encode(provider,FACTORIES[provider]()[:-1]).encode();entered.set();await asyncio.Event().wait()
        async def aclose(self):closed.set()
    server.stream=Gate();http=install(ctx,server)
    try:
        active=activate(ctx);turn=submit(ctx,active,'Original player question.')
        async def wait_started():await asyncio.wait_for(entered.wait(),3)
        ctx[0].portal.call(wait_started);activate(ctx,1,active['client_id'],2);drain(ctx)
        assert closed.is_set() and not ctx[6].calls and ctx[1].state.conversations.turn(turn['id'])['user_text']=='Original player question.'
        evidence=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"))[0];assert evidence['state']=='cancelled' and evidence['result']['request_id']=='request_fixture'
    finally:ctx[0].portal.call(http.aclose)


@pytest.mark.parametrize('provider',PROVIDERS)
def test_explicit_ordinary_retry_preserves_original_cloud_choice_after_default_changes(configured,provider):
    ctx,_=configured;c=connection(ctx,provider,'cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':SECRET}))
    selection(ctx,'/api/model-selections/application',c['id'],MODELS[provider],max_output_tokens=256);server=Server(provider);server.status=429;server.error={};http=install(ctx,server)
    try:
        active=activate(ctx);turn=submit(ctx,active);drain(ctx);assert len(server.payloads())==1
        local=connection(ctx);selection(ctx,'/api/model-selections/application',local['id'],'another-current-model')
        server.status=200;server.error=None
        checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
        assert len(server.payloads())==2 and all(p['model']==MODELS[provider] for p in server.payloads())
        records=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"));assert [r['state'] for r in records]==['failed','completed']
        assert records[0]['result']['retry_after_seconds']==17 and all(r['selection']['provider']==provider for r in records)
    finally:ctx[0].portal.call(http.aclose)
