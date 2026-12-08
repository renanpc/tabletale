"""OpenAI Responses API; local history, explicit completion, no hosted storage."""
import re
from urllib.parse import quote
from .cloud import CloudAdapter,ReplyState,count,identifier,stream_error
from .contracts import ModelCapabilities,ModelCatalogue,ModelInfo,ModelUsage


def text_model(model):
    # Exclude known non-conversation modes without making a stale whitelist
    # block new/account-specific fine-tunes. Metadata is never proof of use.
    return not any(x in model for x in ('embedding','audio','realtime','transcribe','tts','image','search','moderation','whisper','dall-e','sora'))


class OpenAIAdapter(CloudAdapter):
    provider='openai';chat_path='/v1/responses'

    def capabilities(self,selection):
        # Discovery lists IDs, not supported sampling/reasoning parameters.
        # Unknown families use API defaults rather than trial paid requests.
        temperature=bool(re.fullmatch(r'gpt-4\.(?:1|1-mini|1-nano)(?:-\d{4}-\d{2}-\d{2})?',selection.model))
        effort=None
        if re.fullmatch(r'gpt-5\.[12](?:-\d{4}-\d{2}-\d{2})?',selection.model):effort='none'
        elif re.fullmatch(r'(?:o3|o4-mini)(?:-\d{4}-\d{2}-\d{2})?',selection.model):effort='low'
        return ModelCapabilities('openai',selection.model,'responses',temperature=temperature,reasoning_effort=effort,context_tokens=32768,provenance='cloud')

    def payload(self,request,selection):
        result={'model':selection.model,'instructions':request.system,'input':[{'role':'user','content':request.user_text}],
                'stream':True,'store':False,'max_output_tokens':request.max_output_tokens}
        if self.capabilities(selection).temperature:result['temperature']=request.temperature
        if self.capabilities(selection).reasoning_effort:result['reasoning']={'effort':self.capabilities(selection).reasoning_effort}
        return result

    async def _discover_models(self,selection):
        data=await self.metadata(selection,'/v1/models');rows=data.get('data')
        if not isinstance(rows,list) or len(rows)>2048:raise self.error('invalid_response','OpenAI returned an invalid or oversized model catalogue.')
        found={}
        for row in rows:
            name=identifier(row.get('id')) if isinstance(row,dict) else None
            if not name:raise self.error('invalid_response','OpenAI returned an invalid model ID.')
            found[name]=ModelInfo(name,None,'cloud',text_model(name),detail='Discovery does not verify Responses generation support. Use Test reply for an exact model ID.')
        return ModelCatalogue('openai',tuple(found.values()))

    async def selected_model(self,selection):
        data=await self.metadata(selection,'/v1/models/'+quote(selection.model,safe=''))
        model=identifier(data.get('id'))
        if not model:raise self.error('invalid_response','OpenAI returned invalid selected-model metadata.')
        return text_model(model)

    def parser(self,selection):return OpenAIReply(selection.model)


class OpenAIReply(ReplyState):
    def __init__(self,model):super().__init__('openai',model)

    def response(self,value):
        if not isinstance(value,dict):raise ValueError('response')
        if 'model' in value:self.resolved(value['model'])
        if 'id' in value:
            rid=identifier(value['id'])
            if not rid or self.response_id and rid!=self.response_id:raise ValueError('response ID')
            self.response_id=rid
        usage=value.get('usage')
        if isinstance(usage,dict):
            cached=usage.get('input_tokens_details') or {};reasoning=usage.get('output_tokens_details') or {}
            self.usage=ModelUsage(count(usage.get('input_tokens')),count(usage.get('output_tokens')),count(cached.get('cached_tokens')),count(reasoning.get('reasoning_tokens')))
        return value

    def item(self,item):
        if not isinstance(item,dict):raise ValueError('item')
        kind=item.get('type')
        if kind=='reasoning':return ''
        if kind!='message' or item.get('role')!='assistant':self.fail('unsupported_output','OpenAI returned a tool or non-dialogue item. Only NPC spoken text is accepted.')
        parts=item.get('content',[])
        if not isinstance(parts,list):raise ValueError('content')
        text=''
        for part in parts:
            if not isinstance(part,dict) or part.get('type')!='output_text':self.fail('refusal' if isinstance(part,dict) and part.get('type')=='refusal' else 'unsupported_output','OpenAI returned a refusal or non-text content instead of NPC dialogue.')
            if not isinstance(part.get('text'),str):raise ValueError('output text')
            text+=part['text']
        return text

    def feed(self,item):
        if not isinstance(item,dict) or not isinstance(item.get('type'),str):raise ValueError('event')
        if self.terminal:raise ValueError('event after terminal')
        kind=item['type']
        if kind in {'response.created','response.in_progress','response.queued'}:self.response(item['response'])
        elif kind=='response.output_text.delta':
            if type(item.get('output_index')) is not int or type(item.get('content_index')) is not int:raise ValueError('text index')
            return self.text_delta(item['delta'])
        elif kind in {'response.refusal.delta','response.refusal.done'}:self.fail('refusal','OpenAI declined the requested reply. Adjust the input and explicitly retry.')
        elif kind in {'response.output_item.added','response.output_item.done'}:self.item(item['item'])
        elif kind in {'response.content_part.added','response.content_part.done'}:
            if item.get('part',{}).get('type')!='output_text':self.fail('unsupported_output','OpenAI returned non-dialogue content.')
        elif kind in {'response.completed','response.incomplete','response.failed'}:
            response=self.response(item['response'])
            if kind!='response.completed' or response.get('status')!='completed':
                if response.get('error'):stream_error(self,response['error'])
                self.fail('incomplete' if kind=='response.incomplete' else 'generation_failed','OpenAI did not complete the reply. Incomplete text was not sent to speech; explicitly retry.')
            output=response.get('output')
            if not isinstance(output,list):raise ValueError('final output')
            final=''.join(self.item(row) for row in output)
            if final!=self.text:raise ValueError('final text differs from streamed output')
            self.terminal=True
        elif kind=='error':stream_error(self,item.get('error',item))
        elif kind.startswith(('response.function_call','response.web_search','response.file_search','response.code_interpreter','response.mcp','response.image_generation','response.audio')):
            self.fail('unsupported_output','OpenAI returned a tool or non-text event instead of dialogue.')
        # Reasoning, annotations and future bookkeeping events are not speech.
        return None
