import asyncio,copy,json
from dataclasses import replace
from pathlib import Path
import httpx
import pytest
from rpg_platform.config import Settings
from rpg_platform.model_providers.contracts import ModelCompleted,ModelSelection,TextDelta,ProviderError
from rpg_platform.model_providers.ollama import OllamaLocalAdapter
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.streams import closing_stream
from rpg_platform.model_providers.readiness import SelectedModelProbe,CatalogueCache
from rpg_platform.portability import Portability,digest
from test_model_settings import configured,connection,selection
from test_conversations import ctx,activate,assign_voice,submit,drain,uid
from test_table import checked

CONFIG={'profile':'Gundren needs trustworthy escorts for cargo. Keep the mine secret.','model':'npc:latest','preferences':{'language':'pt-BR','temperature':.65,'max_words':55,'max_sentences':3},'model_selection':{'provider':'ollama','mode':'local','endpoint':'http://127.0.0.1:11434','model':'npc:latest','options':{}}}
TAG={'name':'npc:latest','model':'npc:latest','size':1024,'digest':'a'*64,'details':{'format':'gguf','family':'qwen2'}}
SHOW={'capabilities':['completion','thinking'],'model_info':{'general.architecture':'qwen2','qwen2.context_length':32768},'thinking':{'values':[True,False],'default':True}}
SELECT=ModelSelection('ollama','npc:latest','http://127.0.0.1:11434')

def line(text='',done=False,**extra):return json.dumps({'model':'npc:latest','message':{'role':'assistant','content':text},'done':done,**extra},ensure_ascii=False)+'\n'

class Fragmented(httpx.AsyncByteStream):
    def __init__(self,body):self.body=body.encode('utf-8');self.closed=False
    async def __aiter__(self):
        for i in range(0,len(self.body),3):yield self.body[i:i+3]
    async def aclose(self):self.closed=True

class Server:
    def __init__(self,body=None):
        self.tags=[copy.deepcopy(TAG)];self.show=copy.deepcopy(SHOW);self.requests=[];self.ps=200;self.body=body or line('São dez ')+line('moedas. Aceita?',True,done_reason='stop',prompt_eval_count=20,prompt_eval_cached_count=8,eval_count=6,total_duration=3_000_000_000,load_duration=1_000_000_000,prompt_eval_duration=500_000_000,eval_duration=1_500_000_000);self.chat_status=200;self.stream=None
    def __call__(self,request):
        self.requests.append(request);assert request.url.host=='127.0.0.1' and request.url.port==11434
        assert 'authorization' not in request.headers
        if request.url.path=='/api/tags':return httpx.Response(200,json={'models':self.tags})
        if request.url.path=='/api/ps':return httpx.Response(self.ps,json={'models':[TAG]})
        if request.url.path=='/api/show':assert list(json.loads(request.content))==['model'];return httpx.Response(200,json=self.show)
        assert request.url.path=='/api/chat';self.stream=self.stream or Fragmented(self.body);return httpx.Response(self.chat_status,stream=self.stream)
    def chats(self):return [json.loads(r.content) for r in self.requests if r.url.path=='/api/chat']

async def collect(iterator):return [v async for v in iterator]


def test_native_fragmented_portuguese_payload_and_normalized_metrics():
    async def run():
        server=Server()
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            router=LanguageModelRouter(Settings(),client);events=await collect(router.stream_events(CONFIG,[],'Quanto você paga?'))
        assert ''.join(e.text for e in events if isinstance(e,TextDelta))=='São dez moedas. Aceita?'
        done=events[-1];assert isinstance(done,ModelCompleted) and done.native_timings.load_seconds==1 and done.native_timings.eval_seconds==1.5
        assert done.usage.input_tokens==20 and done.usage.cached_input_tokens==8 and done.usage.output_tokens==6 and done.model_digest=='a'*64 and done.provenance=='local'
        p=server.chats()[0];assert p['think'] is False and p['options']['num_predict']==512 and 8192<=p['options']['num_ctx']<=32768
        assert p['messages'][1]['content']=='Quanto você paga?' and 'Brazilian Portuguese' in p['messages'][0]['content']
        assert '/no_think' not in str(p) and 'chat_template_kwargs' not in p and 'reasoning_effort' not in p and 'keep_alive' not in p
        assert server.stream.closed
    asyncio.run(run())


