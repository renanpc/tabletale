"""Exercise real reference-free local voice previews and saves in an isolated library."""
import io,json,tempfile
from pathlib import Path
from time import perf_counter
import httpx,numpy as np,soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings

def checked(r):r.raise_for_status();return r.json()

def main():
    folder=Path(tempfile.mkdtemp(prefix='simple-voice-live-',dir=ROOT/'work'));report={'folder':str(folder),'jobs':[]}
    with TestClient(create_app(Settings(data_dir=folder/'data'),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))) as client:
        campaign=checked(client.post('/api/campaigns',json={'name':'Isolated voices','language':'pt-BR'}))
        character=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Gundren'}))
        for language in ['pt-BR','en']:
            if language!=campaign['language']:campaign=checked(client.put(f"/api/campaigns/{campaign['id']}",json={'expected_version':campaign['version'],'name':campaign['name'],'description':'','language':language}))
            setup=checked(client.get(f"/api/characters/{character['id']}/voice-settings"))
            body={k:setup[k] for k in ['source','builtin_voice','asset_id','volume','playback_speed','expected_character_version','expected_voice_revision_id']}
            body.update(source='builtin',builtin_voice=setup['voices'][0]['id'])
            before=checked(client.get(f"/api/characters/{character['id']}"))['voice_revision_id']
            start=perf_counter();job=checked(client.post(f"/api/characters/{character['id']}/voice-draft-preview",json=body));client.portal.call(client.app.state.speech.queue.join)
            job=checked(client.get(f"/api/speech/jobs/{job['id']}"));elapsed=perf_counter()-start
            assert job['state']=='completed',job
            assert checked(client.get(f"/api/characters/{character['id']}"))['voice_revision_id']==before
            audio=client.get(job['audio_url']);audio.raise_for_status();samples,rate=sf.read(io.BytesIO(audio.content));assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2))>.00001
            assert job['metadata']['language']==language and job['metadata']['voice']==body['builtin_voice'] and job['metadata']['reference_used'] is False
            (folder/f'{language}-preview.wav').write_bytes(audio.content)
            character=checked(client.put(f"/api/characters/{character['id']}/voice-settings",json=body));assert character['voice_revision_id']!=before
            assert checked(client.get(f"/api/campaigns/{campaign['id']}/voice-assets"))==[]
            report['jobs'].append({'language':language,'seconds':elapsed,'metadata':job['metadata'],'audio_seconds':len(samples)/rate})
            print('REAL_REFERENCE_FREE_VOICE_OK',language,round(elapsed,3),flush=True)
        assert len({j['metadata']['pid'] for j in report['jobs']})==1
    report['passed']=True;(folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('SIMPLE_VOICE_LIVE_PASSED',folder,flush=True)

if __name__=='__main__':main()
