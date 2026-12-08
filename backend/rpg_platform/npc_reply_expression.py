"""Incremental extraction of speech from a bounded provider-neutral JSON reply."""
import json,re
from .speaker_context import complete_utterance
from .voice_expression import TONES,POLICY
class ReplyFormatError(ValueError):pass
def pairs(values):
 result={}
 for key,value in values:
  if key in result:raise ReplyFormatError('Duplicate reply fields. Retry the reply.')
  result[key]=value
 return result
def unfence(value,final=False):
 value=value.lstrip()
 if value.startswith('```'):
  if '\n' not in value:return ''
  value=value.split('\n',1)[1]
  if final and value.rstrip().endswith('```'):value=value.rstrip()[:-3].rstrip()
 return value
def string_prefix(value):
 decoder=json.JSONDecoder()
 try:
  result,_=decoder.raw_decode(value)
  return result if isinstance(result,str) else ''
 except json.JSONDecodeError:pass
 body=value[1:];escaped=False
 for index,char in enumerate(body):
  if char=='"' and not escaped:body=body[:index];break
  if char=='\\':escaped=not escaped
  else:escaped=False
 if escaped:body=body[:-1]
 tail=re.search(r'(?<!\\)(?:\\\\)*\\u[0-9a-fA-F]{0,3}$',body)
 if tail:body=body[:body.rfind('\\u')]
 try:result=json.loads('"'+body+'"')
 except (json.JSONDecodeError,UnicodeError):return ''
 if result and 0xD800<=ord(result[-1])<=0xDBFF:result=result[:-1]
 return result
class ExpressionReply:
 def __init__(self):self.raw='';self.text='';self.structured=None;self.delivery={'policy':POLICY,'tone':'neutral','source':'automatic'};self.fallback=None
 def feed(self,delta):
  self.raw+=delta
  if len(self.raw)>12000:raise ReplyFormatError('Voice reply envelope is too long. Retry a shorter reply.')
  value=unfence(self.raw)
  if not value or value in ('`','``'):return ''
  if self.structured is None:self.structured=value.startswith('{')
  if not self.structured:candidate=value
  else:
   decoder=json.JSONDecoder();pos=1;candidate=''
   while pos<len(value):
    while pos<len(value) and value[pos] in ' \t\r\n,':pos+=1
    if pos>1024:raise ReplyFormatError('Voice reply header is too long. Retry the reply.')
    try:key,end=decoder.raw_decode(value,pos)
    except json.JSONDecodeError:break
    if not isinstance(key,str):break
    pos=end
    while pos<len(value) and value[pos].isspace():pos+=1
    if pos==len(value) or value[pos]!=':':break
    pos+=1
    while pos<len(value) and value[pos].isspace():pos+=1
    if key=='text':
     if pos<len(value) and value[pos]=='"':candidate=string_prefix(value[pos:])
     break
    try:_,pos=decoder.raw_decode(value,pos)
    except json.JSONDecodeError:break
  # Never publish an unpaired UTF-16 surrogate to SQLite or an event stream.
  invalid=next((i for i,c in enumerate(candidate) if 0xD800<=ord(c)<=0xDFFF),None)
  if invalid is not None:candidate=candidate[:invalid]
  if not candidate.startswith(self.text):
   if not candidate:return ''
   raise ReplyFormatError('The model changed its streamed reply. Retry the reply.')
  emitted=candidate[len(self.text):];self.text=candidate;return emitted
 def finish(self,*,require_complete=True):
  value=unfence(self.raw,True)
  if self.structured:
   try:envelope=json.loads(value,object_pairs_hook=pairs)
   except (ValueError,TypeError) as exc:raise ReplyFormatError('The model returned an invalid voice reply. Retry the reply.') from exc
   if not isinstance(envelope,dict) or not isinstance(envelope.get('text'),str):raise ReplyFormatError('The model returned no spoken text. Retry the reply.')
   if envelope['text']!=self.text:raise ReplyFormatError('The model returned inconsistent spoken text. Retry the reply.')
   delivery=envelope.get('delivery')
   if isinstance(delivery,dict) and set(delivery)=={'tone'} and delivery.get('tone') in TONES:self.delivery['tone']=delivery['tone']
   else:self.fallback='invalid_delivery'
  else:self.fallback='plain_text_response'
  if (self.structured or require_complete) and not complete_utterance(self.text):raise ReplyFormatError('The model returned an incomplete spoken reply. Retry the reply.')
  if any(0xD800<=ord(c)<=0xDFFF for c in self.text):raise ReplyFormatError('The model returned invalid Unicode. Retry the reply.')
  return {**self.delivery,'fallback_reason':self.fallback}
