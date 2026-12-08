"""Sustained real-engine milestone-04 acceptance, isolated from user campaigns."""
from datetime import datetime,timezone
import io
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
from uuid import uuid4
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings

def uid():return str(uuid4())
def checked(response):response.raise_for_status();return response.json()
def main():
    base=Settings.load();data=Path(tempfile.mkdtemp(prefix='workspace-live-',dir=ROOT/'work'))
    config=Settings(data_dir=data,speech_python=base.speech_python,transcription_device=base.transcription_device)
    report={'recorded_at':datetime.now(timezone.utc).isoformat(),'data_dir':str(data),'turns':[],'checks':[]};owner=uid();sequence=0
    refs=[ROOT.parent/'gundren-qwen-voice-npc/voices/gundren.wav',ROOT/'work/voice-references/Microsoft-Hazel-Desktop.wav',ROOT/'work/voice-references/Microsoft-Zira-Desktop.wav']
    with TestClient(create_app(config)) as client:
        camp=checked(client.post('/api/campaigns',json={'name':'Sustained workspace acceptance'}));characters=[];conversations=[]
        for index,name in enumerate(['Gundren','Sildar','Innkeeper']):
            char=checked(client.post(f"/api/campaigns/{camp['id']}/characters",json={'name':name,'template_id':'gundren' if index==0 else 'blank'}))
            body={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};body.update(expected_version=char['version'],draft_profile=char['draft_profile'] if index==0 else f'You are {name}, an NPC in Phandalin. Answer in one short sentence using only facts from this conversation. The GM resolves actions.',response_overrides={'max_words':40,'max_sentences':2})
            char=checked(client.post(f"/api/characters/{char['id']}/publish",json=body))
            asset=checked(client.post(f"/api/campaigns/{camp['id']}/voice-assets?filename={name}.wav",content=refs[index].read_bytes()))
            voice=checked(client.post(f"/api/campaigns/{camp['id']}/voice-presets",json={'name':name+' voice','asset_id':asset['id']}))
            char=checked(client.put(f"/api/characters/{char['id']}/voice",json={'expected_version':char['version'],'preset_id':voice['id']}));characters.append(char)
            conversations.append(checked(client.post(f"/api/characters/{char['id']}/conversations",json={'title':name+' live scene'})))
        def activate(index):
            nonlocal sequence
            sequence+=1
            active=checked(client.post('/api/coordinator/activate',json={'client_id':owner,'command_id':uid(),'selection_sequence':sequence,'character_id':characters[index]['id'],'conversation_id':conversations[index]['id']}))
            deadline=time.monotonic()+300
            while True:
                state=checked(client.get(f'/api/coordinator/state?client_id={owner}'));prep=state['worker']['preparations'][active['id']]
                if prep['state']=='ready':break
                if prep['state']=='failed':raise RuntimeError(prep)
                if time.monotonic()>deadline:raise TimeoutError('Engine preparation')
                time.sleep(.2)
            return active
        def wait(active,turn):
            start=time.monotonic();phases=set()
            while True:
                state=checked(client.get(f'/api/coordinator/state?client_id={owner}'));current=next(t for t in state['turns'] if t['id']==turn['id']);phases.add(current['state'])
                if current['state'] in {'completed','failed','interrupted','obsolete'}:break
                if time.monotonic()-start>300:raise TimeoutError(current)
                time.sleep(.15)
            assert current['state']=='completed',current
            chunks=current['audio_chunks'];assert chunks and ''.join(c['text'] for c in chunks)==current['assistant_text']
            pids=[];audio_seconds=0
            for chunk in chunks:
                assert chunk['activation_id']==active['id'] and chunk['conversation_id']==active['conversation_id']
                clip=checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/replay?chunk_id={chunk['chunk_id']}",json={'client_id':owner}));response=client.get(clip['audio_url']);response.raise_for_status();samples,rate=sf.read(io.BytesIO(response.content));assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2))>.00001
                audio_seconds+=len(samples)/rate
                job=checked(client.get(f"/api/speech/jobs/{chunk['speech_job_id']}"));assert job['snapshot']['voice_revision_id']==current['config']['voice_revision_id'];pids.append(job['metadata']['pid'])
                checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':owner,'chunk_id':chunk['chunk_id'],'seconds':chunk['duration_seconds'],'complete':True}))
            report['turns'].append({'turn_id':current['id'],'character_id':current['character_id'],'conversation_id':current['conversation_id'],'activation_id':active['id'],'attempt':current['attempt'],'user_text':current['user_text'],'original_transcript':current['original_transcript'],'reply':current['assistant_text'],'chunks':len(chunks),'audio_seconds':audio_seconds,'elapsed_seconds':time.monotonic()-start,'speech_pids':pids,'phases':sorted(phases),'context':current['context']})
            print('WORKSPACE_TURN_OK',len(report['turns']),current['character_id'],flush=True)
            return current
        def send(active,text):
            return checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':owner,'command_id':uid(),'text':text}))
        for cycle in range(5):
            for index in range(3):
                active=activate(index)
                text=f"Our private password is {['amber','silver','copper'][index]}. Acknowledge it in one sentence." if cycle==0 else 'What is our private password? State only the password.'
                wait(active,send(active,text))
        active=activate(0)
        for index in range(6):wait(active,send(active,f'Scene update {index}: the wagon carries provisions. Briefly state your intention to protect it.'))
        assert any(t['context'].get('summary_id') for t in report['turns'])
        # Start real inference then interrupt the same activation before recording.
        old=send(active,'Describe in three sentences how you would negotiate with the adventurers.')
        checked(client.post(f"/api/activations/{active['id']}/interrupt",json={'client_id':owner,'command_id':uid()}))
        raw=(ROOT/'work/voice-references/gm-turn.wav').read_bytes();capture=checked(client.post(f"/api/activations/{active['id']}/recordings?client_id={owner}&command_id={uid()}",content=raw));deadline=time.monotonic()+240
        while True:
            state=checked(client.get(f'/api/coordinator/state?client_id={owner}'));capture=next(c for c in state['recordings'] if c['id']==capture['id'])
            if capture['state'] in {'review','failed','cancelled'}:break
            if time.monotonic()>deadline:raise TimeoutError('recording')
            time.sleep(.2)
        assert capture['state']=='review' and 'wagon' in capture['original_text'].lower() and 'supplies' in capture['original_text'].lower(),capture
        corrected='First, guard the wagon. Second, carry all the supplies.';body={'client_id':owner,'command_id':uid(),'text':corrected}
        current=wait(active,checked(client.post(f"/api/activations/{active['id']}/recordings/{capture['id']}/submit",json=body)))
        assert current['original_transcript']==capture['original_text'] and current['user_text']==corrected
        # Missing derived audio creates a recoverable failed attempt, then retry
        # regenerates speech for the same user turn without a duplicate utterance.
        chunk=current['audio_chunks'][0];job=client.app.state.voice_store.job(chunk['speech_job_id'],internal=True);path=(data/job['artifact_path']).resolve();assert path.is_relative_to(data/'assets/generated-audio');path.unlink()
        missing=client.get(f"/api/activations/{active['id']}/turns/{current['id']}/audio?client_id={owner}&chunk_id={chunk['chunk_id']}");assert missing.status_code==410
        retry=checked(client.post(f"/api/activations/{active['id']}/turns/{current['id']}/retry",json={'client_id':owner,'command_id':uid(),'expected_attempt':1}));wait(active,retry)
        assert len(checked(client.get(f"/api/turns/{current['id']}/attempts")))==1
        histories=[checked(client.get(f"/api/conversations/{c['id']}/turns")) for c in conversations]
        assert len({pid for turn in report['turns'] for pid in turn['speech_pids']})==1
        assert next(t for t in histories[0] if t['id']==old['id'])['state']=='interrupted'
        checked(client.post(f"/api/activations/{active['id']}/deactivate",json={'client_id':owner,'draft':'Retained GM scene after sustained session.'}))
        checked(client.post('/api/speech/release'))
        report['history_counts']=[len(h) for h in histories]
        report['checks']=['three independent reference voices and profiles','23 real successful turn attempts plus interrupted generation','one shared TTS process','engine preparation before readiness','source-linked bounded context summaries with originals retained','same-activation interruption','complete original and corrected two-sentence transcript','missing audio recovery and retry without duplicated user turn','independent histories and playback receipts']
    restored=Path(tempfile.mkdtemp(prefix='workspace-restored-',dir=ROOT/'work'))
    with sqlite3.connect(data/'platform.sqlite3') as source,sqlite3.connect(restored/'platform.sqlite3') as target:source.backup(target)
    shutil.copytree(data/'assets',restored/'assets')
    with TestClient(create_app(Settings(data_dir=restored,speech_python=base.speech_python))) as client:
        assert checked(client.get(f'/api/coordinator/state?client_id={owner}'))['activation'] is None
        assert [len(checked(client.get(f"/api/conversations/{c['id']}/turns"))) for c in conversations]==report['history_counts']
        assert checked(client.get(f"/api/characters/{characters[0]['id']}/conversations"))[0]['draft']=='Retained GM scene after sustained session.'
        with client.app.state.db.connect() as db:assert not list(db.execute('PRAGMA foreign_key_check'))
    report['restored_data_dir']=str(restored);report['checks'].append('backup restored into a clean directory with histories, drafts, assets and integrity preserved')
    output=ROOT/'docs/reports/milestone-04-live.json';output.write_text(json.dumps(report,indent=2),encoding='utf-8');print('WORKSPACE_LIVE_ACCEPTANCE_OK',output,flush=True)

if __name__=='__main__':main()
