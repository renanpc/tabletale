"""Basalt's local model catalogue, readiness and OpenAI-compatible text stream."""
import httpx
from ..domain import EngineStatus
from .contracts import ModelCapabilities,ModelCatalogue,ModelInfo,ProviderError
from .lm_studio import LMStudioAdapter


class BasaltAdapter(LMStudioAdapter):
    provider='basalt'
    label='Basalt'

    def capabilities(self,selection):
        return ModelCapabilities(self.provider,selection.model,'chat_completions',temperature=True,reasoning_effort='none',provenance='local')

    def payload(self,request,selection):
        # Basalt accepts this at the top level, independently of template kwargs.
        return super().payload(request,selection)|{'enable_thinking':False}

    async def discover_models(self,selection):
        try:
            response=await self.client.get(selection.endpoint+'/v1/models',timeout=10)
            response.raise_for_status();items=response.json()['data']
            if not isinstance(items,list):raise ValueError('catalogue')
            found={}
            for item in items:
                key=item['id']
                if not isinstance(key,str) or not key.strip() or len(key)>200:raise ValueError('model ID')
                status=item.get('status',{});architecture=item.get('architecture',{})
                if not isinstance(status,dict) or not isinstance(architecture,dict):raise ValueError('model metadata')
                state=status.get('value')
                if state is not None and state not in {'loaded','loading','unloaded'}:raise ValueError('model status')
                output=architecture.get('output_modalities')
                if output is not None and (not isinstance(output,list) or any(not isinstance(v,str) for v in output)):raise ValueError('modalities')
                usable=output is None or 'text' in output
                detail='Basalt is loading this model. Wait and retry.' if state=='loading' else None
                if not usable:detail='This model does not generate NPC text.'
                found[key]=ModelInfo(key,state=='loaded' if state else None,provenance='local',usable=usable,detail=detail)
            return ModelCatalogue(self.provider,tuple(found.values()))
        except httpx.TimeoutException as exc:raise ProviderError('timeout','Basalt model discovery timed out.',provider=self.provider) from exc
        except httpx.RequestError as exc:raise ProviderError('unavailable','Basalt is offline. Start its local server and check its address.',provider=self.provider) from exc
        except httpx.HTTPStatusError as exc:
            detail='Basalt requires an API key. This local connection supports loopback servers without API-key authentication.' if exc.response.status_code==401 else f'Basalt model discovery returned {exc.response.status_code}. Check the root server address and /v1/models support.'
            raise ProviderError('http_error',detail,provider=self.provider,status=exc.response.status_code) from exc
        except (ValueError,TypeError,KeyError,AttributeError) as exc:raise ProviderError('invalid_response','Basalt returned an invalid model list.',provider=self.provider) from exc

    async def check(self,selection):
        try:
            response=await self.client.get(selection.endpoint+'/health',timeout=10)
            if response.status_code==503:return EngineStatus(name='language_model',state='loading',detail='Basalt is starting. Wait and retry.')
            response.raise_for_status();health=response.json()
            if not isinstance(health,dict) or health.get('status')!='ok':raise ValueError('health')
            catalogue=await self.discover_models(selection)
            model=next((m for m in catalogue.models if m.id==selection.model),None)
            if selection.model=='catalogue':
                ready=any(m.usable for m in catalogue.models)
                return EngineStatus(name='language_model',state='ready' if ready else 'unavailable',detail='Basalt is reachable.' if ready else 'Basalt has no text models available. Configure a chat model in Basalt.')
            if model is None:return EngineStatus(name='language_model',state='unavailable',detail='The selected model is not listed by Basalt. Refresh models and select its exact ID or alias.')
            if not model.usable:return EngineStatus(name='language_model',state='unavailable',detail='The selected Basalt model does not generate NPC text.')
            if model.detail or health.get('model')==selection.model and health.get('loading') is True:
                return EngineStatus(name='language_model',state='loading',detail='Basalt is loading the selected model. Wait and retry.')
            # Unloaded/sleeping entries remain routable: Basalt wakes or loads
            # them for a request. Metadata checks must not do that themselves.
            return EngineStatus(name='language_model',state='ready',detail='Basalt model is available.' if model.loaded is False else 'Basalt model is ready.')
        except ProviderError as exc:return EngineStatus(name='language_model',state='unavailable',detail=str(exc))
        except (httpx.HTTPError,ValueError,TypeError,AttributeError):return EngineStatus(name='language_model',state='unavailable',detail='Cannot reach a ready Basalt server. Start Basalt and check its root address.')
