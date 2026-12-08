"""Measure quantized CUDA recognition alongside the existing platform TTS worker."""
import asyncio
from difflib import SequenceMatcher
import io
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from time import perf_counter
import httpx
import numpy as np
import soundfile as sf
from rpg_platform.config import ROOT,Settings
from rpg_platform.turn_engines import LocalTranscriber
from rpg_platform.maintenance import gpu_info

async def main():
    base=Settings.load();root=Path(tempfile.mkdtemp(prefix='voice-latency-',dir=ROOT/'work'));settings=Settings(data_dir=root,speech_python=base.speech_python,transcription_device='cuda');engine=LocalTranscriber(settings)
    report={'gpu_before':gpu_info(),'recognition':[]};folder=root/'assets/input-audio';folder.mkdir(parents=True)
    with sqlite3.connect(base.data_dir/'platform.sqlite3') as db:
        last=db.execute("SELECT input_path,original_text FROM recordings WHERE state='submitted' ORDER BY created_at DESC LIMIT 1").fetchone()
    samples=[('fixture',ROOT/'work/voice-references/gm-turn.wav','I am looking for work. I can guard your wagon and carry the supplies.')]
    if last:samples.append(('recent_phone',base.data_dir/last[0],last[1]))
    try:
        start=perf_counter();await engine.prepare();report['prepare_seconds']=perf_counter()-start;report['metadata']=engine.metadata;report['gpu_both_engines_loaded']=gpu_info()
        normalize=lambda s:re.sub(r'[^a-z0-9 ]','',s.casefold()).strip()
        for label,source,expected in samples:
            dest=folder/(label+'.audio');dest.write_bytes(source.read_bytes())
            for attempt in range(2):
                start=perf_counter();text=await engine.transcribe(dest);elapsed=perf_counter()-start;similarity=SequenceMatcher(None,normalize(expected),normalize(text)).ratio()
                report['recognition'].append({'source':label,'attempt':attempt+1,'seconds':elapsed,'characters':len(text),'similarity_to_prior_transcript':similarity})
                assert similarity>=.9,(label,similarity)
                print('RECOGNITION_OK',label,round(elapsed,3),'seconds',flush=True)
        async with httpx.AsyncClient(base_url='http://127.0.0.1:3002',trust_env=False,timeout=30) as client:
            chars=[]
            for camp in (await client.get('/api/campaigns')).json():chars.extend((await client.get(f"/api/campaigns/{camp['id']}/characters")).json())
            char=next(c for c in chars if c['name']=='Gundren Rockseeker');response=await client.post(f"/api/characters/{char['id']}/voice-preview",json={'expected_character_version':char['version'],'voice_revision_id':char['voice_revision_id'],'text':'Aye, I hear you. I need reliable escorts for my wagon.'});response.raise_for_status();job=response.json();start=perf_counter()
            async with asyncio.timeout(240):
                while job['state'] not in {'completed','failed','cancelled'}:
                    await asyncio.sleep(.2);job=(await client.get(f"/api/speech/jobs/{job['id']}")).json()
            assert job['state']=='completed',job.get('error');report['synthesis_with_recognizer_resident_seconds']=perf_counter()-start
            data=(await client.get(job['audio_url'])).content;audio,rate=sf.read(io.BytesIO(data));assert np.isfinite(audio).all() and np.sqrt(np.mean(audio**2))>.00001;report['audio_seconds']=len(audio)/rate
        report['gpu_after_synthesis']=gpu_info()
    finally:await engine.stop()
    report['gpu_after_recognizer_release']=gpu_info();(ROOT/'work/lan-phone/latency-gpu-check.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('GPU_VOICE_LATENCY_CHECK_OK',flush=True)
if __name__=='__main__':asyncio.run(main())
