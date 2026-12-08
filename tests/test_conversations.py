import asyncio
import io
import json
from uuid import uuid4
import httpx
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.turn_engines import LocalLanguageModel

def uid(): return str(uuid4())

class Language:
    def __init__(self): self.calls=[]; self.gate=None; self.started=None; self.failure=None
    async def stream(self,config,history,text):
        self.calls.append((config,history,text))
        if self.started: self.started.set()
        if self.gate: await self.gate.wait()
        if self.failure: raise RuntimeError(self.failure)
        yield "Aye. "; yield config["profile"][:35]

class Transcriber:
    state="unavailable"; detail="Not loaded"
    def __init__(self): self.gate=None; self.started=None; self.active=0; self.maximum=0; self.languages=[]
    async def transcribe(self,path,language='en'):
        self.languages.append(language)
        self.active+=1;self.maximum=max(self.maximum,self.active)
        try:
            if self.started:self.started.set()
            if self.gate:await self.gate.wait()
            return "First sentence. Second sentence."
        finally:self.active-=1
    async def stop(self): pass

class Speech:
    state="unavailable";detail="Not loaded";metadata={}
    def __init__(self,root): self.root=root;self.gate=None;self.started=None;self.calls=[];self.active=0;self.maximum=0
    async def prepare(self,language='en'):self.state="ready"
    async def stop(self):pass
    async def synthesize(self,snapshot,progress):
        self.calls.append(snapshot);self.active+=1;self.maximum=max(self.maximum,self.active)
        try:
            if self.started:self.started.set()
            if self.gate:await self.gate.wait()
            await progress("synthesizing")
            dest=self.root/"assets/generated-audio"/f"{snapshot.job_id}.wav";dest.parent.mkdir(parents=True,exist_ok=True)
            sf.write(dest,np.sin(np.arange(24000)*.05)*.1,24000)
            return {"artifact":dest.relative_to(self.root).as_posix(),"metadata":{"duration_seconds":1,"reference_sha256":snapshot.reference_sha256}}
        finally:self.active-=1

@pytest.fixture
def ctx(tmp_path):
    language,transcriber,speech=Language(),Transcriber(),Speech(tmp_path)
    settings=Settings(data_dir=tmp_path,speech_queue_limit=2)
    app=create_app(settings,language_engine=language,transcriber=transcriber,speech_engine=speech,transport=httpx.MockTransport(lambda req:httpx.Response(200,json={"models":[]})))
    with TestClient(app) as client:
        campaign=client.post('/api/campaigns',json={"name":"Campaign"}).json()
        chars=[client.post(f"/api/campaigns/{campaign['id']}/characters",json={"name":n,"template_id":"blank"}).json() for n in ['Gundren','Sildar','Innkeeper']]
        convs=[client.post(f"/api/characters/{c['id']}/conversations",json={"title":c['name']+' scene'}).json() for c in chars]
        yield client,app,chars,convs,language,transcriber,speech

def activate(ctx,index=0,client_id=None,sequence=1,command=None):
    client,_,chars,convs,*_=ctx
    response=client.post('/api/coordinator/activate',json={"client_id":client_id or uid(),"command_id":command or uid(),"selection_sequence":sequence,"character_id":chars[index]['id'],"conversation_id":convs[index]['id']})
    assert response.status_code==200,response.text
    return response.json()

def submit(ctx,active,text="Describe your intentions.",command=None):
    response=ctx[0].post(f"/api/activations/{active['id']}/turns",json={"client_id":active['client_id'],"command_id":command or uid(),"text":text})
    assert response.status_code==202,response.text
    return response.json()

def drain(ctx):ctx[0].portal.call(ctx[1].state.coordinator.queue.join)

