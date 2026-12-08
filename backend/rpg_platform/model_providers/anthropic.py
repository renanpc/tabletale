"""Native Anthropic Messages SSE; text blocks only, pinned API contract."""
from urllib.parse import quote
from .cloud import CloudAdapter,ReplyState,count,identifier,stream_error
from .contracts import ModelCapabilities,ModelCatalogue,ModelInfo,ModelUsage


class AnthropicAdapter(CloudAdapter):
    provider='anthropic';chat_path='/v1/messages'

    def __init__(self,settings,client,models=None):super().__init__(settings,client,models);self.low_effort=set()

    def capabilities(self,selection):
        return ModelCapabilities('anthropic',selection.model,'messages',reasoning_effort='low' if (selection.connection_revision_id,selection.model) in self.low_effort else None,context_tokens=32768,provenance='cloud')

    def payload(self,request,selection):
        # Sampling/thinking defaults vary across Claude versions. Do not send
        # unsupported tuning parameters based on a friendly family label.
        result={'model':selection.model,'system':request.system,'messages':[{'role':'user','content':request.user_text}],
                'stream':True,'max_tokens':request.max_output_tokens}
        if self.capabilities(selection).reasoning_effort:result['output_config']={'effort':'low'}
        return result

    def remember(self,selection,name,row):
        capabilities=row.get('capabilities') or {};key=(selection.connection_revision_id,name);self.low_effort.discard(key)
        if isinstance(capabilities,dict):
            effort=capabilities.get('effort') or {}
            if isinstance(effort,dict) and isinstance(effort.get('low'),dict) and effort['low'].get('supported') is True:self.low_effort.add(key)
        if len(self.low_effort)>1024:self.low_effort.clear()

    async def selected_model(self,selection):
        row=await self.metadata(selection,'/v1/models/'+quote(selection.model,safe=''))
        if not identifier(row.get('id')):raise self.error('invalid_response','Claude returned invalid selected-model metadata.')
        self.remember(selection,selection.model,row)
        return row.get('lifecycle')!='retired'

    async def _discover_models(self,selection):
        found={};cursor=None;seen=set()
        for _ in range(10):
            data=await self.metadata(selection,'/v1/models',{'limit':100,**({'after_id':cursor} if cursor else {})})
            rows=data.get('data')
            if not isinstance(rows,list) or len(rows)>100:raise self.error('invalid_response','Claude returned an invalid model catalogue page.')
            for row in rows:
                name=identifier(row.get('id')) if isinstance(row,dict) else None
                if not name:raise self.error('invalid_response','Claude returned an invalid model ID.')
                self.remember(selection,name,row)
                found[name]=ModelInfo(name,None,'cloud',row.get('lifecycle')!='retired',context_tokens=count(row.get('max_input_tokens')),detail='Metadata only. Use Test reply to verify generation with this account.')
            if data.get('has_more') is False:return ModelCatalogue('anthropic',tuple(found.values()))
            cursor=identifier(data.get('last_id'))
            if data.get('has_more') is not True or not cursor or cursor in seen:raise self.error('invalid_response','Claude returned invalid catalogue pagination.')
            seen.add(cursor)
        raise self.error('invalid_response','Claude model discovery exceeded its page limit. Enter an exact model ID and use Test reply.')

    def parser(self,selection):return AnthropicReply(selection.model)


class AnthropicReply(ReplyState):
    def __init__(self,model):
        super().__init__('anthropic',model);self.started=False;self.blocks={};self.closed=set();self.reason=None;self.tokens={}

    def usage_update(self,value):
        if isinstance(value,dict):
            for key in ('input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens'):
                if key in value:self.tokens[key]=count(value[key])
            details=value.get('output_tokens_details')
            if isinstance(details,dict):self.tokens['reasoning_tokens']=count(details.get('thinking_tokens'))
            self.usage=ModelUsage(self.tokens.get('input_tokens'),self.tokens.get('output_tokens'),self.tokens.get('cache_read_input_tokens'),self.tokens.get('reasoning_tokens'),self.tokens.get('cache_creation_input_tokens'))

    def feed(self,item):
        if not isinstance(item,dict) or not isinstance(item.get('type'),str):raise ValueError('event')
        kind=item['type']
        if self.terminal:raise ValueError('event after stop')
        if kind=='error':stream_error(self,item.get('error'))
        if kind=='ping':return None
        if kind=='message_start':
            if self.started:raise ValueError('duplicate start')
            message=item['message']
            if message.get('role')!='assistant' or message.get('content'):raise ValueError('message start')
            self.response_id=identifier(message.get('id'))
            if not self.response_id:raise ValueError('message ID')
            self.resolved(message['model']);self.usage_update(message.get('usage'));self.started=True
            return None
        if not self.started:raise ValueError('missing message start')
        if kind=='content_block_start':
            index=item['index'];block=item['content_block'];blocktype=block.get('type')
            if type(index) is not int or index<0 or index in self.blocks or self.reason:raise ValueError('block index')
            if blocktype not in {'text','thinking','redacted_thinking'}:self.fail('unsupported_output','Claude returned a tool or non-dialogue block. Only NPC spoken text is accepted.')
            self.blocks[index]=blocktype
            if blocktype=='text':return self.text_delta(block.get('text',''))
        elif kind=='content_block_delta':
            index=item['index'];delta=item['delta'];blocktype=self.blocks.get(index)
            if blocktype is None or index in self.closed:raise ValueError('delta outside block')
            if blocktype=='text':
                if delta.get('type')!='text_delta':self.fail('unsupported_output','Claude returned unsupported content in a text block.')
                return self.text_delta(delta['text'])
            if delta.get('type') not in {'thinking_delta','signature_delta'}:raise ValueError('thinking delta')
        elif kind=='content_block_stop':
            index=item['index']
            if index not in self.blocks or index in self.closed:raise ValueError('block stop')
            self.closed.add(index)
        elif kind=='message_delta':
            self.usage_update(item.get('usage'));reason=item.get('delta',{}).get('stop_reason')
            if reason:
                if self.reason or len(self.closed)!=len(self.blocks):raise ValueError('early/duplicate stop reason')
                self.reason=reason
                if reason!='end_turn':self.fail('refusal' if reason=='refusal' else 'unsupported_output' if reason=='tool_use' else 'incomplete','Claude ended without a complete dialogue reply. No incomplete speech was synthesized; explicitly retry.')
        elif kind=='message_stop':
            if self.reason!='end_turn' or len(self.closed)!=len(self.blocks):raise ValueError('message stop')
            self.terminal=True
        return None
