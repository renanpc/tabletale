"""Synthetic native HTTP responses for isolated browser tests, never live apps."""
import json
import httpx
from rpg_platform.model_providers.credentials import Credentials

HOSTS={'openai':'api.openai.com','anthropic':'api.anthropic.com','ollama':'ollama.com'}
MODELS={'openai':'gpt-4.1-mini','anthropic':'claude-fixture','ollama':'fixture-hosted'}
KEY='SYNTHETIC_BROWSER_PROVIDER_KEY'


class MemoryVault:
    def __init__(self):self.values={}
    def get(self,key):return self.values.get(key)
    def set(self,key,value):self.values[key]=value
    def delete(self,key):self.values.pop(key,None)


def credentials(root):return Credentials(root,MemoryVault(),{})


def respond(provider,request,calls,fail=False,quota=False):
    if request.url.host=='127.0.0.1':return httpx.Response(503) # Offline unselected LM Studio.
    assert request.url.host==HOSTS[provider] and request.url.scheme=='https'
    assert request.headers['authorization']=='Bearer '+KEY
    if request.method=='GET' and request.url.path=='/api/balance':return httpx.Response(200,json={'included':{'balance_usd':1},'purchased':{'balance_usd':0}})
    if request.method=='GET' and request.url.path.startswith('/v1/models/'):return httpx.Response(200,json={'id':MODELS[provider]})
    if request.method=='GET':return httpx.Response(200,json={'models':[{'name':MODELS[provider],'capabilities':['completion']}]} if provider=='ollama' else {'data':[{'id':MODELS[provider]}],'has_more':False})
    payload=json.loads(request.content)
    assert all(value not in str(payload) for value in ('FORBIDDEN_PLAYER_','FORBIDDEN_CHARACTER_','/no_think',KEY))
    assert payload['model']==MODELS[provider];calls.append(payload)
    if quota:return httpx.Response(402,json={'error':{'code':'insufficient_quota','message':'Synthetic exhausted account'}})
    if fail:return httpx.Response(429,json={'error':{'code':'rate_limit_exceeded','message':'Synthetic provider limit'}},headers={'retry-after':'1'})
    text='I need trustworthy escorts to bring the wagon safely to Phandalin. The agreed payment is ten gold pieces per adventurer.'
    if provider=='ollama':return httpx.Response(200,text=json.dumps({'model':MODELS[provider],'message':{'role':'assistant','content':text},'done':True,'done_reason':'stop','eval_count':24})+'\n')
    if provider=='openai':
        assert payload['store'] is False
        events=[{'type':'response.output_text.delta','output_index':0,'content_index':0,'delta':text},{'type':'response.completed','response':{'id':'response_fixture','model':MODELS[provider],'status':'completed','output':[{'type':'message','role':'assistant','content':[{'type':'output_text','text':text}]}],'usage':{'output_tokens':24}}}]
    else:
        assert request.headers['anthropic-version']=='2026-10-21'
        events=[{'type':'message_start','message':{'id':'message_fixture','model':MODELS[provider],'role':'assistant','content':[]}},
                {'type':'content_block_start','index':0,'content_block':{'type':'text','text':''}},
                {'type':'content_block_delta','index':0,'delta':{'type':'text_delta','text':text}},
                {'type':'content_block_stop','index':0},{'type':'message_delta','delta':{'stop_reason':'end_turn'},'usage':{'output_tokens':24}},{'type':'message_stop'}]
    return httpx.Response(200,text=''.join('event: '+e['type']+'\ndata: '+json.dumps(e)+'\n\n' for e in events))
