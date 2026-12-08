"""Check CUDA recognition with TTS resident; never change user settings/models."""
import asyncio
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from time import perf_counter
from uuid import uuid4
import soundfile as sf
import numpy as np
from rpg_platform.config import ROOT,Settings
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.turn_engines import LocalTranscriber
from rpg_platform.voice_models import SpeechSnapshot
from rpg_platform.maintenance import gpu_info

async def main():
    base=Settings.load();data=Path(tempfile.mkdtemp(prefix='release-cuda-',dir=ROOT/'work'));settings=Settings(data_dir=data,speech_python=base.speech_python,transcription_device='cuda');speech=ProcessSpeechEngine(settings);transcriber=LocalTranscriber(settings)
    report={'gpu_before':gpu_info(),'settings_changed':False};source=data/'assets/input-audio/gm.wav';source.parent.mkdir(parents=True);source.write_bytes((ROOT/'work/voice-references/gm-turn.wav').read_bytes())
    try:
        await speech.prepare();report['gpu_tts_loaded']=gpu_info();start=perf_counter();await transcriber.prepare();report['cuda_whisper_prepare_seconds']=perf_counter()-start;report['gpu_both_loaded']=gpu_info();report['transcriptions']=[]
        for _ in range(2):
            start=perf_counter();text=await transcriber.transcribe(source);report['transcriptions'].append({'seconds':perf_counter()-start,'text':text})
        evidence=json.loads((ROOT/'docs/reports/milestone-06-live.json').read_text('utf-8'));original=Path(evidence['data_dir'])
        with sqlite3.connect(original/'platform.sqlite3') as db:config=json.loads(db.execute("SELECT config_json FROM conversation_turns LIMIT 1").fetchone()[0])
        voice=config['voice'];reference=data/'assets/voice-references'/(voice['reference_sha256']+'.wav');reference.parent.mkdir(parents=True);reference.write_bytes((original/'assets/voice-references'/reference.name).read_bytes());voice.update(reference_path=str(reference),job_id=str(uuid4()),text='Aye, I am hiring reliable escorts for my wagon. Ten gold pieces each on safe delivery.',spoken_text='Aye, I am hiring reliable escorts for my wagon. Ten gold pieces each on safe delivery.')
        async def progress(phase):pass
        start=perf_counter();result=await speech.synthesize(SpeechSnapshot.model_validate(voice),progress);report['synthesis_with_cuda_whisper_seconds']=perf_counter()-start;report['gpu_after_synthesis']=gpu_info();samples,rate=sf.read(data/result['artifact']);assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2))>.00001;report['audio_seconds']=len(samples)/rate;report['passed']=True
    except Exception as exc:report.update(passed=False,error=str(exc))
    finally:await transcriber.stop();await speech.stop()
    report['gpu_after_release']=gpu_info();path=ROOT/'docs/reports/milestone-06-cuda-measurements.json';path.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2),flush=True)
if __name__=='__main__':asyncio.run(main())
