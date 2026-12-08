"""Existing LM Studio behavior behind a native text provider contract."""
from dataclasses import replace
import json
from time import perf_counter
import httpx
from ..engines import LMStudioProbe
from .contracts import ModelCapabilities,ModelCatalogue,ModelCompleted,ModelInfo,ModelUsage,ProviderError,TextDelta
from .sse import sse_data


class LMStudioAdapter:
    provider="lm_studio"
    label="LM Studio"
    def __init__(self,settings,client):self.settings,self.client=settings,client

    def capabilities(self,selection):
        # Preserve the tested local compatibility policy. These options never
        # enter the shared NPC request or another provider's payload.
        return ModelCapabilities(self.provider,selection.model,'chat_completions',temperature=True,system_directive='\n/no_think',enable_thinking=False,reasoning_effort='none')

    async def check(self,selection):
        configured=replace(self.settings,lm_studio_url=selection.endpoint,lm_studio_model=selection.model)
        return await LMStudioProbe(configured,self.client).check()

    async def discover_models(self,selection):
        try:
            response=await self.client.get(selection.endpoint+'/api/v1/models');response.raise_for_status()
            models=response.json()['models']
            if not isinstance(models,list):raise ValueError('catalogue')
            found={}
            for model in models:
                if model.get('type')!='llm':continue
                for instance in model.get('loaded_instances',[]):
                    key=instance['id']
                    if not isinstance(key,str) or not key:raise ValueError('model ID')
                    found[key]=ModelInfo(key,True)
                key=model.get('key') or model.get('id')
                if isinstance(key,str) and key:found.setdefault(key,ModelInfo(key,False))
            return ModelCatalogue(self.provider,tuple(found.values()))
        except httpx.TimeoutException as exc:raise ProviderError('timeout',f'{self.label} discovery timed out.',provider=self.provider) from exc
        except httpx.RequestError as exc:raise ProviderError('unavailable',f'{self.label} is offline. Start its local server.',provider=self.provider) from exc
        except (ValueError,TypeError,KeyError,AttributeError,httpx.HTTPStatusError) as exc:raise ProviderError('invalid_response',f'{self.label} model discovery failed. Check its local API and retry.',provider=self.provider) from exc

    def payload(self,request,selection):
        policy=self.capabilities(selection)
        system=request.instructions[0]+policy.system_directive+request.instructions[1]
        result={'model':selection.model,'messages':[{'role':'system','content':system},{'role':'user','content':request.user_text}],
                'stream':True,'max_tokens':request.max_output_tokens}
        if policy.temperature:result['temperature']=request.temperature
        if policy.enable_thinking is not None:result['chat_template_kwargs']={'enable_thinking':policy.enable_thinking}
        if policy.reasoning_effort is not None:result['reasoning_effort']=policy.reasoning_effort
        return result

    async def stream(self,request,selection):
        started=perf_counter();first=None;finished=False;usage=None;resolved=selection.model;request_id=None
        try:
            async with self.client.stream('POST',selection.endpoint+'/v1/chat/completions',json=self.payload(request,selection),timeout=httpx.Timeout(120,connect=5)) as response:
                if response.status_code>=400:raise ProviderError('http_error',f'{self.label} returned {response.status_code}. Check that the selected model is loaded and the local server is running.',provider=self.provider,status=response.status_code)
                request_id=response.headers.get('x-request-id')
                async for data in sse_data(response):
                    if data=='[DONE]':break
                    try:
                        item=json.loads(data)
                        if not isinstance(item,dict):raise ValueError('frame')
                        if item.get('error'):raise ProviderError('generation_failed',f'{self.label} generation failed. Check the local model and retry the turn.',provider=self.provider)
                        if isinstance(item.get('model'),str):resolved=item['model']
                        if isinstance(item.get('usage'),dict):usage=read_usage(item['usage'])
                        choices=item.get('choices',[])
                        if not isinstance(choices,list) or len(choices)>1:raise ValueError('choices')
                        for choice in choices:
                            delta=choice.get('delta') or {}
                            if not isinstance(delta,dict):raise ValueError('delta')
                            if delta.get('tool_calls') or delta.get('function_call') or delta.get('refusal'):raise ProviderError('unsupported_output',f'{self.label} returned a tool call or refusal instead of NPC dialogue.',provider=self.provider)
                            reason=choice.get('finish_reason')
                            if reason and reason!='stop':raise ProviderError('incomplete',f'{self.label} ended the reply early. Retry with a shorter request.',provider=self.provider)
                            value=delta.get('content')
                            if value is not None and not isinstance(value,str):raise ValueError('content')
                            if finished and (value or reason):raise ValueError('data after stop')
                            if value:
                                if first is None:first=perf_counter()-started
                                yield TextDelta(value)
                            if reason:finished=True
                    except (ValueError,TypeError,KeyError,AttributeError) as exc:raise ProviderError('invalid_response',f'{self.label} returned an invalid response stream. Retry the turn.',provider=self.provider) from exc
        except httpx.TimeoutException as exc:raise ProviderError('timeout',f'{self.label} generation timed out. Retry the turn.',provider=self.provider) from exc
        except httpx.RequestError as exc:raise ProviderError('unavailable',f'The {self.label} connection failed. Check the local server and retry.',provider=self.provider) from exc
        if not finished:raise ProviderError('incomplete',f'{self.label} returned an incomplete stream. Retry the turn; incomplete text was not sent to speech.',provider=self.provider)
        yield ModelCompleted(self.provider,resolved,'stop',usage,request_id,first,perf_counter()-started)


def read_usage(value):
    def count(source,key):
        number=source.get(key) if isinstance(source,dict) else None
        return number if type(number) is int and number>=0 else None
    return ModelUsage(count(value,'prompt_tokens'),count(value,'completion_tokens'),count(value.get('prompt_tokens_details'),'cached_tokens'),count(value.get('completion_tokens_details'),'reasoning_tokens'))
