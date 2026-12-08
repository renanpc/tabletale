"""Local-engine smoke with generated voices; never a player-accuracy benchmark."""
import asyncio,io,json,re,tempfile,time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
import httpx,numpy as np,soundfile as sf
from scipy.signal import resample_poly
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import Settings,ROOT
from rpg_platform.separation import SeparationEngine
from rpg_platform.speaker_engine import ProcessSpeakerEngine
from rpg_platform.turn_engines import LocalTranscriber

def checked(response):response.raise_for_status();return response.json()

async def analyze(settings,items,folder):
    separator=SeparationEngine(settings);asr=LocalTranscriber(settings);speaker=ProcessSpeakerEngine(settings);results=[]
    try:
        for language,waves,texts in items:
            a,b=waves;count=max(len(a),len(b));mixture=np.zeros(count,dtype=np.float32)
            for samples in waves:mixture[:len(samples)]+=samples/(max(float(np.sqrt(np.mean(samples**2))),.0001))*0.07
            mixture/=max(1.,float(np.max(np.abs(mixture))));rid=str(uuid4());path=settings.data_dir/'assets/input-audio'/(rid+'.normalized.wav');path.parent.mkdir(parents=True,exist_ok=True);sf.write(path,mixture,16000,subtype='PCM_16')
            started=time.perf_counter();separated=await separator.separate(path,0,len(mixture),str(uuid4()));elapsed=time.perf_counter()-started;transcripts=[]
            for track in separated['tracks']:
                result=await asr.transcribe_detailed(settings.data_dir/track['normalized_path'],language);assert result.get('words') and result['text'].strip();transcripts.append(result['text'])
            alternate=np.concatenate([a,np.zeros(8000,dtype=np.float32),b]);turn_path=path.with_name(str(uuid4())+'.normalized.wav');sf.write(turn_path,alternate,16000,subtype='PCM_16');diarization=await speaker.diarize(turn_path)
            overlap_diarization=await speaker.diarize(path)
            normalize=lambda text:re.findall(r'\w+',text.casefold())
            exact=sorted(map(normalize,texts))==sorted(map(normalize,transcripts))
            result={'language':language,'expected_phrases':texts,'separated_transcripts':transcripts,'verbatim_phrase_recovery':exact,'separation_wall_seconds':round(elapsed,3),'audio_seconds':len(mixture)/16000,'metadata':separated['metadata'],'alternating_diarization':diarization,'overlap_diarization':overlap_diarization}
            results.append(result);print('REAL_MULTI_SPEAKER_LOCAL',language,json.dumps(transcripts,ensure_ascii=True),flush=True)
    finally:await separator.stop();await asr.stop();await speaker.stop()
    return results

def main():
    folder=Path(tempfile.mkdtemp(prefix='multi-speaker-local-',dir=ROOT/'work'));settings=replace(Settings.load(),data_dir=folder/'data',transcription_device='cpu');items=[]
    phrases={'pt-BR':['Quanto é o pagamento pelo serviço?','Para onde precisamos levar a carroça?'],'en':['How much will you pay for the job?','Where do we need to take the wagon?']}
    voices={'pt-BR':['pm_santa','pf_dora'],'en':['am_michael','af_heart']}
    with TestClient(create_app(settings,transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))) as client:
        campaign=checked(client.post('/api/campaigns',json={'name':'Isolated multi-speaker engine check','language':'pt-BR'}));npc=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Engine check'}))
        for language in ['pt-BR','en']:
            if campaign['language']!=language:campaign=checked(client.put(f"/api/campaigns/{campaign['id']}",json={'expected_version':campaign['version'],'name':campaign['name'],'language':language}))
            setup=checked(client.get(f"/api/characters/{npc['id']}/voice-settings"));waves=[]
            for index,text in enumerate(phrases[language]):
                job=checked(client.post(f"/api/characters/{npc['id']}/voice-draft-preview",json={'expected_character_version':setup['expected_character_version'],'expected_voice_revision_id':setup['expected_voice_revision_id'],'engine':'kokoro','source':'builtin','builtin_voice':voices[language][index],'text':text}));client.portal.call(client.app.state.speech.queue.join);job=checked(client.get(f"/api/speech/jobs/{job['id']}"));assert job['state']=='completed',job
                audio=client.get(job['audio_url']);audio.raise_for_status();samples,rate=sf.read(io.BytesIO(audio.content),dtype='float32');waves.append(resample_poly(samples,16000,rate))
            items.append((language,waves,phrases[language]))
    results=asyncio.run(analyze(settings,items,folder));report={'runtime_passed':True,'real_room_accuracy_established':False,'folder':str(folder),'provenance':'Generated Kokoro male/female voices, never enrolled as physical players. Transcription/diarization smoke only; not real-room accuracy or listening approval. Review phrase recovery separately from runtime success.','results':results}
    (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');(ROOT/'work/multi-speaker-local-current.txt').write_text(str(folder),encoding='utf-8');print('MULTI_SPEAKER_LOCAL_RUNTIME_CHECKED',folder,flush=True)
if __name__=='__main__':main()