def assign_voice(ctx,index=0):
    client,_,chars,*_=ctx;char=chars[index]
    out=io.BytesIO();sf.write(out,np.sin(np.arange(24000*10)*.05)*.1,24000,format='WAV')
    asset=client.post(f"/api/campaigns/{char['campaign_id']}/voice-assets",content=out.getvalue()).json()
    preset=client.post(f"/api/campaigns/{char['campaign_id']}/voice-presets",json={"name":char['name']+' voice',"asset_id":asset['id']}).json()
    chars[index]=client.put(f"/api/characters/{char['id']}/voice",json={"expected_version":char['version'],"preset_id":preset['id']}).json()
    return preset

def test_three_histories_silent_activation_revisions_and_reconnect(ctx):
    client,app,chars,convs,language,*_=ctx;owner=uid()
    for i in range(3):
        active=activate(ctx,i,owner,i+1)
        assert active['state']=='ready' and active['config']['profile_revision_id']==chars[i]['profile_revision_id']
        submit(ctx,active,f"Scene unique to {i}.");drain(ctx)
        assert len(client.get(f"/api/conversations/{convs[i]['id']}/turns").json())==1
    active=activate(ctx,0,owner,4)
    state=client.get(f'/api/coordinator/state?client_id={owner}').json()
    assert state['activation']['id']==active['id'] and len(state['turns'])==1
    assert state['turns'][0]['user_text']=='Scene unique to 0.'
    assert len(language.calls)==3 # activation never generates dialogue
    sequences=[e['sequence'] for e in state['events']]
    assert sequences==sorted(set(sequences))
    assert client.get(f'/api/coordinator/state?client_id={uid()}').json()['activation'] is None

def test_out_of_order_duplicate_and_failed_activation_disable_old_scope(ctx):
    client,app,chars,convs,*_=ctx;owner=uid();command=uid()
    first=activate(ctx,0,owner,8,command)
    assert activate(ctx,0,owner,8,command)['id']==first['id']
    stale=client.post('/api/coordinator/activate',json={"client_id":owner,"command_id":uid(),"selection_sequence":7,"character_id":chars[1]['id'],"conversation_id":convs[1]['id']})
    assert stale.status_code==409
    bad=client.post('/api/coordinator/activate',json={"client_id":owner,"command_id":uid(),"selection_sequence":9,"character_id":chars[1]['id'],"conversation_id":convs[0]['id']}).json()
    assert bad['state']=='failed' and 'belonging' in bad['error']
    assert not app.state.conversations.is_current(first['id'])
    assert client.post(f"/api/activations/{first['id']}/turns",json={"client_id":owner,"command_id":uid(),"text":"Late input"}).status_code==409
    assert activate(ctx,2,owner,10)['state']=='ready'

def test_idempotent_turn_retry_after_lost_response_and_switch(ctx):
    client,_,_,convs,*_=ctx;owner=uid();command=uid();first=activate(ctx,0,owner)
    turn=submit(ctx,first,command=command);drain(ctx)
    assert submit(ctx,first,command=command)['id']==turn['id']
    activate(ctx,1,owner,2)
    assert submit(ctx,first,command=command)['id']==turn['id']
    response=client.post(f"/api/activations/{first['id']}/turns",json={"client_id":owner,"command_id":command,"text":"Different"})
    assert response.status_code==409
    assert len(client.get(f"/api/conversations/{convs[0]['id']}/turns").json())==1

def test_switch_during_language_discards_late_text(ctx):
    client,app,_,convs,language,*_=ctx;owner=uid()
    async def gate():language.gate=asyncio.Event();language.started=asyncio.Event()
    client.portal.call(gate)
    first=activate(ctx,0,owner);turn=submit(ctx,first)
    client.portal.call(language.started.wait)
    next_active=activate(ctx,1,owner,2)
    client.portal.call(language.gate.set);drain(ctx)
    old=app.state.conversations.turn(turn['id'])
    assert old['state']=='obsolete' and not old['assistant_text']
    submit(ctx,next_active);drain(ctx)
    assert len(client.get(f"/api/conversations/{convs[1]['id']}/turns").json())==1

