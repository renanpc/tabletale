"""Real local model acceptance check against an isolated temporary library.

Usage: .venv/Scripts/python tools/verify_voice_live.py reference1.wav reference2.wav reference3.wav
No test records are inserted into the real campaign database. Cached weights are
used; the configured speech subprocess is released when the check exits.
"""
import argparse
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
import time
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
import httpx
from rpg_platform.app import create_app
from rpg_platform.config import ROOT, Settings

def checked(response):
    if response.status_code >= 400: raise RuntimeError(response.text)
    return response.json()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("references", nargs=3, type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/reports/milestone-02-live.json")
    args = parser.parse_args()
    work = ROOT / "work"; work.mkdir(exist_ok=True)
    data = Path(tempfile.mkdtemp(prefix="voice-live-", dir=work))
    configured = Settings.load()
    settings = Settings(data_dir=data, speech_python=configured.speech_python, speech_device=configured.speech_device)
    report = {"recorded_at": datetime.now(timezone.utc).isoformat(), "data_dir": str(data), "checks": [], "references": [], "jobs": []}
    with TestClient(create_app(settings, transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"models": []})))) as client:
        camp = checked(client.post('/api/campaigns', json={"name": "Voice acceptance check"}))
        characters = []
        for index, path in enumerate(args.references):
            name = ["Gundren", "Sildar", "Innkeeper"][index]
            char = checked(client.post(f"/api/campaigns/{camp['id']}/characters", json={"name": name}))
            asset = checked(client.post(f"/api/campaigns/{camp['id']}/voice-assets?filename={name}.wav", content=path.read_bytes()))
            preset = checked(client.post(f"/api/campaigns/{camp['id']}/voice-presets", json={"name": name + ' voice', "asset_id": asset['id']}))
            char = checked(client.put(f"/api/characters/{char['id']}/voice", json={"expected_version": char['version'], "preset_id": preset['id']}))
            characters.append(char)
            report['references'].append({"name": name, "asset_id": asset['id'], "normalized_sha256": asset['normalized_sha256']})
        assert len({a['normalized_sha256'] for a in report['references']}) == 3
        for index in [0, 1, 2, 0, 1, 2]:
            char = characters[index]
            job = checked(client.post(f"/api/characters/{char['id']}/voice-preview", json={"expected_character_version": char['version'], "voice_revision_id": char['voice_revision_id'], "text": "There is good work ahead, and a warm welcome when the journey is done."}))
            deadline = time.monotonic()+240
            while job['state'] not in ['completed', 'failed', 'cancelled']:
                if time.monotonic() > deadline: raise TimeoutError('Live preview timed out')
                time.sleep(.3)
                job = checked(client.get(f"/api/speech/jobs/{job['id']}"))
            if job['state'] != 'completed': raise RuntimeError(job['error'] or job['state'])
            audio = client.get(job['audio_url']); audio.raise_for_status()
            samples, rate = sf.read(io.BytesIO(audio.content))
            assert np.isfinite(samples).all() and float(np.sqrt(np.mean(samples**2))) > .00001
            expected = report['references'][index]['normalized_sha256']
            assert job['metadata']['reference_sha256'] == expected
            assert job['snapshot']['voice_revision_id'] == char['voice_revision_id']
            print(f"LIVE: {char['name']} completed on pid={job['metadata']['pid']} cache_hits={job['metadata']['cache_hits']}", flush=True)
            report['jobs'].append({"character": char['name'], "job_id": job['id'], "snapshot": job['snapshot'], "metadata": job['metadata'], "audio_bytes": len(audio.content), "audio_seconds": len(samples)/rate})
        assert len({j['metadata']['pid'] for j in report['jobs']}) == 1
        assert report['jobs'][-1]['metadata']['cache_hits'] >= 3
        assert report['jobs'][-1]['metadata']['cache_entries'] <= 4
        assert report['jobs'][-1]['metadata']['cache_bytes'] <= 64*1024**2
        report['worker_status'] = checked(client.get('/api/speech/status'))
        checked(client.post('/api/speech/release'))
        report['released_status'] = checked(client.get('/api/speech/status'))
        assert report['released_status']['state'] == 'unavailable'
        report['checks'] = ['three independent reference assets', 'six real non-silent speech previews', 'correct immutable voice snapshot and reference hash per job', 'one shared worker PID across six requests', 'bounded conditioning cache with three repeat hits', 'explicit model release']
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('LIVE_ACCEPTANCE_OK',args.output)

if __name__ == '__main__': main()
