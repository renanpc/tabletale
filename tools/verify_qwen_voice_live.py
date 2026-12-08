"""Real local Qwen/Whisper verification in a disposable library, never the user's NPC."""
import io,json,sqlite3,tempfile
from dataclasses import replace
from pathlib import Path
from time import perf_counter,sleep
import httpx,numpy as np,soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings

def checked(response):response.raise_for_status();return response.json()

class LanguageFixture:
    async def stream(self,config,history,text):yield 'Vocês parecem capazes. Quanto cobram pelo serviço?'

def main():
    actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix='qwen-voice-live-',dir=ROOT/'work'))
    with sqlite3.connect((actual.data_dir/'platform.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        reference=db.execute('SELECT a.normalized_path FROM characters c JOIN voice_presets p ON p.id=c.voice_preset_id JOIN voice_revisions r ON r.id=p.active_revision_id JOIN voice_assets a ON a.id=r.asset_id WHERE c.name LIKE ? LIMIT 1',('Gundren%',)).fetchone()
        if not reference:reference=db.execute('SELECT normalized_path FROM voice_assets ORDER BY created_at DESC LIMIT 1').fetchone()
    assert reference,'A real existing sample is required for this check.'
    raw=(actual.data_dir/reference[0]).read_bytes();report={'folder':str(folder),'jobs':[]}
    config=replace(actual,data_dir=folder/'data',qwen_streaming=True)
    with TestClient(create_app(config,language_engine=LanguageFixture(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))) as client:
        campaign=checked(client.post('/api/campaigns',json={'name':'Isolated Qwen check','language':'pt-BR'}))
        char=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Gundren test'}))
        asset=checked(client.post(f"/api/campaigns/{campaign['id']}/voice-assets?filename=sample.wav",content=raw))
        start=perf_counter();transcript=checked(client.post(f"/api/characters/{char['id']}/reference-transcript",json={'asset_id':asset['id']}))
        report['local_transcription_seconds']=perf_counter()-start;report['reference_transcript']=transcript['text']
        print('LOCAL_SAMPLE_TRANSCRIBED',round(report['local_transcription_seconds'],3),flush=True)
        body={'expected_character_version':char['version'],'expected_voice_revision_id':None,'source':'recording','engine':'qwen3',
              'asset_id':asset['id'],'reference_text':transcript['text']}
        for index,text in enumerate(['Preciso de escoltas para levar esta carroça em segurança até Phandalin.','Vocês parecem capazes. Quanto cobram pelo serviço?']):
            start=perf_counter();job=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json={**body,'text':text}))
            client.portal.call(client.app.state.speech.queue.join)
            job=checked(client.get(f"/api/speech/jobs/{job['id']}"));elapsed=perf_counter()-start
            assert job['state']=='completed',job
            response=client.get(job['audio_url']);response.raise_for_status();samples,rate=sf.read(io.BytesIO(response.content))
            assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2))>.00001
            assert job['metadata']['engine']=='qwen3' and job['metadata']['language']=='pt-BR' and job['metadata']['reference_used']
            (folder/f'pt-BR-{index}.wav').write_bytes(response.content)
            report['jobs'].append({'seconds':elapsed,'metadata':job['metadata'],'audio_seconds':len(samples)/rate})
            print('QWEN_REAL_PREVIEW_OK',index,round(elapsed,3),'seconds, audio',round(len(samples)/rate,3),flush=True)
        assert report['jobs'][1]['metadata']['conditioning_cache_hit']
        assert checked(client.get(f"/api/characters/{char['id']}"))['voice_revision_id'] is None
        char=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=body));assert char['voice_revision_id']
        setup=checked(client.get(f"/api/characters/{char['id']}/voice-settings"));assert setup['reference_text']==transcript['text'] and setup['engine']=='qwen3'
        from uuid import uuid4
        conversation=checked(client.post(f"/api/characters/{char['id']}/conversations",json={'title':'Qwen audio delivery'}))
        active=checked(client.post('/api/coordinator/activate',json={'client_id':str(uuid4()),'command_id':str(uuid4()),'selection_sequence':1,'character_id':char['id'],'conversation_id':conversation['id']}))
        turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':str(uuid4()),'text':'Qual é o trabalho?'}))
        begin=perf_counter();partial=None
        while perf_counter()-begin<30:
            partial=client.app.state.conversations.turn(turn['id'])
            if partial['audio_chunks']:break
            if partial['state']=='failed':raise AssertionError(partial['error'])
            sleep(.025)
        assert partial and partial['audio_chunks'] and partial['state']=='synthesizing',partial
        report['conversation_first_piece_seconds']=perf_counter()-begin
        owned_pid=client.app.state.speech.engine.process.pid
        checked(client.post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':str(uuid4())}))
        client.portal.call(client.app.state.speech.queue.join)
        assert client.app.state.speech.engine.process.pid==owned_pid
        report['cooperative_cancel_kept_worker']=True
        turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':str(uuid4()),'text':'Pode repetir o preço?'}))
        client.portal.call(client.app.state.coordinator.queue.join)
        turn=client.app.state.conversations.turn(turn['id'])
        assert turn['state']=='completed' and turn['audio_chunks'],turn
        for chunk in turn['audio_chunks']:
            generated=checked(client.get(f"/api/speech/jobs/{chunk['speech_job_id']}"))
            assert generated['metadata']['backend']=='faster-qwen3-tts' and generated['metadata']['engine']=='qwen3' and generated['snapshot']['settings']['reference_text']==transcript['text']
        report['real_conversation_audio_chunks']=len(turn['audio_chunks'])
        print('QWEN_CONVERSATION_AUDIO_OK',len(turn['audio_chunks']),flush=True)
        campaign=checked(client.put(f"/api/campaigns/{campaign['id']}",json={'expected_version':campaign['version'],'name':campaign['name'],'description':'','language':'en'}))
        setup=checked(client.get(f"/api/characters/{char['id']}/voice-settings"))
        english={k:setup[k] for k in ['expected_character_version','expected_voice_revision_id','source','engine','asset_id','reference_text','volume','playback_speed','builtin_voice']}
        english['text']='The wagon is ready. We leave at dawn.'
        job=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json=english));client.portal.call(client.app.state.speech.queue.join)
        job=checked(client.get(f"/api/speech/jobs/{job['id']}"));assert job['state']=='completed' and job['metadata']['language']=='en' and job['metadata']['backend']=='faster-qwen3-tts',job
        report['english_preview_metadata']=job['metadata'];print('QWEN_ENGLISH_VOICE_OK',flush=True)
    report['passed']=True;(folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (ROOT/'work/qwen-live-current.txt').write_text(str(folder),encoding='utf-8')
    print('QWEN_LIVE_PASSED',folder,flush=True)

if __name__=='__main__':main()