def test_switch_during_transcription_retains_worker_occupancy_and_full_utterance(ctx):
    client,app,_,_,language,transcriber,_=ctx;owner=uid()
    async def gate():transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
    client.portal.call(gate);first=activate(ctx,0,owner)
    result=client.post(f"/api/activations/{first['id']}/audio-turns?client_id={owner}&command_id={uid()}",content=b'recording')
    assert result.status_code==202
    client.portal.call(transcriber.started.wait);second=activate(ctx,1,owner,2)
    assert transcriber.active==1 and app.state.coordinator.status()['phase']=='transcribing'
    submit(ctx,second);client.portal.call(transcriber.gate.set);drain(ctx)
    assert len(language.calls)==1 and transcriber.maximum==1
    third=activate(ctx,2,owner,3)
    assert client.post(f"/api/activations/{third['id']}/audio-turns?client_id={owner}&command_id={uid()}",content=b'recording').status_code==202
    drain(ctx);assert language.calls[-1][2]=='First sentence. Second sentence.'

def test_synthesis_switch_keeps_gpu_slot_rejects_old_audio_and_records_partial_playback(ctx):
    client,app,_,_,_,_,speech=ctx;owner=uid();assign_voice(ctx,0);assign_voice(ctx,1)
    async def gate():speech.gate=asyncio.Event();speech.started=asyncio.Event()
    client.portal.call(gate);first=activate(ctx,0,owner);turn=submit(ctx,first)
    client.portal.call(speech.started.wait);second=activate(ctx,1,owner,2)
    assert speech.active==1 and app.state.speech.running
    new=submit(ctx,second);client.portal.call(speech.gate.set);drain(ctx)
    assert speech.maximum==1
    assert app.state.conversations.turn(turn['id'])['audio'] is None
    current=app.state.conversations.turn(new['id'])
    assert current['audio']['activation_id']==second['id']
    clip=client.post(f"/api/activations/{second['id']}/turns/{new['id']}/replay",json={"client_id":owner}).json()
    assert client.get(clip['audio_url']).status_code==200
    body={"client_id":owner,"chunk_id":clip['chunk_id'],"seconds":.4,"complete":True}
    assert client.post(f"/api/activations/{second['id']}/turns/{new['id']}/playback",json=body).status_code==200
    assert not app.state.conversations.turn(new['id'])['playback_complete']
    activate(ctx,2,owner,3)
    assert client.get(clip['audio_url']).status_code==409

def test_draft_archive_revision_pinning_and_late_cleanup(ctx):
    client,app,chars,convs,*_=ctx;owner=uid();first=activate(ctx,0,owner)
    client.put(f"/api/activations/{first['id']}/draft",json={"client_id":owner,"text":"Saved scene"})
    char=chars[0];body={k:char[k] for k in ['name','description','tags','favorite','draft_profile','response_overrides']};body.update(expected_version=char['version'],draft_profile='A newly published profile')
    published=client.post(f"/api/characters/{char['id']}/publish",json=body).json()
    turn=submit(ctx,first);drain(ctx)
    assert turn['config']['profile_revision_id']==char['profile_revision_id']
    resumed=activate(ctx,0,owner,2)
    assert resumed['config']['profile_revision_id']==published['profile_revision_id']
    client.post(f"/api/activations/{first['id']}/deactivate",json={"client_id":owner,"draft":"Stale cleanup"})
    assert app.state.conversations.is_current(resumed['id'])
    assert app.state.conversations.list(char['id'])[0]['draft']!='Stale cleanup'
    response=client.put(f"/api/conversations/{convs[0]['id']}",json={"title":"Archived","archived":True,"expected_version":1})
    assert response.status_code==200 and not app.state.conversations.is_current(resumed['id'])
    assert activate(ctx,0,owner,3)['state']=='failed'

