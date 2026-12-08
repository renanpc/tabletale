"""Shared cloud transport: fixed origins, no retries, safe failures and bounds."""
import asyncio
from dataclasses import replace
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
import json
import hashlib
import re
from time import perf_counter
import httpx
from ..domain import EngineStatus
from ..library import LibraryError
from .credentials import CredentialUnavailable
from .contracts import ModelCompleted,ModelUsage,ProviderError,TextDelta
from .settings import endpoint_for
from .sse import sse_events
from .ndjson import ndjson_objects

QUOTA_CODES={'insufficient_quota','billing_hard_limit_reached','credit_balance_too_low','billing_error','credit_balance_exhausted','organization_spend_limit_exceeded','project_spend_limit_exceeded','api_key_spend_limit_exceeded','organization_usage_limit_exceeded','usage_limit_exceeded'}


def count(value):return value if type(value) is int and value>=0 else None

def identifier(value):
    return value if isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,199}',value) else None

def retry_seconds(value):
    try:
        seconds=float(value) if re.fullmatch(r'\d+(?:\.\d+)?',value or '') else (parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds()
        return min(86400,max(0,int(seconds)))
    except (ValueError,TypeError,OverflowError):return None


def stream_error(state,error):
    code=error.get('code') or error.get('type') if isinstance(error,dict) else None
    kind='quota' if code in QUOTA_CODES else {'rate_limit_exceeded':'rate_limit','rate_limit_error':'rate_limit',
          'authentication_error':'authentication','permission_error':'permission','overloaded_error':'overloaded','context_length_exceeded':'context_limit'}.get(code,'generation_failed')
    state.fail(kind,'The provider reported a generation failure. Check account/model access or wait for rate limits, then explicitly retry.')


class IdleBody:
    def __init__(self,response,timeout):self.response,self.timeout=response,timeout
    async def aiter_bytes(self):
        iterator=self.response.aiter_bytes();size=0
        try:
            while True:
                try:chunk=await asyncio.wait_for(anext(iterator),self.timeout)
                except StopAsyncIteration:return
                size+=len(chunk)
                if size>8*1024*1024:raise ValueError('response limit')
                yield chunk
        finally:await iterator.aclose()


class CloudAdapter:
    modes=('cloud',)
    generation_timeout=180
    idle_timeout=30
    metadata_timeout=20
    framing='sse'

    def __init__(self,settings,client,models=None):self.settings,self.client,self.models=settings,client,models

    def error(self,code,message,**kwargs):return ProviderError(code,message,provider=self.provider,**kwargs)

    def headers(self,selection):
        try:
            endpoint_for(self.provider,'cloud',selection.endpoint)
            if selection.provider!=self.provider or selection.mode!='cloud' or not self.models or not selection.connection_id:raise LibraryError(409,'Connect provider: use a saved cloud connection with its own API key.')
            row=self.models.check_frozen({'provider':self.provider,'mode':'cloud','endpoint':selection.endpoint,'connection_id':selection.connection_id,'connection_revision_id':selection.connection_revision_id})
            key=self.models.credentials.get(row)
            if not key:raise CredentialUnavailable()
        except (LibraryError,CredentialUnavailable):raise self.error('credentials_unavailable','Connect provider: check its saved cloud connection and API key on the PC.') from None
        headers={'Authorization':'Bearer '+key,'Accept':'text/event-stream' if self.framing=='sse' else 'application/x-ndjson'}
        if self.provider=='anthropic':headers['anthropic-version']='2026-10-21'
        return headers

    async def http_error(self,response):
        # Inspect only bounded machine codes. Never retain a provider message,
        # raw response, request object, URL query or credential in an error.
        code=None
        try:
            body=bytearray()
            async for chunk in IdleBody(response,5).aiter_bytes():
                if len(body)+len(chunk)>16384:break
                body.extend(chunk)
            error=json.loads(body).get('error',{})
            if isinstance(error,dict):
                details=error.get('details')
                code=error.get('code') or (details.get('error_code') if isinstance(details,dict) else None) or error.get('type')
                if self.provider=='anthropic' and isinstance(error.get('message'),str) and error['message'].startswith('Your credit balance is too low'):code='credit_balance_too_low'
        except (ValueError,TypeError,AttributeError,httpx.HTTPError,TimeoutError):pass
        status=response.status_code
        if code in QUOTA_CODES or status==402:
            kind,message='quota','API billing or quota is unavailable. Check the provider account before retrying.'
        elif status==401:kind,message='authentication','The provider rejected the API key. Replace it on the PC.'
        elif status==403 or code=='organization_on_hold':kind,message='permission','This account cannot access the selected model. Check provider permissions.'
        elif status==404:kind,message='model_unavailable','The model or API endpoint was not found. Refresh models or enter an available model ID.'
        elif status==429:kind,message='rate_limit','The provider is rate limiting requests. Wait before explicitly retrying.'
        elif code in {'context_length_exceeded','prompt_too_long'} or status==413:kind,message='context_limit','The provider rejected the context length. Shorten the profile, references or input.'
        elif status in {400,422}:kind,message='unsupported_parameters','The provider rejected this model or its parameters. Check the model ID and supported settings.'
        elif status>=500:kind,message='overloaded','The provider is temporarily unavailable. Wait before explicitly retrying.'
        else:kind,message='http_error','The provider request failed. Check the connection and explicitly retry.'
        return self.error(kind,message,status=status,retry_after=retry_seconds(response.headers.get('retry-after')))

    async def metadata(self,selection,path,params=None):
        headers=self.headers(selection);headers['Accept']='application/json'
        try:
            async with asyncio.timeout(min(self.metadata_timeout,self.settings.probe_timeout+5)):
                async with self.client.stream('GET',selection.endpoint+path,params=params,headers=headers,timeout=httpx.Timeout(self.settings.probe_timeout,connect=5),follow_redirects=False) as response:
                    if response.status_code!=200:raise await self.http_error(response)
                    raw=bytearray()
                    async for chunk in IdleBody(response,self.idle_timeout).aiter_bytes():
                        if len(raw)+len(chunk)>1048576:raise ValueError('metadata size')
                        raw.extend(chunk)
                    if headers['Authorization'][7:].encode() in raw:raise ValueError('credential reflected in metadata')
                    result=json.loads(raw)
                    if not isinstance(result,dict):raise ValueError('metadata shape')
                    return result
        except (httpx.TimeoutException,TimeoutError):raise self.error('timeout','Provider metadata timed out. Check the connection and refresh.') from None
        except httpx.RequestError:raise self.error('unavailable','The provider connection failed. Check the network and refresh.') from None
        except (ValueError,TypeError,KeyError,AttributeError):raise self.error('invalid_response','The provider returned invalid or oversized model metadata.') from None

    def validate_context(self,request,selection):
        # Conservative UTF-8 byte upper estimate, not a tokenizer claim.
        limit=self.capabilities(selection).context_tokens or 32768
        if len((request.system+request.user_text).encode('utf-8'))+request.max_output_tokens+512>limit:
            raise self.error('context_limit','The conservative context estimate exceeds this connection’s 32K safety budget. Shorten the profile, references or conversation; current input was not truncated.')

    async def check(self,selection):
        if hasattr(self,'selected_model'):usable=await self.selected_model(selection)
        else:
            catalogue=await self.discover_models(selection)
            usable=any(m.id==selection.model and m.usable for m in catalogue.models)
        if not usable:raise self.error('model_unavailable','This model was not found in provider discovery. Refresh models or explicitly test its exact ID.')
        return EngineStatus(name='language_model',state='ready',detail='Metadata checked. Model generation access still requires a reply; no campaign content was sent.')

    async def discover_models(self,selection):
        try:
            async with asyncio.timeout(30):return await self._discover_models(selection)
        except TimeoutError:raise self.error('timeout','Provider model discovery took too long. Refresh or enter an exact model ID.') from None

    async def stream(self,request,selection):
        started=perf_counter();first=None;parser=self.parser(selection);request_id=None;secret=None;effective=None
        def evidence(reason):
            value=parser.evidence(request_id,first,perf_counter()-started,reason)
            if secret:
                value=replace(value,model=selection.model if secret in value.model else value.model,
                              request_id=None if value.request_id and secret in value.request_id else value.request_id)
            return replace(value,api_mode=self.capabilities(selection).api_mode,effective_options=effective)
        try:
            self.validate_context(request,selection)
            headers=self.headers(selection);secret=headers['Authorization'][7:];payload=self.payload(request,selection)
            effective=[('max_output_tokens',request.max_output_tokens)]
            if 'temperature' in payload:effective.append(('temperature',payload['temperature']))
            if 'reasoning' in payload:effective.append(('reasoning_effort',payload['reasoning']['effort']))
            if 'output_config' in payload:effective.append(('reasoning_effort',payload['output_config']['effort']))
            effective=tuple(effective)
            async with asyncio.timeout(self.generation_timeout):
                async with self.client.stream('POST',selection.endpoint+self.chat_path,json=payload,headers=headers,timeout=httpx.Timeout(self.idle_timeout,connect=5),follow_redirects=False) as response:
                    request_id=identifier(response.headers.get('x-request-id') or response.headers.get('request-id'))
                    if response.status_code!=200:raise await self.http_error(response)
                    body=IdleBody(response,self.idle_timeout)
                    async def records():
                        if self.framing=='ndjson':
                            async for item in ndjson_objects(body):yield item
                        else:
                            async for event,data in sse_events(body):
                                item=json.loads(data)
                                if not isinstance(item,dict) or event and event!=item.get('type'):raise ValueError('event type mismatch')
                                yield item
                    async for item in records():
                        if secret in json.dumps(item):raise ValueError('credential reflected in response')
                        text=parser.feed(item)
                        if secret in parser.text:raise ValueError('credential reflected across text frames')
                        if text:
                            if first is None:first=perf_counter()-started
                            yield TextDelta(text)
                    parser.finish()
        except asyncio.CancelledError as exc:
            exc.completion=evidence('cancelled');raise
        except (httpx.TimeoutException,TimeoutError):
            exc=self.error('timeout','Provider generation timed out. The request may have been accepted; retry explicitly.')
            exc.completion=evidence('timeout');raise exc from None
        except httpx.RequestError:
            exc=self.error('unavailable','Provider connection ended unexpectedly. The request may have been accepted; retry explicitly.')
            exc.completion=evidence('connection_lost');raise exc from None
        except ProviderError as exc:
            if secret and selection.connection_id and hasattr(self.models,'availability'):
                choice={'connection_id':selection.connection_id,'connection_revision_id':selection.connection_revision_id,'provider':selection.provider,'mode':selection.mode,'endpoint':selection.endpoint,'model':selection.model}
                try:self.models.availability.record_test(choice,exc,identity=(selection.connection_id,selection.connection_revision_id,hashlib.sha256(secret.encode()).hexdigest()))
                except LibraryError:pass # The connection changed while the request was in flight.
            exc.completion=evidence(exc.code);raise
        except (ValueError,TypeError,KeyError,AttributeError,UnicodeError):
            exc=self.error('invalid_response','The provider returned an invalid or oversized response stream. Incomplete text was not sent to speech.')
            exc.completion=evidence('invalid_response');raise exc from None
        yield evidence('stop')


class ReplyState:
    def __init__(self,provider,model):
        self.provider,self.model=provider,model;self.terminal=False;self.text='';self.usage=None;self.response_id=None

    def fail(self,code,message):raise ProviderError(code,message,provider=self.provider)

    def text_delta(self,text):
        if not isinstance(text,str):raise ValueError('text')
        self.text+=text
        if len(self.text)>12000:self.fail('output_limit','Model reply exceeded the conversation limit.')
        if re.search(r'<\s*/?\s*(think|analysis|reasoning)\b',self.text,re.I):self.fail('unsupported_output','The provider mixed reasoning markup into spoken text. Select a model with separated text output.')
        return text

    def resolved(self,model):
        if not identifier(model):raise ValueError('model')
        self.model=model

    def finish(self):
        from ..speaker_context import complete_utterance
        if not self.terminal or not complete_utterance(self.text):self.fail('incomplete','The provider did not finish a complete NPC reply. No incomplete speech was synthesized; retry explicitly.')

    def evidence(self,request_id,first,total,reason):
        return ModelCompleted(self.provider,self.model,reason,self.usage,request_id or self.response_id,first,total,provenance='cloud')
