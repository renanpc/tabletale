"""Supplement release latency evidence using cached weights and owned workers."""
import asyncio
import json
from pathlib import Path
import tempfile
from time import perf_counter
from rpg_platform.config import ROOT,Settings
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.turn_engines import LocalTranscriber
from rpg_platform.maintenance import gpu_info

async def main():
    base=Settings.load();root=Path(tempfile.mkdtemp(prefix='release-metrics-',dir=ROOT/'work'));settings=Settings(data_dir=root,speech_python=base.speech_python)
    transcriber=LocalTranscriber(settings);speech=ProcessSpeechEngine(settings);report={'gpu_before':gpu_info()}
    try:
        start=perf_counter();await transcriber.prepare();report['whisper_prepare_seconds']=perf_counter()-start
        source=root/'assets/input-audio/gm-turn.wav';source.parent.mkdir(parents=True);source.write_bytes((ROOT/'work/voice-references/gm-turn.wav').read_bytes());report['transcriptions']=[]
        for _ in range(2):
            start=perf_counter();text=await transcriber.transcribe(source);report['transcriptions'].append({'seconds':perf_counter()-start,'text':text})
        start=perf_counter();await speech.prepare();report['speech_prepare_seconds']=perf_counter()-start;report['gpu_with_speech_loaded']=gpu_info();report['speech_metadata']=speech.metadata
        start=perf_counter();await speech.stop();report['speech_release_seconds']=perf_counter()-start
    finally:await transcriber.stop();await speech.stop()
    report['gpu_after']=gpu_info();path=ROOT/'docs/reports/milestone-06-engine-measurements.json';path.write_text(json.dumps(report,indent=2),encoding='utf-8');print('RELEASE_ENGINE_MEASUREMENTS_OK',path,flush=True)
if __name__=='__main__':asyncio.run(main())
