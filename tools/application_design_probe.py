"""Loopback-only isolated browser fixture; never included in the live API."""
import sys,asyncio,json
from uuid import uuid5
from pathlib import Path
import httpx,numpy as np,soundfile as sf,uvicorn
from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.speaker_catalog import model_identity,MODELS
root=Path(sys.argv[1]).resolve();port=int(sys.argv[2])
class Speaker:
    state='ready';detail='Deterministic UI fixture; no acoustic accuracy claim';metadata={};index=0
    embed_calls=0;diarize_calls=0
    def __init__(self,model='resnet34'):self.model=model
    async def prepare(self):pass
    async def stop(self):pass
    multi=False
    async def embed(self,path,min_voiced_seconds=1.5,*,start_sample=None,end_sample=None):
        self.embed_calls+=1
        if self.index<0:raise RuntimeError('Fixture speaker engine unavailable; manual choice required')
        vector=[0.]*MODELS[self.model]['dimension'];vector[1 if self.multi and start_sample is not None and start_sample>=sf.info(path).frames//2 else self.index]=1.
        return {'eligible':True,'embedding':vector,'windows':[vector]*3,'quality':{'duration_seconds':9.,'voiced_seconds':8.},'metadata':{'model_id':model_identity(self.model),'provider':'cpu','dimension':MODELS[self.model]['dimension']}}
    async def diarize(self,path):
        self.diarize_calls+=1
        count=sf.info(path).frames;half=count//2
        spans=[{'start_sample':0,'end_sample':half,'speaker':0,'state':'clean'},{'start_sample':half,'end_sample':count,'speaker':1,'state':'clean'}] if self.multi else [{'start_sample':0,'end_sample':count,'speaker':0,'state':'clean'}]
        return {'sample_rate':16000,'sample_count':count,'segments':spans,'overlap_spans':[]}
class Transcriber:
    state='ready';detail='Deterministic UI transcription';metadata={}
    async def prepare(self,language='en'):pass
    async def stop(self):pass
    async def transcribe(self,path,language='en'):return 'What is the job?'
    async def transcribe_reference(self,path,language,sha256):return 'Bom dia, aventureiros.'
    async def transcribe_detailed(self,path,language='en'):
        count=sf.info(path).frames
        if '--short-answer-fixture' in sys.argv:
            words=[{'word_id':i,'text':text,'start_sample':a,'end_sample':b,'timing':timing,'probability':.99} for i,(text,a,b,timing) in enumerate([('Yes,',0,4000,'word'),(' I',6400,6400,'uncertain'),(' agree.',6400,12000,'word')])]
            return {'text':'Yes, I agree.','words':words,'sample_rate':16000,'sample_count':count,'alignment_complete':True,'segments':[]}

        phrases=['What do you pay?','Where does the wagon go?'] if speaker.multi else ['What is the job?']
        words=[]
        for index,phrase in enumerate(phrases):
            tokens=phrase.split();a=index*count//len(phrases);span=count//len(phrases)
            for i,word in enumerate(tokens):words.append({'word_id':len(words),'text':(' ' if words else '')+word,'start_sample':a+(i+1)*span//(len(tokens)+2),'end_sample':a+(i+2)*span//(len(tokens)+2),'timing':'word','probability':.99})
        return {'text':' '.join(phrases),'words':words,'sample_rate':16000,'sample_count':count,'alignment_complete':True,'segments':[]}
class Language:
    async def stream(self,config,history,text):
        assert 'FORBIDDEN_PLAYER_' not in str(config)+str(history)
        assert 'FORBIDDEN_CHARACTER_' not in str(config)+str(history)
        answer='I need trustworthy escorts to bring the wagon safely to Phandalin. The agreed payment is ten gold pieces per adventurer.'
        if '--expression-fixture' in sys.argv and config.get('voice_expression',{}).get('enabled'):
            answer=json.dumps({'delivery':{'tone':'warm'},'text':answer})
        yield answer
class Speech:
    state='ready';detail='Deterministic local audio';metadata={}
    def __init__(self):self.stream_gate=None;self.cancelled=set()
    async def prepare(self,language='en'):self.state='ready';self.detail='Fixture local audio ready'
    async def stop(self):pass
    async def synthesize(self,snapshot,progress):
        await progress('synthesizing');target=root/'assets/generated-audio'/(str(snapshot.job_id)+'.wav');target.parent.mkdir(parents=True,exist_ok=True)
        sf.write(target,np.sin(np.arange(24000*12)*.05)*.08,24000)
        return {'artifact':target.relative_to(root).as_posix(),'metadata':{'duration_seconds':12.,'reference_sha256':snapshot.reference_sha256}}
    async def cancel_job(self,job_id):
        self.cancelled.add(job_id)
        if self.stream_gate:self.stream_gate.set()
    async def synthesize_stream(self,snapshot,progress,on_piece):
        await progress('synthesizing')
        for index in range(2):
            if str(snapshot.job_id) in self.cancelled:return {'cancelled':True}
            child=uuid5(snapshot.job_id,'piece:'+str(index));path=root/'assets/generated-audio'/(str(child)+'.wav');path.parent.mkdir(parents=True,exist_ok=True)
            sf.write(path,np.sin(np.arange(index*24000,(index+1)*24000)*.05)*.08,24000)
            await on_piece({'job_id':str(snapshot.job_id),'piece_id':str(child),'index':index,'final':index==1,'artifact':path.relative_to(root).as_posix(),'metadata':{'engine':'qwen3','duration_seconds':1}})
            if index==0 and self.stream_gate:await self.stream_gate.wait()
        target=root/'assets/generated-audio'/(str(snapshot.job_id)+'.wav');sf.write(target,np.sin(np.arange(48000)*.05)*.08,24000)
        return {'artifact':target.relative_to(root).as_posix(),'metadata':{'engine':'qwen3','duration_seconds':2}}
speaker=Speaker()
speech=Speech()
ollama_router='--ollama-router' in sys.argv
llama_router='--llama-router' in sys.argv
basalt_router='--basalt-router' in sys.argv
cloud_provider=next((p for p in ('openai','anthropic','ollama') if '--cloud-'+p in sys.argv),None)
provider_router='--provider-router' in sys.argv or ollama_router or llama_router or basalt_router or cloud_provider is not None;model_calls=[];model_quota=False
model_failure=False
def model_transport(request):
    if not provider_router:return httpx.Response(200,json={'models':[]})
    if cloud_provider:
        from .cloud_model_fixtures import respond
        return respond(cloud_provider,request,model_calls,model_failure,quota=model_quota)
    if ollama_router:
        assert request.url.host=='127.0.0.1'
        if request.url.port==1234:return httpx.Response(503) # Unselected LM Studio offline.
        assert request.url.port==11434
        tag={'name':'fixture-npc:latest','size':1024,'digest':'a'*64,'details':{'format':'gguf'}}
        if request.url.path in {'/api/tags','/api/ps'}:return httpx.Response(200,json={'models':[tag]})
        if request.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['completion'],'model_info':{'fixture.context_length':32768}})
        assert request.url.path=='/api/chat';payload=json.loads(request.content);assert '/no_think' not in str(payload);assert 'FORBIDDEN_PLAYER_' not in str(payload) and 'FORBIDDEN_CHARACTER_' not in str(payload);model_calls.append(payload)
        answer='I need trustworthy escorts to bring the wagon safely to Phandalin. The agreed payment is ten gold pieces per adventurer.'
        return httpx.Response(200,text=json.dumps({'model':'fixture-npc:latest','message':{'role':'assistant','content':answer},'done':True,'done_reason':'stop','eval_count':24,'load_duration':1000000})+'\n')
    assert request.url.host=='127.0.0.1' and request.url.port==(8080 if llama_router or basalt_router else 1234)
    if request.method=='GET':
        if basalt_router:return httpx.Response(200,json={'status':'ok','service':'basalt','model':'fixture-basalt','loaded':True,'loading':False} if request.url.path=='/health' else {'data':[{'id':'fixture-basalt','status':{'value':'loaded'},'architecture':{'output_modalities':['text']}}]})
        if llama_router:return httpx.Response(200,json={'status':'ok'} if request.url.path=='/health' else {'data':[{'id':'fixture-llama','meta':{}}]})
        return httpx.Response(200,json={'models':[{'type':'llm','loaded_instances':[{'id':Settings().lm_studio_model}]}]})
    assert request.url.path=='/v1/chat/completions'
    payload=json.loads(request.content)
    if basalt_router:assert payload['model']=='fixture-basalt' and payload['enable_thinking'] is False and payload['reasoning_effort']=='none' and '/no_think' not in str(payload)
    assert 'FORBIDDEN_PLAYER_' not in str(payload) and 'FORBIDDEN_CHARACTER_' not in str(payload);model_calls.append(payload)
    answer='I need trustworthy escorts to bring the wagon safely to Phandalin. The agreed payment is ten gold pieces per adventurer.'
    return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':answer},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
from .cloud_model_fixtures import credentials
app=create_app(Settings(data_dir=root,settings_path=root/'settings.toml',frontend_dir=root/'frontend',port=port),speaker_engine=speaker,transcriber=Transcriber(),language_engine=None if provider_router else Language(),speech_engine=speech,transport=httpx.MockTransport(model_transport),model_credentials=credentials(root) if cloud_provider else None)
if '--speaker-model-switch' in sys.argv:
    import rpg_platform.speaker_switch as switching
    switching.ProcessSpeakerEngine=lambda cfg:Speaker(cfg.speaker_model)
    from rpg_platform.speakers import SpeakerService
    SpeakerService.model_choices=lambda self:[{'key':key,'label':switching.LABELS[key],'installed':True} for key in MODELS]
if '--short-answer-fixture' in sys.argv:
    import sqlite3,math
    from rpg_platform.short_answers import BUCKETS
    original_embed=Speaker.embed
    def short_vector(index):
        value=[0.]*256;value[index]=.75;value[2]=math.sqrt(1-.75**2);return value
    async def short_embed(self,path,min_voiced_seconds=1.5,*,start_sample=None,end_sample=None):
        if 'input-audio' not in path.parts:return await original_embed(self,path,min_voiced_seconds,start_sample=start_sample,end_sample=end_sample)
        self.embed_calls+=1
        return {'eligible':min_voiced_seconds<=.77,'embedding':short_vector(self.index),'windows':[],'quality':{'duration_seconds':sf.info(path).duration,'voiced_seconds':.77,'segments':[{'start':0,'end':12320}]},'metadata':{'model_id':model_identity('resnet34'),'provider':'cpu','dimension':256}}
    async def short_references(self,path):
        with sqlite3.connect(root/'platform.sqlite3') as db:row=db.execute('SELECT embedding_json FROM speaker_enrollments WHERE normalized_path=?',(path.relative_to(root).as_posix(),)).fetchone()
        index=json.loads(row[0]).index(1.)
        return {'eligible':True,'references':{k:[short_vector(index)]*5 for k in BUCKETS},'quality':{'voiced_seconds':8},'metadata':{'model_id':model_identity('resnet34')}}
    Speaker.embed=short_embed;Speaker.short_references=short_references
@app.post('/fixture/model-failure/{enabled}')
async def fail_model(enabled:int):
    global model_failure
    assert enabled in (0,1);model_failure=bool(enabled);return {'failure':model_failure}
@app.post('/fixture/use-cloud')
async def use_cloud():
    assert cloud_provider
    from .cloud_model_fixtures import MODELS,KEY
    from rpg_platform.model_providers.settings import ConnectionCreate,SelectionSave
    connection=app.state.models.create(ConnectionCreate(provider=cloud_provider,mode='cloud',name='Synthetic cloud fixture',enabled=True))
    connection=app.state.models.change_key(connection['id'],connection['version'],KEY)
    app.state.models.availability.record_test({'connection_id':connection['id'],'connection_revision_id':connection['active_revision_id'],'provider':cloud_provider,'mode':'cloud','endpoint':connection['endpoint'],'model':MODELS[cloud_provider]})
    current=app.state.models.selection('application');app.state.models.save_selection('application',None,SelectionSave(expected_version=current['version'],connection_id=connection['id'],model=MODELS[cloud_provider]))
    app.state.readiness.refresh();return {'provider':cloud_provider,'mode':'cloud'}

@app.post('/fixture/model-quota/{enabled:int}')
async def model_quota_state(enabled:int):
    global model_quota
    assert cloud_provider and enabled in (0,1);model_quota=bool(enabled);return {'quota':model_quota}
@app.post('/fixture/use-ollama')
async def use_ollama():
    assert ollama_router
    from rpg_platform.model_providers.settings import ConnectionCreate,SelectionSave
    connection=app.state.models.create(ConnectionCreate(provider='ollama',mode='local',name='Fixture Ollama',enabled=True))
    current=app.state.models.selection('application');app.state.models.save_selection('application',None,SelectionSave(expected_version=current['version'],connection_id=connection['id'],model='fixture-npc:latest'))
    app.state.readiness.refresh();return {'provider':'ollama'}
@app.post('/fixture/stream/{action}')
async def stream_control(action:str):
    assert action in {'block','release'}
    if action=='block':
        from dataclasses import replace
        app.state.coordinator.settings=replace(app.state.coordinator.settings,qwen_streaming=True)
        speech.stream_gate=asyncio.Event()
    elif speech.stream_gate:speech.stream_gate.set()
    return {'state':action}
@app.get('/fixture')
def identify():return {'root':str(root),'synthetic_only':True,'provider_router':provider_router}
@app.get('/fixture/model-calls')
def model_requests():return {'count':len(model_calls),'provider_router':provider_router,'provider':cloud_provider or ('ollama' if ollama_router else 'llama_cpp' if llama_router else 'basalt' if basalt_router else 'lm_studio'),'mode':'cloud' if cloud_provider else 'local'}
@app.get('/fixture/recognition-calls')
def recognition_calls():return {'embed':speaker.embed_calls,'diarize':speaker.diarize_calls}
@app.post('/fixture/vector/{index}')
def vector(index:int):
    assert -1<=index<=2;speaker.index=index;return {'index':index}
@app.post('/fixture/multi/{enabled}')
def multi(enabled:int):
    assert enabled in (0,1);speaker.multi=bool(enabled);return {'multi':speaker.multi}

@app.post('/fixture/use-llama')
async def use_llama():
    assert llama_router
    from rpg_platform.model_providers.settings import ConnectionCreate,SelectionSave
    connection=app.state.models.create(ConnectionCreate(provider='llama_cpp',mode='local',name='Synthetic llama.cpp',enabled=True))
    choice=app.state.models.selection('application')
    app.state.models.save_selection('application',None,SelectionSave(expected_version=choice['version'],connection_id=connection['id'],model='fixture-llama'))
    return {'configured':True}
@app.post('/fixture/use-basalt')
async def use_basalt():
    assert basalt_router
    from rpg_platform.model_providers.settings import ConnectionCreate,SelectionSave
    connection=app.state.models.create(ConnectionCreate(provider='basalt',mode='local',name='Synthetic Basalt',enabled=True))
    choice=app.state.models.selection('application')
    app.state.models.save_selection('application',None,SelectionSave(expected_version=choice['version'],connection_id=connection['id'],model='fixture-basalt'))
    return {'configured':True}
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=port,log_level='warning')
