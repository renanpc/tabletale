"""Direct hosted Ollama; never infer hosted availability from localhost."""
from .cloud import CloudAdapter,ReplyState,count,identifier
from .contracts import ModelCapabilities,ModelCatalogue,ModelInfo,ModelUsage
from .ollama import canonical,seconds
from .contracts import NativeTimings


class OllamaCloudAdapter(CloudAdapter):
    provider='ollama';chat_path='/api/chat';framing='ndjson'

    def capabilities(self,selection):
        return ModelCapabilities('ollama',selection.model,'ollama_cloud_chat',context_tokens=32768,provenance='cloud')

    async def _discover_models(self,selection):
        data=await self.metadata(selection,'/api/tags');rows=data.get('models')
        if not isinstance(rows,list) or len(rows)>512:raise self.error('invalid_response','Ollama Cloud returned an invalid hosted catalogue. Enter an exact hosted ID and use Test reply.')
        found={}
        for row in rows:
            name=identifier(row.get('name') or row.get('model')) if isinstance(row,dict) else None
            if not name:raise self.error('invalid_response','Ollama Cloud returned an invalid model ID.')
            caps=row.get('capabilities',[])
            if not isinstance(caps,list) or not all(isinstance(c,str) and len(c)<64 for c in caps):raise self.error('invalid_response','Ollama Cloud returned invalid model capabilities.')
            found[name]=ModelInfo(name,None,'cloud','completion' in caps if caps else True,tuple(caps),detail='Hosted catalogue; account access and text generation require Test reply.')
        return ModelCatalogue('ollama',tuple(found.values()))

    def payload(self,request,selection):
        # Cloud servers own memory/context/loading policy. Never forward
        # num_ctx, keep_alive, a local suffix or local template controls.
        return {'model':selection.model,'messages':[{'role':'system','content':request.system},{'role':'user','content':request.user_text}],
                'stream':True,'options':{'num_predict':request.max_output_tokens}}

    def parser(self,selection):return OllamaCloudReply(selection.model)


class OllamaCloudReply(ReplyState):
    def __init__(self,model):super().__init__('ollama',model);self.requested=model;self.timings=None

    def feed(self,item):
        if not isinstance(item,dict) or self.terminal:raise ValueError('record after done')
        if item.get('error'):self.fail('generation_failed','Ollama Cloud generation failed. Check hosted model/account access and explicitly retry.')
        model=item.get('model',self.model)
        if not identifier(model) or canonical(model)!=canonical(self.requested):self.fail('model_mismatch','Ollama Cloud returned a different model. Output was rejected.')
        self.resolved(model)
        if type(item.get('done')) is not bool:raise ValueError('done')
        message=item.get('message') or {}
        if not isinstance(message,dict) or message.get('role','assistant')!='assistant':raise ValueError('message')
        if message.get('tool_calls') or message.get('images') or message.get('refusal'):self.fail('unsupported_output','Ollama Cloud returned non-dialogue content.')
        text=self.text_delta(message.get('content',''))
        if item['done']:
            self.usage=ModelUsage(count(item.get('prompt_eval_count')),count(item.get('eval_count')),count(item.get('prompt_eval_cached_count')))
            self.timings=NativeTimings(*(seconds(item.get(k)) for k in ('total_duration','load_duration','prompt_eval_duration','eval_duration')))
            if item.get('done_reason')!='stop':self.fail('incomplete','Ollama Cloud ended the reply early. No incomplete speech was synthesized; explicitly retry.')
            self.terminal=True
        return text

    def evidence(self,request_id,first,total,reason):
        from dataclasses import replace
        return replace(super().evidence(request_id,first,total,reason),native_timings=self.timings)


class OllamaAdapter:
    """One provider identity with explicit, non-fallback local/cloud modes."""
    modes=('local','cloud')
    def __init__(self,settings,client,models=None):
        from .ollama import OllamaLocalAdapter
        self.local=OllamaLocalAdapter(settings,client);self.cloud=OllamaCloudAdapter(settings,client,models)
    @property
    def generation_timeout(self):return self.local.generation_timeout
    @generation_timeout.setter
    def generation_timeout(self,value):self.local.generation_timeout=value;self.cloud.generation_timeout=value
    def adapter(self,selection):return self.cloud if selection.mode=='cloud' else self.local
    async def check(self,selection):return await self.adapter(selection).check(selection)
    async def discover_models(self,selection):return await self.adapter(selection).discover_models(selection)
    def capabilities(self,selection):return self.adapter(selection).capabilities(selection)
    def stream(self,request,selection):return self.adapter(selection).stream(request,selection)
