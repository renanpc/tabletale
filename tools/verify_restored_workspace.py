"""Resume and speak from the disposable backup restored by live acceptance."""
import io
import json
from pathlib import Path
import time
from uuid import uuid4
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings

def checked(response):response.raise_for_status();return response.json()
def main():
    evidence=json.loads((ROOT/'docs/reports/milestone-04-live.json').read_text(encoding='utf-8'));data=Path(evidence['restored_data_dir']).resolve();assert data.is_relative_to(ROOT/'work')
    client_id=str(uuid4());base=Settings.load();settings=Settings(data_dir=data,speech_python=base.speech_python)
    with TestClient(create_app(settings)) as client:
        campaign=checked(client.get('/api/campaigns'))[0];chars=checked(client.get(f"/api/campaigns/{campaign['id']}/characters"));char=next(c for c in chars if c['name']=='Gundren');conv=checked(client.get(f"/api/characters/{char['id']}/conversations"))[0]
        active=checked(client.post('/api/coordinator/activate',json={'client_id':client_id,'command_id':str(uuid4()),'selection_sequence':1,'character_id':char['id'],'conversation_id':conv['id']}))
        deadline=time.monotonic()+300
        while True:
            state=checked(client.get(f'/api/coordinator/state?client_id={client_id}'));prep=state['worker']['preparations'][active['id']]
            if prep['state']=='ready':break
            if prep['state']=='failed':raise RuntimeError(prep)
            if time.monotonic()>deadline:raise TimeoutError('restored preparation')
            time.sleep(.2)
        turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':client_id,'command_id':str(uuid4()),'text':'What private password did we agree on earlier? Answer only the password.'}))
        while True:
            state=checked(client.get(f'/api/coordinator/state?client_id={client_id}'));turn=next(t for t in state['turns'] if t['id']==turn['id'])
            if turn['state'] in {'completed','failed'}:break
            if time.monotonic()>deadline:raise TimeoutError('restored turn')
            time.sleep(.2)
        assert turn['state']=='completed' and 'amber' in turn['assistant_text'].lower(),turn
        chunk=turn['audio_chunks'][0];clip=checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/replay?chunk_id={chunk['chunk_id']}",json={'client_id':client_id}));audio=client.get(clip['audio_url']);audio.raise_for_status();samples,rate=sf.read(io.BytesIO(audio.content));assert np.sqrt(np.mean(samples**2))>.00001
        job=client.app.state.voice_store.job(chunk['speech_job_id'],internal=True);assert Path(job['snapshot']['reference_path']).is_relative_to(data)
        checked(client.post(f"/api/activations/{active['id']}/deactivate",json={'client_id':client_id}));checked(client.post('/api/speech/release'))
        report={'data_dir':str(data),'turn_id':turn['id'],'reply':turn['assistant_text'],'audio_seconds':len(samples)/rate,'voice_revision_id':turn['config']['voice_revision_id'],'reference_path':job['snapshot']['reference_path'],'checks':['restored library resumed silently','earlier private password recalled from restored context','restored reference resolves inside the new data root','real non-silent speech generated from restored assets']}
    (ROOT/'docs/reports/milestone-04-restore.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('RESTORED_WORKSPACE_ACCEPTANCE_OK',flush=True)

if __name__=='__main__':main()
