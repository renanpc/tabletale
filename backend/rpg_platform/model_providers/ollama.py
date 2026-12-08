"""Native local Ollama: metadata-only discovery and validated text generation."""
import asyncio
from dataclasses import replace
import json
import re
from time import perf_counter
import httpx
from ..domain import EngineStatus
from ..library import LibraryError
from .contracts import ModelCapabilities,ModelCatalogue,ModelCompleted,ModelInfo,ModelUsage,NativeTimings,ProviderError,TextDelta
from .ndjson import ndjson_objects
from .settings import endpoint_for


def canonical(name):return name if ':' in name.rsplit('/',1)[-1] else name+':latest'

def count(value):return value if type(value) is int and value>=0 else None

def seconds(value):return value/1_000_000_000 if count(value) is not None and value<86_400_000_000_000 else None

def cloud(value,name=''):
    return bool(value.get('remote_host') or value.get('remote_model') or re.search(r'(:cloud$|-cloud(?:$|[-:]))',name,re.I))


class OllamaLocalAdapter:
    modes=('local',)
    generation_timeout=240

    def __init__(self,settings,client):self.settings,self.client=settings,client;self.details={}

    def local(self,selection):
        try:endpoint_for('ollama','local',selection.endpoint)
        except LibraryError:raise ProviderError('unsupported_mode','This adapter supports Ollama local only. Ollama cloud generation is a later milestone.',provider='ollama') from None

    async def metadata(self,selection,path,body=None):
        self.local(selection)
        try:
            response=await self.client.request('POST' if body is not None else 'GET',selection.endpoint+path,json=body,timeout=httpx.Timeout(self.settings.probe_timeout,connect=min(5,self.settings.probe_timeout)),follow_redirects=False)
            if response.status_code==404:raise ProviderError('model_unavailable','Ollama model or metadata endpoint was not found. Check installed models and the local Ollama version.',provider='ollama',status=404)
            if response.status_code!=200:raise ProviderError('http_error',f'Ollama metadata returned {response.status_code}. Check the local server and retry.',provider='ollama',status=response.status_code)
            data=response.json()
            if not isinstance(data,dict) or data.get('error'):raise ValueError('metadata')
            return data
        except httpx.TimeoutException as exc:raise ProviderError('timeout','Ollama metadata timed out. Check the local server.',provider='ollama') from exc
        except httpx.RequestError as exc:raise ProviderError('unavailable','Ollama is offline. Start its local server; no model was loaded or downloaded.',provider='ollama') from exc
        except (ValueError,TypeError) as exc:raise ProviderError('invalid_response','Ollama returned invalid model metadata.',provider='ollama') from exc

    async def tags(self,selection):
        data=await self.metadata(selection,'/api/tags');rows=data.get('models')
        if not isinstance(rows,list) or len(rows)>256:raise ProviderError('invalid_response','Ollama returned an invalid or oversized installed-model list.',provider='ollama')
        result={}
        for row in rows:
            if not isinstance(row,dict):raise ProviderError('invalid_response','Ollama returned invalid model entries.',provider='ollama')
            name=row.get('name') or row.get('model')
            if not isinstance(name,str) or not name.strip() or len(name)>200:raise ProviderError('invalid_response','Ollama returned an invalid model name.',provider='ollama')
            result[canonical(name)]=row|{'name':name}
        return result

    async def loaded(self,selection):
        try:
            rows=(await self.metadata(selection,'/api/ps')).get('models')
            if not isinstance(rows,list):return None
            names=[r.get('name') or r.get('model') for r in rows if isinstance(r,dict)]
            return {canonical(n) for n in names if isinstance(n,str)}
        except ProviderError:return None # Installed-but-not-loaded is still usable.

    async def inspect(self,selection,row,loaded=None):
        name=row['name'];state=None if loaded is None else canonical(name) in loaded
        self.details.pop((selection.endpoint,canonical(name)),None)
        def held(provenance,detail):return ModelInfo(name,state,provenance,False,detail=detail),None
        if cloud(row,name):return held('cloud','Cloud-routed model: choose a downloaded local model or a cloud connection in a later milestone.')
        details=row.get('details') or {};digest=row.get('digest')
        if not isinstance(details,dict) or details.get('format') not in {'gguf','safetensors'} or not isinstance(digest,str) or not re.fullmatch('[a-fA-F0-9]{64}',digest) or not count(row.get('size')):
            return held('unknown','Local weights could not be established from the installed-model metadata. Update Ollama or choose a verified local model.')
        data=await self.metadata(selection,'/api/show',{'model':name})
        if cloud(data,name):return held('cloud','This model is an alias for a remote model. It cannot run through a local-only connection.')
        manifests=data.get('manifests') or []
        if not isinstance(manifests,list):return held('unknown','Unsupported manifest metadata. Local execution could not be established.')
        if isinstance(manifests,list) and any(isinstance(m,dict) and cloud(m) for m in manifests):return held('cloud','Remote model metadata was reported. Choose a local model.')
        info=data.get('model_info');caps=data.get('capabilities')
        if not isinstance(info,dict) or not info or not isinstance(caps,list) or not all(isinstance(c,str) and len(c)<=64 for c in caps):return held('unknown','Model capabilities or local architecture metadata are unavailable. Update Ollama before using this model.')
        limits=[v for k,v in info.items() if k.endswith('.context_length') and type(v) is int and v>0]
        serving=data.get('serving_context_length')
        if type(serving) is int and serving>0:limits.append(serving)
        context=min(limits) if limits else None
        if 'completion' not in caps:return ModelInfo(name,state,'local',False,tuple(caps),context,detail='This installed model does not support text completion.'),None
        if context is None:return ModelInfo(name,state,'local',False,tuple(caps),detail='The model context limit is unknown. Update Ollama or use a model that reports its context size.'),None
        think=None;descriptor=data.get('thinking')
        if descriptor is not None:
            values=descriptor.get('values') if isinstance(descriptor,dict) else None
            if not isinstance(values,list) or not values or not all(type(v) is bool or isinstance(v,str) and v for v in values):return held('local','Unsupported thinking-control metadata. Update Ollama before using this model.')
            if any(type(v) is bool and not v for v in values):think=False
            else:
                think=next((v for v in ('none','off','minimal','low','medium','high','max') if v in values),None)
                if think is None:
                    default=descriptor.get('default')
                    if isinstance(default,str) and default in values:think=default
                    else:return held('local','No suitable supported thinking control is known for this model.')
        elif 'thinking' in caps:think=False # Legacy Ollama boolean thinking API.
        model=ModelInfo(name,state,'local',True,tuple(caps),context,think,'Installed local model; loads on the first reply.' if not state else 'Local model is loaded.')
        policy=ModelCapabilities('ollama',name,'ollama_chat',temperature=True,thinking=think,context_tokens=min(context,32768),provenance='local')
        self.details[(selection.endpoint,canonical(name))]=policy
        if len(self.details)>256:self.details.pop(next(iter(self.details)))
        return model,policy

    def capabilities(self,selection):
        return self.details.get((selection.endpoint,canonical(selection.model)),ModelCapabilities('ollama',selection.model,'ollama_chat',text_generation=False))

    async def discover_models(self,selection):
        rows=await self.tags(selection);loaded=await self.loaded(selection);gate=asyncio.Semaphore(4)
        async def one(row):
            async with gate:
                try:return (await self.inspect(selection,row,loaded))[0]
                except ProviderError:return ModelInfo(row['name'],None,'unknown',False,detail='Model details could not be checked. Refresh discovery or check the local server.')
        try:
            async with asyncio.timeout(30):models=await asyncio.gather(*(one(row) for row in rows.values()))
        except TimeoutError as exc:raise ProviderError('timeout','Ollama model discovery took too long. Check the local server and refresh.',provider='ollama') from exc
        return ModelCatalogue('ollama',tuple(models))

    async def selected(self,selection):
        rows=await self.tags(selection);row=rows.get(canonical(selection.model))
        if row is None:raise ProviderError('model_unavailable','The selected model is not installed in Ollama. Choose an installed model; no download was started.',provider='ollama')
        model,policy=await self.inspect(selection,row)
        if not model.usable:raise ProviderError('cloud_model' if model.provenance=='cloud' else 'unsupported_model',model.detail,provider='ollama')
        return row,model,policy

    async def check(self,selection):
        await self.selected(selection)
        return EngineStatus(name='language_model',state='ready',detail='Ollama local model is installed. It loads on the first reply; discovery does not warm it.')

    def payload(self,request,selection,policy):
        # A conservative byte bound avoids silently dropping mandatory NPC
        # instructions/current contributions. Model/server limits and a 32K
        # memory ceiling constrain the explicitly requested context window.
        required=len((request.system+request.user_text).encode('utf-8'))+request.max_output_tokens+512
        limit=policy.context_tokens or 0
        if required>limit:raise ProviderError('context_limit','The conservative NPC context estimate exceeds this local model window (capped at 32K). Shorten the profile/references or use a shorter conversation.',provider='ollama')
        context=min(limit,max(8192,((required+1023)//1024)*1024))
        options={'temperature':request.temperature,'num_predict':request.max_output_tokens,'num_ctx':context}
        result={'model':selection.model,'messages':[{'role':'system','content':request.system},{'role':'user','content':request.user_text}],'stream':True,'options':options}
        if policy.thinking is not None:result['think']=policy.thinking
        return result

    async def stream(self,request,selection):
        started=perf_counter();first=None;terminal=None;visible=''
        try:
            async with asyncio.timeout(self.generation_timeout):
                row,model,policy=await self.selected(selection) # Fresh provenance; never trust a stale catalogue.
                async with self.client.stream('POST',selection.endpoint+'/api/chat',json=self.payload(request,selection,policy),timeout=httpx.Timeout(120,connect=5),follow_redirects=False) as response:
                    if response.status_code!=200:raise ProviderError('model_unavailable' if response.status_code==404 else 'http_error',f'Ollama returned {response.status_code}. Check the installed model and local server.',provider='ollama',status=response.status_code)
                    async for item in ndjson_objects(response):
                        if terminal is not None:raise ValueError('data after completion')
                        if not isinstance(item,dict):raise ValueError('record')
                        if item.get('error'):raise ProviderError('generation_failed','Ollama generation failed. Check the local model/server and explicitly retry.',provider='ollama')
                        if cloud(item):raise ProviderError('cloud_model','Ollama reported a remote response. Output was rejected; check local-only server configuration.',provider='ollama')
                        resolved=item.get('model',model.id)
                        if not isinstance(resolved,str) or canonical(resolved) not in {canonical(selection.model),canonical(model.id)}:raise ProviderError('model_mismatch','Ollama responded with a different model. Output was rejected.',provider='ollama')
                        if type(item.get('done')) is not bool:raise ValueError('done marker')
                        message=item.get('message') or {}
                        if not isinstance(message,dict) or message.get('role','assistant')!='assistant':raise ValueError('message')
                        if message.get('tool_calls') or message.get('images') or message.get('refusal'):raise ProviderError('unsupported_output','Ollama returned non-dialogue output. Only NPC spoken text is accepted.',provider='ollama')
                        text=message.get('content','')
                        if not isinstance(text,str):raise ValueError('content')
                        if text:
                            visible+=text
                            if len(visible)>12000:raise ProviderError('output_limit','Model reply exceeded the conversation limit.',provider='ollama')
                            if re.search(r'<\s*/?\s*(think|analysis|reasoning)\b',visible,re.I):raise ProviderError('unsupported_output','Ollama mixed reasoning markup into spoken text. Output was rejected; choose a model with separated text output.',provider='ollama')
                            if first is None:first=perf_counter()-started
                            yield TextDelta(text)
                        if item['done']:
                            if item.get('done_reason')!='stop':raise ProviderError('incomplete','Ollama ended the reply early. No incomplete speech was synthesized; retry with shorter input.',provider='ollama')
                            usage=ModelUsage(count(item.get('prompt_eval_count')),count(item.get('eval_count')),count(item.get('prompt_eval_cached_count')))
                            timings=NativeTimings(*(seconds(item.get(k)) for k in ('total_duration','load_duration','prompt_eval_duration','eval_duration')))
                            terminal=ModelCompleted('ollama',resolved,'stop',usage,response.headers.get('x-request-id'),first,perf_counter()-started,timings,row['digest'],'local')
        except (httpx.TimeoutException,TimeoutError) as exc:raise ProviderError('timeout','Ollama generation timed out. Check the local model/server and explicitly retry.',provider='ollama') from exc
        except httpx.RequestError as exc:raise ProviderError('unavailable','The Ollama connection failed. Check the local server and explicitly retry.',provider='ollama') from exc
        except (ValueError,TypeError,KeyError,AttributeError,UnicodeError) as exc:raise ProviderError('invalid_response','Ollama returned an invalid or oversized response stream. Incomplete text was not sent to speech.',provider='ollama') from exc
        if terminal is None:raise ProviderError('incomplete','Ollama closed without a terminal reply. Incomplete text was not sent to speech.',provider='ollama')
        yield replace(terminal,total_seconds=perf_counter()-started)