def test_discovery_marks_cloud_aliases_unknown_and_non_text_without_warming_models():
    async def run():
        server=Server();server.tags.extend([{**TAG,'name':'alias:latest'},{'name':'remote:cloud','remote_host':'https://ollama.com'}, {'name':'unknown:latest'}]);server.ps=404
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            original=server.__call__
            def response(request):
                if request.url.path=='/api/show' and json.loads(request.content)['model']=='alias:latest':server.requests.append(request);return httpx.Response(200,json={**SHOW,'remote_host':'https://ollama.com','remote_model':'remote-model'})
                return original(request)
            client._transport=httpx.MockTransport(response)
            adapter=OllamaLocalAdapter(Settings(),client);catalogue=await adapter.discover_models(SELECT)
        entries={m.id:m for m in catalogue.models};assert entries['npc:latest'].usable and entries['npc:latest'].loaded is None
        assert entries['remote:cloud'].provenance==entries['alias:latest'].provenance=='cloud' and not entries['alias:latest'].usable
        assert entries['unknown:latest'].provenance=='unknown' and not entries['unknown:latest'].usable
        assert all(r.url.path in {'/api/tags','/api/ps','/api/show'} for r in server.requests)
    asyncio.run(run())


@pytest.mark.parametrize('kind',['cloud_tag','cloud_alias','unknown','embedding','no_context','bad_thinking'])
def test_unsupported_local_models_are_rejected_before_receiving_npc_context(kind):
    async def run():
        server=Server()
        if kind=='cloud_tag':server.tags[0]['remote_host']='https://ollama.com'
        if kind=='cloud_alias':server.show['remote_model']='other'
        if kind=='unknown':server.tags[0]['details']={}
        if kind=='embedding':server.show['capabilities']=['embedding']
        if kind=='no_context':server.show['model_info']={'general.architecture':'qwen2'}
        if kind=='bad_thinking':server.show['thinking']={'values':[1,2],'default':1}
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(ProviderError):await collect(LanguageModelRouter(Settings(),client).stream(CONFIG,[],'PRIVATE_DIRECTED_INPUT'))
        assert not server.chats() and all(b'PRIVATE_DIRECTED_INPUT' not in r.content for r in server.requests)
    asyncio.run(run())


@pytest.mark.parametrize('thinking,caps,expected',[(None,['completion'],None),(None,['completion','thinking'],False),({'values':['high','medium','low'],'default':'medium'},['completion','thinking'],'low'),({'values':[True,False],'default':True},['completion','thinking'],False)])
def test_only_supported_thinking_controls_are_sent(thinking,caps,expected):
    async def run():
        server=Server();server.show['capabilities']=caps;server.show.pop('thinking')
        if thinking is not None:server.show['thinking']=thinking
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:await collect(LanguageModelRouter(Settings(),client).stream(CONFIG,[],'Question?'))
        p=server.chats()[0]
        if expected is None:assert 'think' not in p
        else:assert p['think']==expected
    asyncio.run(run())


@pytest.mark.parametrize('body,code',[(line('Complete?'),'incomplete'),(line('Truncated',True,done_reason='length'),'incomplete'),(line('.',True,done_reason='stop'),'incomplete'),(line('Unfinished',True,done_reason='stop'),'incomplete'),(line('Ready?',True,done_reason='load'),'incomplete'),('not json\n','invalid_response'),('{"done":"true"}\n','invalid_response'),(line('Ready?',True,done_reason='stop')+line('Late?'),'invalid_response'),('{"error":"PRIVATE_PROVIDER_ERROR"}\n','generation_failed'),(line('Remote?',True,done_reason='stop',remote_host='https://ollama.com'),'cloud_model'),(line('Wrong?',True,done_reason='stop').replace('npc:latest','different:latest'),'model_mismatch'),(json.dumps({'model':'npc:latest','message':{'tool_calls':[{'function':{'name':'x'}}]},'done':True,'done_reason':'stop'})+'\n','unsupported_output'),(line('<th')+line('ink>secret</think> Aye?',True,done_reason='stop'),'unsupported_output')])
def test_invalid_streams_cannot_complete_or_leak_provider_errors(body,code):
    async def run():
        server=Server(body)
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),client).stream(CONFIG,[],'Question?'))
        assert caught.value.code==code and 'PRIVATE_PROVIDER_ERROR' not in str(caught.value)
        assert server.stream.closed
    asyncio.run(run())


def test_thinking_field_is_never_dialogue_and_cloud_mode_never_uses_local_adapter():
    async def run():
        server=Server(json.dumps({'model':'npc:latest','message':{'thinking':'PRIVATE_THINKING'},'done':False})+'\n'+line('Tudo bem?',True,done_reason='stop'))
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            adapter=OllamaLocalAdapter(Settings(),client)
            with pytest.raises(ProviderError,match='local only'):await adapter.check(replace(SELECT,endpoint='https://ollama.com'))
            assert not server.requests
            result=''.join(await collect(LanguageModelRouter(Settings(),client).stream(CONFIG,[],'Question?')));assert result=='Tudo bem?'
    asyncio.run(run())


