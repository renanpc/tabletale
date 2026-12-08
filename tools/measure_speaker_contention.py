"""Finite synthetic resource probes; no room accuracy or table-session claim."""
import argparse
import asyncio
import copy
import ctypes
from ctypes import wintypes
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from time import perf_counter
from uuid import uuid4

import httpx
import numpy as np
import soundfile as sf

from rpg_platform.config import ROOT,Settings
from rpg_platform.maintenance import gpu_info
from rpg_platform.speaker_engine import ProcessSpeakerEngine
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.turn_engines import LocalLanguageModel,LocalTranscriber
from rpg_platform.voice_models import SpeechSnapshot
from verify_speaker_runtime import working_set


def cpu_seconds(pid):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    kernel.GetProcessTimes.argtypes=[wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)]
    handle=kernel.OpenProcess(0x1000,False,pid)
    if not handle:return None
    try:
        values=[wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle,*(ctypes.byref(v) for v in values)):return None
        return sum((v.dwHighDateTime<<32)+v.dwLowDateTime for v in values[2:])/10_000_000
    finally:kernel.CloseHandle(handle)


async def timed(operation):
    start=perf_counter();value=await operation
    return {'seconds':perf_counter()-start,'value':value}


async def run(repetitions):
    base=Settings.load();root=ROOT/'work'/('speaker-contention-'+uuid4().hex);root.mkdir()
    with sqlite3.connect(base.data_dir/'platform.sqlite3') as db:
        assert db.execute('SELECT active_id FROM coordinator_state').fetchone()[0] is None,'Active conversation: defer this benchmark.'
        config=json.loads(db.execute('SELECT config_json FROM activations ORDER BY created_at DESC LIMIT 1').fetchone()[0])
    assert config.get('voice'),'An existing NPC voice snapshot is needed for a real local TTS probe.'
    voice=copy.deepcopy(config['voice']);reference=Path(voice['reference_path']);assert reference.is_file()
    raw=reference.read_bytes();assert hashlib.sha256(raw).hexdigest()==voice['reference_sha256']
    target=root/'assets/voice-references'/reference.name;target.parent.mkdir(parents=True);target.write_bytes(raw);voice['reference_path']=str(target)
    # Known cached synthetic fixtures, never enrollment or held-out trials.
    en=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav'
    pt=next(p for p in (ROOT/'work/portuguese-check-0d91a286e94b4a71a6ba484f80867abd/assets').rglob('*.wav') if hashlib.sha256(p.read_bytes()).hexdigest()=='ed7ac9bec6af05fe7781e3469d9bb104c16d0b64e0c5652ed2c5614c6657431a')
    report={'passed':False,'scope':'Repeated synthetic English Hazel/Zira and cached Portuguese local Chatterbox audio; finite worker/resource probes with actual loaded local Qwen, CUDA ASR/TTS and CPU speaker worker. Repeated clips are performance probes only, never enrollment/held-out trials. No real-player, acoustic echo, sustained table, queue-saturation or recognition-accuracy claim.','settings_changed':False,'lm_studio_model':base.lm_studio_model,'speaker_threads':base.speaker_threads,'logical_cpu_count':os.cpu_count(),'repetitions_per_condition':repetitions,'gpu_before':gpu_info(),'conditions':{},'gpu_samples':[]}
    settings=replace(base,data_dir=root);speech=ProcessSpeechEngine(settings);asr=LocalTranscriber(settings);speaker=None;sampling=None;stop=asyncio.Event()
    async def sample_gpu():
        while not stop.is_set():
            report['gpu_samples'].append({'at_seconds':perf_counter()-started,'gpu':await asyncio.to_thread(gpu_info)})
            try:await asyncio.wait_for(stop.wait(),1)
            except TimeoutError:pass
    async def progress(phase):pass
    async def identify(path):
        start=perf_counter();dia=await speaker.diarize(path);diarize_seconds=perf_counter()-start
        start=perf_counter();embedding=await speaker.embed(path);embed_seconds=perf_counter()-start
        info=sf.info(path);expected=(info.frames*16000+info.samplerate-1)//info.samplerate
        assert dia['segments'] and dia['sample_count']==expected,{'source_rate':info.samplerate,'expected_normalized_samples':expected,'actual_normalized_samples':dia['sample_count']}
        assert embedding['eligible'],embedding.get('reason')
        assert embedding['metadata']['provider']=='cpu',embedding['metadata']
        return {'diarize_seconds':diarize_seconds,'embed_seconds':embed_seconds,'segment_count':len(dia['segments']),'embedding_dimension':len(embedding['embedding'])}
    started=perf_counter();sampling=asyncio.create_task(sample_gpu())
    try:
        async with httpx.AsyncClient(trust_env=False,timeout=240) as http:
            lm=LocalLanguageModel(settings,http)
            for language,source in [('en',en),('pt-BR',pt)]:
                path=root/'assets/input-audio'/(language+'.wav');path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(source.read_bytes())
                cold={};t=perf_counter();await asr.prepare(language);cold['asr_prepare_seconds']=perf_counter()-t
                t=perf_counter();await speech.prepare(language);cold['tts_prepare_seconds']=perf_counter()-t
                local_config=copy.deepcopy(config);local_config['preferences'].update(language=language,max_words=55,max_sentences=3,temperature=.4)
                question='What do you pay for escorting the wagon?' if language=='en' else 'Qual é o pagamento para escoltar a carroça?'
                async def reply():return ''.join([part async for part in lm.stream(local_config,[],question)])
                for model in ('resnet34','campp'):
                    speaker=ProcessSpeakerEngine(replace(settings,speaker_model=model));t=perf_counter();await speaker.prepare();cold_speaker=perf_counter()-t
                    baseline=await timed(identify(path));pid=speaker.metadata['pid'];rows=[];before_cpu=cpu_seconds(pid)
                    condition_started=perf_counter()
                    for repetition in range(repetitions):
                        snapshot=SpeechSnapshot.model_validate({**voice,'language':language,'job_id':str(uuid4()),'context':None,'text':('Ten gold pieces each, on safe delivery.' if language=='en' else 'Dez peças de ouro por pessoa, na entrega segura.'),'spoken_text':('Ten gold pieces each, on safe delivery.' if language=='en' else 'Dez peças de ouro por pessoa, na entrega segura.')})
                        start=perf_counter();identified,transcribed,generated,reasoned=await asyncio.gather(timed(identify(path)),timed(asr.transcribe_detailed(path,language)),timed(speech.synthesize(snapshot,progress)),timed(reply()))
                        samples,rate=sf.read(root/generated['value']['artifact']);assert len(samples)>rate*.2 and np.isfinite(samples).all() and float(np.sqrt(np.mean(samples**2)))>.00001
                        assert transcribed['value']['words'] and reasoned['value'].strip()
                        rows.append({'repetition':repetition,'wall_seconds':perf_counter()-start,'speaker_total_seconds':identified['seconds'],**identified['value'],'asr_seconds':transcribed['seconds'],'asr_words':len(transcribed['value']['words']),'tts_seconds':generated['seconds'],'audio_seconds':len(samples)/rate,'lm_seconds':reasoned['seconds'],'speaker_memory':working_set(pid)})
                        print(json.dumps({'language':language,'model':model,'repetition':repetition,'wall_seconds':rows[-1]['wall_seconds'],'speaker_seconds':rows[-1]['speaker_total_seconds']}),flush=True)
                    after_cpu=cpu_seconds(pid);elapsed=perf_counter()-condition_started
                    report['conditions'][language+':'+model]={'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_duration_seconds':sf.info(path).duration,'speaker_metadata':speaker.metadata,'cold_language_engines':cold,'cold_speaker_prepare_seconds':cold_speaker,'resident_idle_baseline':baseline['value'],'measurements':rows,'sample_p95_embed_seconds':float(np.percentile([r['embed_seconds'] for r in rows],95)),'sample_p95_diarize_seconds':float(np.percentile([r['diarize_seconds'] for r in rows],95)),'sample_p95_speaker_total_seconds':float(np.percentile([r['speaker_total_seconds'] for r in rows],95)),'cpu_seconds':None if before_cpu is None or after_cpu is None else after_cpu-before_cpu,'cpu_wall_seconds':elapsed,'peak_speaker_memory':working_set(pid)}
                    (root/'report.json').write_text(json.dumps(report,indent=2),'utf-8');await speaker.stop();speaker=None
                # Release actual owned GPU workers between languages, avoiding
                # retaining both Chatterbox variants during the second prepare.
                await asr.stop();await speech.stop()
        report['passed']=True
    except Exception as exc:
        report['error']=str(exc);raise
    finally:
        if speaker:await speaker.stop()
        await asr.stop();await speech.stop();stop.set()
        if sampling:await sampling
        report['gpu_after_release']=gpu_info();report['owned_workers_stopped']=True
        (root/'report.json').write_text(json.dumps(report,indent=2),'utf-8');print(root,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--repetitions',type=int,default=6);args=parser.parse_args()
    if not 3<=args.repetitions<=30:parser.error('Use 3–30 finite repetitions per condition.')
    asyncio.run(run(args.repetitions))
