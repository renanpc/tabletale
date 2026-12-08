"""Real CUDA prefix/tail verification in private staging; restores live speech."""
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from time import perf_counter
from uuid import uuid4
import httpx
import numpy as np
import soundfile as sf
from rpg_platform.config import ROOT,Settings
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.voice_models import SpeechSnapshot

ENGLISH='I need reliable escorts to take my wagon safely to Phandalin. The cargo must arrive intact, and each of you will receive ten gold pieces upon delivery. My brothers are waiting for me, so I must leave ahead of you. Are you willing to take the job?'
PORTUGUESE='Preciso de escoltas para levar minha carroça em segurança até Phandalin. Cada um receberá dez moedas de ouro ao entregar a carga. Vocês aceitam o trabalho?'


async def main():
    actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix='buffered-qwen-',dir=ROOT/'work'))
    (ROOT/'work/buffered-qwen-current.txt').write_text(str(folder),encoding='utf-8')
    with sqlite3.connect('file:'+(actual.data_dir/'platform.sqlite3').as_posix()+'?mode=ro',uri=True) as db:
        row=db.execute("SELECT snapshot_json FROM speech_jobs WHERE state='completed' AND json_extract(metadata_json,'$.engine')='qwen3' ORDER BY created_at DESC LIMIT 1").fetchone()
    original=SpeechSnapshot.model_validate_json(row[0]);reference=folder/'assets/voice-references'/(original.reference_sha256+'.wav');reference.parent.mkdir(parents=True)
    shutil.copy2(original.reference_path,reference)
    # A disposable copy adds only a reproducible test seed. Production code and
    # sampling settings are unchanged; both modes use the same codec sequence.
    source=(ROOT/'backend/rpg_platform/qwen_runtime.py').read_text(encoding='utf-8')
    source=source.replace('import sys','import sys\nsys.path.insert(0,'+repr(str(ROOT/'backend/rpg_platform'))+')')
    source=source.replace("options=generation_options(text,snapshot['language'],args.device)","torch.manual_seed(20261205)\n            options=generation_options(text,snapshot['language'],args.device)")
    runtime=folder/'seeded_runtime.py';runtime.write_text(source,encoding='utf-8')
    class Engine(ProcessSpeechEngine):
        def runtime_for(self,command):
            kind,python,path,args=super().runtime_for(command);return kind,python,runtime,args
    engine=Engine(replace(actual,data_dir=folder));snapshot=original.model_copy(update={'context':None,'reference_path':str(reference)})
    report={'folder':str(folder),'samples':[],'production_choices_changed':False}
    async def progress(phase):pass
    async with httpx.AsyncClient(base_url='http://127.0.0.1:'+str(actual.port),trust_env=False,timeout=60) as client:
        async def idle():
            response=await client.get('/api/coordinator/state',params={'client_id':str(uuid4())});response.raise_for_status();worker=response.json()['worker']
            speech=(await client.get('/api/speech/status')).json()
            assert not any(worker.get(k) for k in ('running_turn','queued','recording_running','recordings_queued')) and not speech['running_job'] and not speech['queued'],'Live platform became occupied; test stopped.'
        await idle();released=False
        try:
            response=await client.post('/api/speech/release');response.raise_for_status();released=True
            await engine.prepare_voice(snapshot)
            cases=[('en',ENGLISH,False),('en',ENGLISH,True),('pt-BR',PORTUGUESE,False),('pt-BR',PORTUGUESE,True),('en',ENGLISH+' '+ENGLISH+' '+ENGLISH,True)]
            full={}
            for language,text,streaming in cases:
                await idle();snap=snapshot.model_copy(update={'job_id':uuid4(),'language':language,'text':text,'spoken_text':text});started=perf_counter();pieces=[]
                async def piece(item):pieces.append({**item,'ready_seconds':perf_counter()-started})
                result=await engine._execute({'op':'synthesize','stream':streaming,'snapshot':snap.model_dump(mode='json')},progress,on_piece=piece if streaming else None)
                total=perf_counter()-started;wave,rate=sf.read(folder/result['artifact'],dtype='int16');assert np.isfinite(wave).all() and len(wave)>0
                entry={'language':language,'characters':len(text),'streaming':streaming,'seconds':total,'audio_seconds':len(wave)/rate,'first_audio_seconds':pieces[0]['ready_seconds'] if pieces else total,'artifact':str(folder/result['artifact']),'metadata':result['metadata']}
                if not streaming:full[language]=wave
                else:
                    assert pieces and pieces[-1]['final'] and not any(p['final'] for p in pieces[:-1])
                    chunks=[sf.read(folder/p['artifact'],dtype='int16')[0] for p in pieces]
                    np.testing.assert_array_equal(np.concatenate(chunks),wave)
                    assert len(chunks[-1])>0
                    # Model a 750ms browser startup buffer. Downloads/actual
                    # browser scheduling are exercised separately in Chrome.
                    duration=0;begin=None;end=0;gaps=[]
                    for p,chunk in zip(pieces,chunks):
                        duration+=len(chunk)/rate
                        if begin is None:
                            if duration<.75 and not p['final']:continue
                            begin=p['ready_seconds'];end=begin+duration
                        else:
                            if p['ready_seconds']>end:gaps.append(p['ready_seconds']-end)
                            end=max(end,p['ready_seconds'])+len(chunk)/rate
                    assert not gaps,('Producer cannot keep playback buffered',gaps)
                    entry.update(piece_count=len(chunks),piece_frames=[len(c) for c in chunks],piece_ready_seconds=[p['ready_seconds'] for p in pieces],startup_seconds=begin,producer_underruns=0,all_pcm_samples_preserved=True)
                    if text in {ENGLISH,PORTUGUESE}:
                        baseline=full[language];assert len(baseline)==len(wave),'Streaming changed reply duration.'
                        entry['full_clip_correlation']=float(np.corrcoef(baseline,wave)[0,1])
                report['samples'].append(entry);(folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
                print(json.dumps({k:entry[k] for k in ('language','characters','streaming','seconds','audio_seconds','first_audio_seconds')}),flush=True)
            report['passed']=True
        finally:
            await engine.stop()
            if released:
                response=await client.post('/api/speech/prepare',params={'character_id':str(original.character_id)});response.raise_for_status()
                for _ in range(120):
                    state=(await client.get('/api/speech/status')).json()
                    if state['state'] in {'ready','failed'}:break
                    await asyncio.sleep(.5)
                assert state['state']=='ready','Live voice preparation did not recover.'
                report['live_speech_restored']=True
            (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('BUFFERED_QWEN_VERIFIED',folder,flush=True)


if __name__=='__main__':asyncio.run(main())