def test_readiness_does_not_load_and_generation_rechecks_changed_provenance():
    async def run():
        server=Server()
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            router=LanguageModelRouter(Settings(),client);await router.check(CONFIG);assert not server.chats()
            server.show['remote_host']='https://ollama.com'
            with pytest.raises(ProviderError,match='remote model'):await collect(router.stream(CONFIG,[],'Question?'))
        assert not server.chats()
    asyncio.run(run())


def test_context_overflow_fails_before_generation_instead_of_truncating_the_npc_profile():
    async def run():
        server=Server();config=copy.deepcopy(CONFIG);config['profile']='Critical profile. '*3000
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            with pytest.raises(ProviderError) as caught:await collect(LanguageModelRouter(Settings(),client).stream(config,[],'Question?'))
        assert caught.value.code=='context_limit' and not server.chats()
    asyncio.run(run())


@pytest.mark.parametrize('cancel',[False,True,'timeout'])
def test_stream_closes_on_early_exit_cancellation_and_idle_timeout(cancel):
    async def run():
        entered=asyncio.Event();closed=asyncio.Event();hold=asyncio.Event()
        class Gate(httpx.AsyncByteStream):
            async def __aiter__(self):yield line('Partial?').encode();entered.set();await hold.wait()
            async def aclose(self):closed.set()
        server=Server();server.stream=Gate()
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            router=LanguageModelRouter(Settings(),client)
            if cancel=='timeout':
                router.adapters['ollama'].generation_timeout=.02
                with pytest.raises(ProviderError) as caught:await collect(router.stream(CONFIG,[],'Question?'))
                assert caught.value.code=='timeout'
            elif cancel:
                task=asyncio.create_task(collect(router.stream(CONFIG,[],'Question?')));await entered.wait();task.cancel()
                with pytest.raises(asyncio.CancelledError):await task
            else:
                async with closing_stream(router.stream(CONFIG,[],'Question?')) as iterator:assert await anext(iterator)=='Partial?'
            assert closed.is_set()
    asyncio.run(run())


@pytest.mark.parametrize('valid',[False,True])
def test_typed_and_recorded_inputs_use_ollama_and_local_tts_with_durable_metrics(configured,valid):
    ctx,_=configured;app=ctx[1];assign_voice(ctx);c=connection(ctx,'ollama','local');selection(ctx,'/api/model-selections/application',c['id'],'npc:latest');server=Server(None if valid else line('Incomplete?'))
    async def install():
        http=httpx.AsyncClient(transport=httpx.MockTransport(server));engine=LanguageModelRouter(app.state.settings,http,models=app.state.models);app.state.coordinator.language=engine;app.state.readiness.probe=SelectedModelProbe(app.state.models,engine);app.state.model_catalogue=CatalogueCache(app.state.models,engine);return http
    http=ctx[0].portal.call(install)
    try:
        active=activate(ctx);turn=submit(ctx,active,'Quanto você paga?');drain(ctx);after=app.state.conversations.turn(turn['id'])
        if not valid:assert after['state']=='failed' and not ctx[6].calls;return
        assert after['state']=='completed' and after['assistant_text']=='São dez moedas. Aceita?' and ctx[6].calls
        recording=checked(ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid()},content=b'fixture recording'))
        async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
        ctx[0].portal.call(wait);recording=app.state.conversations.recording(recording['id'])
        checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{recording['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':recording['original_text']}));drain(ctx)
        evidence=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"))[0];assert evidence['result']['native_timings']['load_seconds']==1 and evidence['result']['model_digest']=='a'*64
        packages=Portability(app.state.library,app.state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id']);assert packages.apply_import(raw,digest(raw))['campaign_id']!=ctx[2][0]['campaign_id']
    finally:ctx[0].portal.call(http.aclose)


def test_shared_group_payload_keeps_all_questions_and_excludes_private_metadata():
    case=json.loads((Path(__file__).parent/'fixtures/lmstudio_pre_provider_payloads.json').read_text('utf-8'))[1];config=case['config']|{'model':'npc:latest','model_selection':CONFIG['model_selection']}
    async def run():
        server=Server()
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:await collect(LanguageModelRouter(Settings(),client).stream(config,case['history'],case['text']))
        payload=server.chats()[0];assert 'PRIVATE_' not in json.dumps(payload)
        contributions=json.loads(payload['messages'][1]['content'])['contributions'];assert [v['text'] for v in contributions]==['Quanto você paga?','Qual é o destino?']
    asyncio.run(run())