def test_active_speech_evicts_and_precedes_queued_previews(ctx):
    client,app,chars,_,_,_,speech=ctx;owner=uid();voice=assign_voice(ctx)
    async def gate():speech.gate=asyncio.Event();speech.started=asyncio.Event()
    client.portal.call(gate)
    body={"expected_character_version":chars[0]['version'],"voice_revision_id":voice['revision_id']}
    endpoint=f"/api/characters/{chars[0]['id']}/voice-preview"
    assert client.post(endpoint,json=body).status_code==202
    client.portal.call(speech.started.wait)
    queued=[client.post(endpoint,json=body).json() for _ in range(2)]
    assert client.post(endpoint,json=body).status_code==429
    active=activate(ctx,0,owner);turn=submit(ctx,active)
    async def wait_queued():
        for _ in range(200):
            if app.state.conversations.turn(turn['id'])['speech_job_id']:return
            await asyncio.sleep(.005)
        raise AssertionError('Active speech was not queued')
    client.portal.call(wait_queued)
    assert sum(app.state.voice_store.job(j['id'])['state']=='cancelled' for j in queued)==1
    client.portal.call(speech.gate.set);drain(ctx);client.portal.call(app.state.speech.queue.join)
    assert speech.calls[1].context is not None
    assert speech.maximum==1

def test_missing_voice_reference_failed_switch_is_recoverable(ctx):
    client,app,chars,_,*_=ctx;owner=uid();voice=assign_voice(ctx,1);first=activate(ctx,0,owner)
    asset=app.state.voice_assets.get(voice['asset_id'],public=False)
    app.state.voice_assets.path(asset['normalized_path']).unlink()
    failed=activate(ctx,1,owner,2)
    assert failed['state']=='failed' and 'missing' in failed['error']
    assert not app.state.conversations.is_current(first['id'])
    assert activate(ctx,2,owner,3)['state']=='ready'

def test_rapid_concurrent_out_of_order_requests_settle_on_highest_intent(ctx):
    from concurrent.futures import ThreadPoolExecutor
    client,app,chars,convs,*_=ctx;owner=uid()
    def select(sequence):
        index=sequence%3
        return client.post('/api/coordinator/activate',json={"client_id":owner,"command_id":uid(),"selection_sequence":sequence,"character_id":chars[index]['id'],"conversation_id":convs[index]['id']}).status_code
    with ThreadPoolExecutor(max_workers=6) as pool: responses=list(pool.map(select,[5,2,9,4,11,1,8,3,12,6,10,7]))
    assert all(code in [200,409] for code in responses)
    state=client.get(f'/api/coordinator/state?client_id={owner}').json()
    assert state['selection_sequence']==12 and state['activation']['character_id']==chars[0]['id']
    assert state['activation']['state']=='ready'

def test_external_character_archive_revokes_submission_and_recovered_ack(ctx):
    client,_,chars,_,*_=ctx;owner=uid();active=activate(ctx,0,owner)
    assert client.put(f"/api/characters/{chars[0]['id']}/archive",json={"expected_version":chars[0]['version'],"archived":True}).status_code==200
    assert client.get(f'/api/coordinator/state?client_id={owner}').json()['activation'] is None
    assert client.post(f"/api/activations/{active['id']}/turns",json={"client_id":owner,"command_id":uid(),"text":"Late message"}).status_code==409

@pytest.mark.parametrize('chunks',[
    ['data: {"choices":[{"delta":{"content":"."},"finish_reason":"stop"}]}','data: [DONE]'],
    ['data: {"choices":[{"delta":{"content":"Incomplete"}}]}','data: [DONE]'],
    ['data: {"choices":[{"delta":{"content":"Cut off"},"finish_reason":"length"}]}'],
])
def test_lm_empty_truncated_or_length_stream_is_error(chunks):
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,text='\n\n'.join(chunks)))) as http:
            model=LocalLanguageModel(Settings(),http)
            with pytest.raises(RuntimeError):
                async for _ in model.stream({"profile":"Profile","model":"local","preferences":{"max_words":55,"max_sentences":3,"temperature":.5}},[],"Hello"):pass
    asyncio.run(scenario())
