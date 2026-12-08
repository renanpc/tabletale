"""Route a frozen model choice without fallback or provider-specific NPC context."""
from ..npc_request import build_npc_request
from dataclasses import replace
from ..library import LibraryError
from .contracts import ModelCompleted,ModelSelection,ProviderError
from .lm_studio import LMStudioAdapter
from .llama_cpp import LlamaCppAdapter
from .basalt import BasaltAdapter
from .ollama_cloud import OllamaAdapter
from .openai import OpenAIAdapter
from .anthropic import AnthropicAdapter
from .streams import closing_stream,completed_text


class LanguageModelRouter:
    def __init__(self,settings,client,*,adapters=None,models=None):
        self.settings,self.client=settings,client
        self.models=models
        self.adapters={'lm_studio':LMStudioAdapter(settings,client),'llama_cpp':LlamaCppAdapter(settings,client),'basalt':BasaltAdapter(settings,client),'ollama':OllamaAdapter(settings,client,models),'openai':OpenAIAdapter(settings,client,models),'anthropic':AnthropicAdapter(settings,client,models)} if adapters is None else dict(adapters)

    def selection(self,config):
        # Model-only legacy snapshots retain their historical local routing.
        snapshot=config.get('model_selection');provider=config.get('model_provider','lm_studio');model=config.get('model');endpoint=self.settings.lm_studio_url;options={}
        if snapshot:
            from .settings import endpoint_for,Options
            try:
                if self.models:self.models.check_frozen(snapshot)
                provider=snapshot['provider'];model=snapshot['model'];endpoint=endpoint_for(provider,snapshot['mode'],snapshot['endpoint'])
                options=Options.model_validate(snapshot.get('options',{})).model_dump(exclude_none=True)
                if config.get('model')!=model:raise LibraryError(409,'Saved model selection does not match the turn. Reapply the model explicitly.')
            except LibraryError as exc:raise ProviderError('connection_unavailable',exc.detail,provider=provider) from None
        if not isinstance(provider,str) or provider not in self.adapters:raise ProviderError('unsupported_provider','This model provider is not configured. Select a supported provider.',provider=provider if isinstance(provider,str) else 'model')
        if not isinstance(model,str) or not model.strip():raise ProviderError('model_unavailable','Choose a model before starting the conversation.',provider=provider)
        return ModelSelection(provider,model,endpoint,snapshot.get('connection_id') if snapshot else None,snapshot.get('connection_revision_id') if snapshot else None,tuple(options.items()),snapshot['mode'] if snapshot else 'local')

    async def check(self,config):
        selection=self.selection(config);status=await self.adapters[selection.provider].check(selection)
        if status.state!='ready':raise ProviderError('unavailable',status.detail,provider=selection.provider)

    async def discover_models(self,config):
        selection=self.selection(config);return await self.adapters[selection.provider].discover_models(selection)

    async def stream_events(self,config,history,text):
        selection=self.selection(config);request=build_npc_request(config,history,text)
        options=dict(selection.options)
        if 'max_output_tokens' in options:request=replace(request,max_output_tokens=options['max_output_tokens'])
        if 'temperature' in options:request=replace(request,temperature=options['temperature'])
        iterator=self.adapters[selection.provider].stream(request,selection)
        async with closing_stream(iterator):
            async for event in iterator:
                if isinstance(event,ModelCompleted) and event.provider!=selection.provider:raise ProviderError('invalid_response','The model returned completion for a different provider.',provider=selection.provider)
                yield event

    async def stream(self,config,history,text):
        # String-stream compatibility for existing integrations and callers.
        iterator=completed_text(self.stream_events(config,history,text))
        async with closing_stream(iterator):
            async for text in iterator:yield text
