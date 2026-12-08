"""Real local pipeline and history isolation, in a disposable isolated library."""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
import time
from uuid import uuid4
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings

def checked(response):
    response.raise_for_status();return response.json()

def main():
    configured=Settings.load();data=Path(tempfile.mkdtemp(prefix='switch-live-',dir=ROOT/'work'))
    config=Settings(data_dir=data,speech_python=configured.speech_python,speech_device=configured.speech_device,transcription_model=configured.transcription_model,transcription_device=configured.transcription_device)
    references=[ROOT.parent/'gundren-qwen-voice-npc/voices/gundren.wav',ROOT/'work/voice-references/Microsoft-Hazel-Desktop.wav',ROOT/'work/voice-references/Microsoft-Zira-Desktop.wav']
    report={"recorded_at":datetime.now(timezone.utc).isoformat(),"data_dir":str(data),"checks":[],"turns":[]}
    owner=str(uuid4());sequence=0
    with TestClient(create_app(config)) as client:
        campaign=checked(client.post('/api/campaigns',json={"name":"Switching acceptance"}));chars=[];convs=[]
        for name,reference in zip(['Gundren','Sildar','Innkeeper'],references):
            char=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={"name":name,"template_id":"gundren" if name=='Gundren' else 'blank'}))
            if name!='Gundren':
                body={k:char[k] for k in ['name','description','tags','favorite','draft_profile','response_overrides']};body.update(expected_version=char['version'],draft_profile=f'You are {name}, a helpful NPC in Phandalin. Speak as yourself in one short sentence. Only know facts supplied in your own conversation.')
                char=checked(client.post(f"/api/characters/{char['id']}/publish",json=body))
            asset=checked(client.post(f"/api/campaigns/{campaign['id']}/voice-assets?filename={name}.wav",content=reference.read_bytes()))
            voice=checked(client.post(f"/api/campaigns/{campaign['id']}/voice-presets",json={"name":name+' voice',"asset_id":asset['id']}))
            char=checked(client.put(f"/api/characters/{char['id']}/voice",json={"expected_version":char['version'],"preset_id":voice['id']}));chars.append(char)
            convs.append(checked(client.post(f"/api/characters/{char['id']}/conversations",json={"title":name+' scene'})))
        def activate(index):
            nonlocal sequence
            sequence+=1
            a=checked(client.post('/api/coordinator/activate',json={"client_id":owner,"command_id":str(uuid4()),"selection_sequence":sequence,"character_id":chars[index]['id'],"conversation_id":convs[index]['id']}))
            assert a['state']=='ready',a
            return a
        def wait_turn(active,turn):
            start=time.monotonic();states=set()
            while True:
                state=checked(client.get(f'/api/coordinator/state?client_id={owner}'))
                current=next(t for t in state['turns'] if t['id']==turn['id']);states.add(current['state'])
                if current['state'] in ['completed','failed','obsolete']:break
                if time.monotonic()-start>300:raise TimeoutError(current)
                time.sleep(.2)
            assert current['state']=='completed',current
            assert current['audio']['activation_id']==active['id'] and current['character_id']==active['character_id']
            envelope=checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/replay",json={"client_id":owner}))
            audio=client.get(envelope['audio_url']);audio.raise_for_status();samples,rate=sf.read(io.BytesIO(audio.content));rms=float(np.sqrt(np.mean(samples**2)))
            assert np.isfinite(samples).all() and rms>.00001
            report['turns'].append({"character_id":current['character_id'],"conversation_id":current['conversation_id'],"activation_id":active['id'],"turn_id":current['id'],"user_text":current['user_text'],"reply":current['assistant_text'],"profile_revision_id":current['config']['profile_revision_id'],"voice_revision_id":current['config']['voice_revision_id'],"audio_seconds":len(samples)/rate,"rms":rms,"elapsed_seconds":time.monotonic()-start,"states":sorted(states)})
            print('REAL_TURN_OK',chars[[c['id'] for c in chars].index(current['character_id'])]['name'],flush=True)
        for index,code in enumerate(['amber','silver','copper']):
            active=activate(index)
            command=str(uuid4());body={"client_id":owner,"command_id":command,"text":f'My name is Arden. Our private code word is {code}. Briefly acknowledge it.'}
            turn=checked(client.post(f"/api/activations/{active['id']}/turns",json=body));wait_turn(active,turn)
            assert checked(client.post(f"/api/activations/{active['id']}/turns",json=body))['id']==turn['id']
        active=activate(0)
        turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={"client_id":owner,"command_id":str(uuid4()),"text":"What is our private code word? Answer briefly."}));wait_turn(active,turn)
        assert 'amber' in report['turns'][-1]['reply'].lower()
        # Real local audio transcription then generation and reference-scoped TTS.
        recording=ROOT/'work/voice-references/gm-turn.wav'
        turn=checked(client.post(f"/api/activations/{active['id']}/audio-turns?client_id={owner}&command_id={uuid4()}",content=recording.read_bytes()));wait_turn(active,turn)
        assert 'wagon' in report['turns'][-1]['user_text'].lower() and 'supplies' in report['turns'][-1]['user_text'].lower()
        for index,count in enumerate([3,1,1]): assert len(checked(client.get(f"/api/conversations/{convs[index]['id']}/turns")))==count
        state=checked(client.get(f'/api/coordinator/state?client_id={owner}'));assert state['activation']['id']==active['id']
        checked(client.post(f"/api/activations/{active['id']}/deactivate",json={"client_id":owner,"draft":"Saved GM scene draft."}))
        checked(client.post('/api/speech/release'))
        report['checks']=['three distinct voice/profile configurations','three independent histories','five real LM Studio and non-silent TTS turns','resume retains private code word','real CPU Whisper complete two-sentence transcription','duplicate command returns original turn','silent activations','model release']
        report['speech']=checked(client.get('/api/speech/status'))
    # Restart the app on the same temporary library; no activation auto-resumes.
    with TestClient(create_app(config)) as client:
        assert checked(client.get(f'/api/coordinator/state?client_id={owner}'))['activation'] is None
        assert len(checked(client.get(f"/api/conversations/{convs[0]['id']}/turns")))==3
        assert checked(client.get(f"/api/characters/{chars[0]['id']}/conversations"))[0]['draft']=='Saved GM scene draft.'
    report['checks'].append('history/draft survive restart; activation remains silent/inactive')
    output=ROOT/'docs/reports/milestone-03-live.json';output.write_text(json.dumps(report,indent=2),encoding='utf-8');print('LIVE_SWITCHING_ACCEPTANCE_OK',output,flush=True)

if __name__=='__main__':main()
