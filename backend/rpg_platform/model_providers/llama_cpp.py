"""Local llama-server discovery/readiness with shared chat-completions streaming."""
import httpx
from ..domain import EngineStatus
from .contracts import ModelCapabilities,ModelCatalogue,ModelInfo,ProviderError
from .lm_studio import LMStudioAdapter


class LlamaCppAdapter(LMStudioAdapter):
    provider='llama_cpp'
    label='llama.cpp'

    def capabilities(self,selection):
        return ModelCapabilities(self.provider,selection.model,'chat_completions',temperature=True,enable_thinking=False,reasoning_effort='none',provenance='local')

    async def discover_models(self,selection):
        try:
            response=await self.client.get(selection.endpoint+'/v1/models',timeout=10)
            response.raise_for_status();items=response.json()['data']
            if not isinstance(items,list):raise ValueError('catalogue')
            found={}
            for item in items:
                key=item['id']
                if not isinstance(key,str) or not key.strip() or len(key)>200:raise ValueError('model ID')
                status=item.get('status',{})
                if not isinstance(status,dict):raise ValueError('status')
                state=status.get('value')
                loaded=state=='loaded' if state else (item['meta'] is not None if 'meta' in item else None)
                architecture=item.get('architecture',{})
                if not isinstance(architecture,dict):raise ValueError('architecture')
                output=architecture.get('output_modalities')
                if output is not None and (not isinstance(output,list) or any(not isinstance(v,str) for v in output)):raise ValueError('modalities')
                usable=output is None or 'text' in output
                found[key]=ModelInfo(key,loaded,provenance='local',usable=usable,detail=None if usable else 'This model does not generate NPC text.')
            return ModelCatalogue(self.provider,tuple(found.values()))
        except httpx.TimeoutException as exc:raise ProviderError('timeout','llama.cpp model discovery timed out.',provider=self.provider) from exc
        except httpx.RequestError as exc:raise ProviderError('unavailable','llama.cpp is offline. Start llama-server and check its address.',provider=self.provider) from exc
        except httpx.HTTPStatusError as exc:
            detail='llama.cpp requires an API key; this local connection currently supports servers without API-key authentication.' if exc.response.status_code==401 else f'llama.cpp model discovery returned {exc.response.status_code}. Check the root server address and /v1/models support.'
            raise ProviderError('http_error',detail,provider=self.provider,status=exc.response.status_code) from exc
        except (ValueError,TypeError,KeyError,AttributeError) as exc:raise ProviderError('invalid_response','llama.cpp returned an invalid model list.',provider=self.provider) from exc

    async def check(self,selection):
        try:
            response=await self.client.get(selection.endpoint+'/health',timeout=10)
            if response.status_code==503:return EngineStatus(name='language_model',state='loading',detail='llama.cpp is loading its model. Wait and retry.')
            response.raise_for_status()
            if response.json().get('status')!='ok':raise ValueError('health')
            catalogue=await self.discover_models(selection)
            model=next((m for m in catalogue.models if m.id==selection.model),None)
            if selection.model=='catalogue':
                ready=any(m.usable for m in catalogue.models)
                return EngineStatus(name='language_model',state='ready' if ready else 'unavailable',detail='llama.cpp is reachable.' if ready else 'llama.cpp has no text models available. Start llama-server with a chat model.')
            if model is None:return EngineStatus(name='language_model',state='unavailable',detail='The selected model is not listed by llama.cpp. Refresh models and select its exact ID or server alias.')
            if not model.usable:return EngineStatus(name='language_model',state='unavailable',detail='The selected llama.cpp model does not generate NPC text.')
            if model.loaded is False:return EngineStatus(name='language_model',state='unavailable',detail='Load the selected model in llama.cpp, then retry.')
            return EngineStatus(name='language_model',state='ready',detail='llama.cpp model is ready.')
        except ProviderError as exc:return EngineStatus(name='language_model',state='unavailable',detail=str(exc))
        except (httpx.HTTPError,ValueError,TypeError,AttributeError):return EngineStatus(name='language_model',state='unavailable',detail='Cannot reach a ready llama.cpp server. Start llama-server and check its root address.')
