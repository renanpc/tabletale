"""Real offline CPU speech through isolated HTTP/SQLite jobs, never the main library."""
import io
import json
from pathlib import Path
import tempfile
from time import perf_counter
import httpx
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT, Settings


def checked(response):
    response.raise_for_status()
    return response.json()


def main():
    folder = Path((ROOT / 'work/pt-speech-current.txt').read_text('utf-8').strip())
    data = Path(tempfile.mkdtemp(prefix='fast-portuguese-live-', dir=ROOT / 'work'))
    reference = next((ROOT / 'data/assets/voice-references').glob('*.wav'))
    report = {'data_dir': str(data), 'jobs': []}
    with TestClient(create_app(Settings(data_dir=data), transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'models': []})))) as client:
        campaign = checked(client.post('/api/campaigns', json={'name': 'Fast Portuguese verification'}))
        asset = checked(client.post(f"/api/campaigns/{campaign['id']}/voice-assets?filename=saved-reference.wav", content=reference.read_bytes()))
        for voice in ['pm_santa', 'pm_alex', 'pf_dora']:
            character = checked(client.post(f"/api/campaigns/{campaign['id']}/characters", json={'name': voice, 'template_id': 'blank'}))
            body = {k: character[k] for k in ('name', 'description', 'tags', 'favorite', 'draft_profile', 'response_overrides')}
            body.update(expected_version=character['version'], response_overrides={'language': 'pt-BR'})
            character = checked(client.put(f"/api/characters/{character['id']}", json=body))
            preset = checked(client.post(f"/api/campaigns/{campaign['id']}/voice-presets", json={'name': voice, 'asset_id': asset['id'], 'settings': {'portuguese_engine': 'kokoro', 'portuguese_voice': voice}}))
            character = checked(client.put(f"/api/characters/{character['id']}/voice", json={'expected_version': character['version'], 'preset_id': preset['id']}))
            start = perf_counter()
            checked(client.post(f"/api/speech/prepare?character_id={character['id']}"))
            async def prepared(): await client.app.state.speech.preparation
            client.portal.call(prepared)
            assert client.app.state.speech.engine.state == 'ready', client.app.state.speech.engine.detail
            report.setdefault('preparations', []).append({'voice': voice, 'seconds': perf_counter()-start})
            for text in ['Preciso de escoltas para levar esta carroça em segurança até Phandalin.', 'Pago dez moedas de ouro a cada um quando entregarem os mantimentos.']:
                start = perf_counter()
                job = checked(client.post(f"/api/characters/{character['id']}/voice-preview", json={'expected_character_version': character['version'], 'voice_revision_id': character['voice_revision_id'], 'text': text}))
                client.portal.call(client.app.state.speech.queue.join)
                job = checked(client.get(f"/api/speech/jobs/{job['id']}"))
                assert job['state'] == 'completed', job
                samples, rate = sf.read(io.BytesIO(client.get(job['audio_url']).content))
                assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2)) > .00001
                assert job['metadata']['voice'] == voice and job['metadata']['reference_used'] is False
                assert job['snapshot']['voice_revision_id'] == character['voice_revision_id']
                report['jobs'].append({'voice': voice, 'request_seconds': perf_counter()-start, 'text': text, 'job_id': job['id'], 'metadata': job['metadata']})
                print('FAST_PORTUGUESE_OK', voice, round(report['jobs'][-1]['request_seconds'], 3), flush=True)
        status = checked(client.get('/api/speech/status'))
        assert status['device'] == 'cpu' and '.kokoro-venv' in status['runtime']
        assert len({j['metadata']['pid'] for j in report['jobs']}) == 1
        assert len({j['job_id'] for j in report['jobs']}) == 6
        checked(client.post('/api/speech/release'))
        assert checked(client.get('/api/speech/status'))['state'] == 'unavailable'
    (folder / 'live-kokoro.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('FAST_PORTUGUESE_LIVE_PASSED', folder, flush=True)


if __name__ == '__main__': main()
