"""Neutral integration probe on an owned, temporary, cloud-disabled Ollama server.

Uses installed weights only. Never changes the app default or its conversations.
"""
import asyncio,json,os,shutil,socket,subprocess
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4
import httpx
from rpg_platform.config import Settings
from rpg_platform.model_providers.contracts import ModelCompleted,ProviderError
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.streams import completed_text

async def run(root):
    report={'passed':False,'scope':'Owned private local-only Ollama server; pre-existing weights and neutral pt-BR text. No app conversation/default changed.','cloud_disabled':True,'download_calls':0}
    executable=shutil.which('ollama');report['installed']=bool(executable)
    if not executable:report['detail']='Ollama executable not installed.';return report
    async with httpx.AsyncClient(trust_env=False,timeout=5) as app:
        state=await app.get('http://127.0.0.1:3002/api/coordinator/state',params={'client_id':str(uuid4())});state.raise_for_status();worker=state.json()['worker']
        if any(worker.get(k) for k in ('running_turn','queued','recording_running','recordings_queued')):report['detail']='Live app is busy; neutral probe skipped.';return report
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    endpoint=f'http://127.0.0.1:{port}';env=os.environ.copy();env.update(OLLAMA_HOST=f'127.0.0.1:{port}',OLLAMA_NO_CLOUD='1',OLLAMA_KEEP_ALIVE='0')
    log=root/'work/mp03-native-ollama-server.log';requests=[]
    async def local_only(request):
        assert request.url.host=='127.0.0.1' and request.url.port==port
        assert request.url.path in {'/api/version','/api/tags','/api/ps','/api/show','/api/chat'}
        requests.append(request.url.path)
    with log.open('wb') as output:
        process=subprocess.Popen([executable,'serve'],env=env,cwd=root,stdout=output,stderr=subprocess.STDOUT,creationflags=0x08000000 if os.name=='nt' else 0)
        try:
            async with httpx.AsyncClient(trust_env=False,timeout=5,event_hooks={'request':[local_only]}) as client:
                for _ in range(100):
                    if process.poll() is not None:raise RuntimeError('Owned Ollama server stopped during startup.')
                    try:
                        version=await client.get(endpoint+'/api/version');version.raise_for_status();report['version']=version.json().get('version');break
                    except httpx.HTTPError:await asyncio.sleep(.2)
                else:raise RuntimeError('Owned Ollama server did not start.')
                router=LanguageModelRouter(Settings(),client)
                config={'profile':'You are a fictional blacksmith. Speak naturally and ask one brief question about what the visitor needs.','model':'catalogue','model_selection':{'provider':'ollama','mode':'local','endpoint':endpoint,'model':'catalogue','options':{}},'preferences':{'language':'pt-BR','temperature':.65,'max_words':40,'max_sentences':2}}
                catalogue=await router.discover_models(config);report['models']=[asdict(m) for m in catalogue.models]
                available={m.id:m for m in catalogue.models if m.usable and m.provenance=='local'}
                chosen=next((m for m in ('qwen2.5-coder:1.5b','qwen3.5:9b') if m in available),None)
                if chosen is None:report['detail']='No preferred pre-installed local probe model is usable; no download attempted.';return report
                config['model']=chosen;config['model_selection']['model']=chosen
                await router.check(config);events=[]
                async def record():
                    async for event in router.stream_events(config,[],'Bom dia, pode me ajudar?'):events.append(event);yield event
                answer=''.join([s async for s in completed_text(record())]);done=events[-1];assert isinstance(done,ModelCompleted)
                report.update(passed=True,selected_model=chosen,answer=answer,completion=asdict(done),loopback_only_requests=True,request_count=len(requests))
        except (ProviderError,httpx.HTTPError,RuntimeError) as exc:report.update(detail=str(exc),status='unavailable')
        finally:
            if process.poll() is None:
                if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
                else:process.terminate()
                process.wait(timeout=15)
            report['owned_server_stopped']=True
    return report

if __name__=='__main__':
    root=Path(__file__).resolve().parents[1];result=asyncio.run(run(root));(root/'work/mp03-native-ollama-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print('NATIVE_OLLAMA_PROBE', 'PASSED' if result['passed'] else 'UNAVAILABLE', '; owned server stopped; no app dialogue/default changed.')
