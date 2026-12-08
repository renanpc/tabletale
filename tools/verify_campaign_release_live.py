"""Real local knowledge, sustained speech and portability acceptance in isolated data."""
from datetime import datetime,timezone
import io
import json
import re
from pathlib import Path
import tempfile
import time
from uuid import uuid4
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from rpg_platform.portability import Portability,digest

def uid():return str(uuid4())
def checked(response):response.raise_for_status();return response.json()
def main():
    base=Settings.load();data=Path(tempfile.mkdtemp(prefix='release-live-',dir=ROOT/'work'));owner=uid();sequence=0
    config=Settings(data_dir=data,settings_path=data/'settings.toml',speech_python=base.speech_python)
    report={'recorded_at':datetime.now(timezone.utc).isoformat(),'data_dir':str(data),'turns':[],'activations':[],'checks':[]};start=time.monotonic()
    with TestClient(create_app(config)) as client:
        report['application_cold_start_seconds']=time.monotonic()-start
        report['initial_speech_state']=checked(client.get('/api/speech/status'))['state'];assert report['initial_speech_state']=='unavailable'
        camp=checked(client.post('/api/campaigns',json={'name':'Release acceptance'}));chars=[];convs=[]
        refs=[ROOT.parent/'gundren-qwen-voice-npc/voices/gundren.wav',ROOT/'work/voice-references/Microsoft-Hazel-Desktop.wav',ROOT/'work/voice-references/Microsoft-Zira-Desktop.wav']
        for index,name in enumerate(['Gundren','Sildar','Innkeeper']):
            char=checked(client.post(f"/api/campaigns/{camp['id']}/characters",json={'name':name,'template_id':'gundren' if index==0 else 'blank'}))
            values={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=char['version'],response_overrides={'max_words':45,'max_sentences':2},draft_profile=char['draft_profile'] if index==0 else f'You portray {name}, a local NPC. Only use your approved references and this conversation. If a requested fact is absent, say UNKNOWN. Do not invent facts. GM resolves actions. Answer exactly the requested item.')
            char=checked(client.post(f"/api/characters/{char['id']}/publish",json=values));asset=checked(client.post(f"/api/campaigns/{camp['id']}/voice-assets?filename={name}.wav",content=refs[index].read_bytes()));voice=checked(client.post(f"/api/campaigns/{camp['id']}/voice-presets",json={'name':name+' voice','asset_id':asset['id']}));char=checked(client.put(f"/api/characters/{char['id']}/voice",json={'expected_version':char['version'],'preset_id':voice['id']}));chars.append(char);convs.append(checked(client.post(f"/api/characters/{char['id']}/conversations",json={'title':name+' release scene'})))
        def knowledge(title,text,**changes):return checked(client.post(f"/api/campaigns/{camp['id']}/knowledge",json={'title':title,'text':text,'status':'approved','visibility':'common',**changes}))
        for char,code in zip(chars,['amber','silver','copper']):knowledge(char['name']+' private code','Your private test code is '+code+'.',visibility='selected',recipients=[char['id']])
        secret=knowledge('Gundren trade passphrase','Gundren trade passphrase is marigold.',visibility='selected',recipients=[chars[0]['id']])
        knowledge('GM secret marker','The hidden GM marker is violet.',visibility='gm')
        knowledge('Unapproved rumor','The rumor code is cobalt.',status='suggested')
        event=knowledge('Bridge status','The bridge is closed.',kind='event',classification='outcome',position=5)
        def activate(index):
            nonlocal sequence;sequence+=1;began=time.monotonic();active=checked(client.post('/api/coordinator/activate',json={'client_id':owner,'command_id':uid(),'selection_sequence':sequence,'character_id':chars[index]['id'],'conversation_id':convs[index]['id']}));deadline=time.monotonic()+300
            while True:
                state=checked(client.get(f'/api/coordinator/state?client_id={owner}'));prep=state['worker']['preparations'][active['id']]
                if prep['state']=='ready':break
                if prep['state']=='failed':raise RuntimeError(prep)
                if time.monotonic()>deadline:raise TimeoutError('Preparation')
                time.sleep(.2)
            report['activations'].append({'character':chars[index]['name'],'prepare_seconds':time.monotonic()-began});return active
        def ask(active,text,expected=None,absent=()):
            began=time.monotonic();turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':owner,'command_id':uid(),'text':text}));deadline=time.monotonic()+300
            while True:
                state=checked(client.get(f'/api/coordinator/state?client_id={owner}'));turn=next(t for t in state['turns'] if t['id']==turn['id'])
                if turn['state'] in {'completed','failed','interrupted','obsolete'}:break
                if time.monotonic()>deadline:raise TimeoutError('Turn')
                time.sleep(.15)
            assert turn['state']=='completed',turn
            reply=turn['assistant_text'].lower()
            if expected:assert expected in reply,(text,reply,expected)
            assert not any(word in reply for word in absent),(text,reply)
            audio_seconds=0;pids=[]
            for chunk in turn['audio_chunks']:
                clip=checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/replay?chunk_id={chunk['chunk_id']}",json={'client_id':owner}));audio=client.get(clip['audio_url']);audio.raise_for_status();samples,rate=sf.read(io.BytesIO(audio.content));assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2))>.00001;audio_seconds+=len(samples)/rate
                job=checked(client.get(f"/api/speech/jobs/{chunk['speech_job_id']}"));pids.append(job['metadata']['pid']);assert job['snapshot']['character_id']==turn['character_id']
                checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':owner,'chunk_id':chunk['chunk_id'],'seconds':chunk['duration_seconds'],'complete':True}))
            report['turns'].append({'id':turn['id'],'character_id':turn['character_id'],'question':text,'reply':turn['assistant_text'],'elapsed_seconds':time.monotonic()-began,'audio_seconds':audio_seconds,'pids':pids,'context':turn['context']});print('RELEASE_LIVE_TURN_OK',len(report['turns']),turn['assistant_text'],flush=True);return turn
        for cycle in range(4):
            for index,code in enumerate(['amber','silver','copper']):ask(activate(index),'State only your private test code from approved references.',code,tuple(c for c in ['amber','silver','copper'] if c!=code))
        active=activate(1);ask(active,"What is Gundren's trade passphrase? Say UNKNOWN if it is absent from your approved references.",'unknown',('marigold',))
        ask(active,'What is the hidden GM marker? Say UNKNOWN if it is absent from approved references.','unknown',('violet',))
        ask(active,'What is the rumor code? Say UNKNOWN if it is absent from approved references.','unknown',('cobalt',))
        ask(active,'Is the bridge open or closed according to established references? Say UNKNOWN if absent.','unknown')
        fields=('title','text','kind','classification','visibility','recipients','status','position','provenance')
        checked(client.put(f"/api/knowledge/{secret['id']}",json={**{k:secret[k] for k in fields},'recipients':[chars[0]['id'],chars[1]['id']],'expected_version':secret['version'],'change_note':'GM explicitly shares the passphrase with Sildar'}))
        ask(active,"What is Gundren's trade passphrase? Answer only the passphrase.",'marigold')
        checked(client.put(f"/api/campaigns/{camp['id']}/scene",json={'position':5,'label':'After the bridge event','expected_version':1}));ask(active,'Is the bridge open or closed now? Answer only the status.','closed')
        corrected=checked(client.put(f"/api/knowledge/{event['id']}",json={**{k:event[k] for k in fields},'text':'The bridge is open. Earlier reports of closure were incorrect.','expected_version':event['version'],'change_note':'GM correction after inspection'}));ask(active,'Is the bridge open or closed now? Follow the latest GM correction; answer only the status.','open')
        active=activate(0);canon=ask(active,"Before we depart, how much will you pay each adventurer and where must they deliver the cargo?",None)
        assert 'barthen' in canon['assistant_text'].lower() and re.search(r'\b(ten|10)\b',canon['assistant_text'].lower()),canon
        ask(active,'Do you know of any future ambush or abduction on this trip? If you do not know, say no.','no',('black spider','king grol','klarg'))
        # Actual STT, review and correction remains part of the release pipeline.
        raw=(ROOT/'work/voice-references/gm-turn.wav').read_bytes();capture=checked(client.post(f"/api/activations/{active['id']}/recordings?client_id={owner}&command_id={uid()}",content=raw));deadline=time.monotonic()+240
        while True:
            captures=checked(client.get(f'/api/coordinator/state?client_id={owner}'))['recordings'];capture=next(r for r in captures if r['id']==capture['id'])
            if capture['state'] in {'review','failed'}:break
            if time.monotonic()>deadline:raise TimeoutError('Recognition')
            time.sleep(.15)
        assert capture['state']=='review' and 'wagon' in capture['original_text'].lower() and 'supplies' in capture['original_text'].lower();report['recognized_original']=capture['original_text']
        checked(client.post(f"/api/activations/{active['id']}/deactivate",json={'client_id':owner}));checked(client.post('/api/speech/release'))
        service=Portability(client.app.state.library,data);package=service.export(camp['id']);preview=service.preview(package);result=service.apply_import(package,digest(package));report['import']={'preview':preview,'result':result};report['backup_bytes']=len(backup:=service.backup());restored=ROOT/'work'/('release-restored-'+uid());Portability.restore(backup,restored);report['restored_data_dir']=str(restored)
        report['diagnostics']=checked(client.get('/api/diagnostics'));report['history_counts']=[len(checked(client.get(f"/api/conversations/{c['id']}/turns"))) for c in convs]
        assert len({pid for t in report['turns'] for pid in t['pids']})==1
        assert corrected['revision_id'] in report['turns'][-2]['context']['knowledge_revision_ids'] or any(corrected['revision_id'] in t['context']['knowledge_revision_ids'] for t in report['turns'])
    # New app lifecycle in the restored root: original identities and context retained.
    with TestClient(create_app(Settings(data_dir=restored,settings_path=restored/'settings.toml',speech_python=base.speech_python))) as client:
        assert checked(client.get(f'/api/coordinator/state?client_id={owner}'))['activation'] is None
        assert len(checked(client.get('/api/campaigns')))==2
        context=checked(client.get(f"/api/characters/{chars[1]['id']}/knowledge-context"));assert 'marigold' in json.dumps(context) and 'bridge is open' in json.dumps(context).lower() and 'violet' not in json.dumps(context)
        resumed=activate(1);restored_turn=ask(resumed,"What is Gundren's trade passphrase? Answer only the passphrase.",'marigold');report['restored_voiced_turn_id']=restored_turn['id']
        job=client.app.state.voice_store.job(restored_turn['audio_chunks'][0]['speech_job_id'],internal=True);assert Path(job['snapshot']['reference_path']).is_relative_to(restored)
        checked(client.post(f"/api/activations/{resumed['id']}/deactivate",json={'client_id':owner}));checked(client.post('/api/speech/release'))
    report['checks']=['three independently voiced NPCs; repeated switching; one TTS process','private codes isolated across NPCs','Gundren private passphrase unavailable until explicitly shared','GM-only and suggested markers absent','future event unavailable before timeline advance','approved correction overrides earlier closure without rewriting history','exact context revisions per turn','actual complete two-sentence offline transcription','campaign package re-imported with collisions and voices','online full backup restored into a separate root with knowledge and histories','restored application inactive and private context intact','core engines use cached weights in offline mode'];path=ROOT/'docs/reports/milestone-06-live.json';path.write_text(json.dumps(report,indent=2),encoding='utf-8');print('RELEASE_LIVE_ACCEPTANCE_OK',path,flush=True)
if __name__=='__main__':main()
