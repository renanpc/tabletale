"""Loopback-only isolated validation host; never part of production API."""
import argparse
import asyncio
import copy
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import Depends,Header,HTTPException
import numpy as np
import soundfile as sf
import uvicorn

from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from rpg_platform.recording_analysis import normalize_source
from rpg_platform.voice_models import SpeechSnapshot


def build(folder,port):
    folder=Path(folder).resolve();assert folder.is_relative_to(ROOT/'work') and (folder/'probe-config.json').is_file()
    private=json.loads((folder/'probe-config.json').read_text('utf-8'));settings=replace(Settings.load(),data_dir=folder,port=port)
    app=create_app(settings);traces=[];backgrounds={};epoch=perf_counter();instrumented=False
    async def guard(x_probe_key:str=Header(default='')):
        if not x_probe_key or x_probe_key!=os.environ['RPG_CAPTURE_PROBE_KEY']:raise HTTPException(403,'Private validation fixture only.')
    def trace(kind,method):
        async def measured(*args,**kwargs):
            row={'id':str(uuid4()),'kind':kind,'start':perf_counter()-epoch};traces.append(row)
            try:return await method(*args,**kwargs)
            except BaseException as exc:row['error']=type(exc).__name__+': '+str(exc);raise
            finally:row['end']=perf_counter()-epoch;row['seconds']=row['end']-row['start']
        return measured
    def instruments():
        nonlocal instrumented
        if instrumented:return
        c=app.state.coordinator;s=app.state.speakers.engine
        c.transcriber.transcribe_detailed=trace('asr',c.transcriber.transcribe_detailed)
        s.diarize=trace('diarize',s.diarize);s.embed=trace('embedding',s.embed)
        instrumented=True
    def counts():
        with app.state.db.connect() as db:return {t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('recordings','recording_analyses','input_groups','conversation_turns','identity_events','speaker_profiles','speaker_enrollments','speaker_calibrations','npc_contacts')}
    @app.get('/probe/state',dependencies=[Depends(guard)])
    def state():
        c=app.state.coordinator
        def engine(e):return {'pid':e.process.pid if e.process else None,'returncode':e.process.returncode if e.process else None,'busy':e.lock.locked(),'metadata':e.metadata,'state':e.state}
        return {'root':str(folder),'host_pid':os.getpid(),'at':perf_counter()-epoch,'running_recording':c.recording_running,'recording_tasks':list(c.recording_tasks),'speaker_pending':app.state.speakers.pending,'asr':engine(c.transcriber),'speaker':engine(app.state.speakers.engine),'speech':engine(app.state.speech.engine),'counts':counts(),'traces':traces[-200:]}
    @app.post('/probe/network-check',dependencies=[Depends(guard)])
    async def network_check():
        import socket
        assert getattr(socket,'rpg_local_only',False),'The isolated network guard is not installed; no external request attempted.'
        checks=0
        for operation in (lambda:socket.getaddrinfo('probe.invalid',9),lambda:socket.socket().connect(('203.0.113.1',9))):
            try:operation()
            except PermissionError:checks+=1
        assert checks==2;return {'dns_and_connect_denied_locally':True}
    @app.post('/probe/prepare/{language}',dependencies=[Depends(guard)])
    async def prepare(language:str):
        if language not in {'en','pt-BR'}:raise HTTPException(422,'Unknown fixture language.')
        instruments();started=perf_counter();await app.state.coordinator.transcriber.prepare(language);await app.state.speakers.prepare()
        capture={'id':'probe-'+language,'input_path':'assets/input-audio/probe-'+language+'.wav'};source=await asyncio.to_thread(normalize_source,folder,capture)
        warm=await app.state.coordinator.transcriber.transcribe_detailed(source['path'],language);await app.state.speakers.engine.diarize(source['path'])
        return {'prepare_and_warm_seconds':perf_counter()-started,'baseline_source_sha256':source['source_sha256'],'normalized_sha256':source['normalized_sha256'],'normalized_samples':source['sample_count'],'words':len(warm['words'])}
    @app.post('/probe/baseline/{language}',dependencies=[Depends(guard)])
    async def baseline(language:str):
        path=folder/'assets/input-audio'/('probe-'+language+'.normalized.wav')
        if language not in {'en','pt-BR'} or not path.is_file():raise HTTPException(422,'Prepare fixture first.')
        start=perf_counter();value=await app.state.coordinator.transcriber.transcribe_detailed(path,language)
        return {'seconds':perf_counter()-start,'words':len(value['words']),'sample_count':value['sample_count']}
    @app.post('/probe/prepare-speech/{language}',dependencies=[Depends(guard)])
    async def prepare_speech(language:str):
        start=perf_counter();await app.state.speech.engine.prepare(language);return {'seconds':perf_counter()-start}
    @app.post('/probe/contend/{activation_id}/{language}',dependencies=[Depends(guard)])
    async def contend(activation_id:str,language:str):
        if any(not task.done() for group in backgrounds.values() for task in group):raise HTTPException(409,'Wait for existing probe operations.')
        with app.state.db.connect() as db:config=app.state.conversations._activation(db,activation_id)['config']
        config=copy.deepcopy(config);config['preferences'].update(language=language,max_words=55,max_sentences=3,temperature=.4)
        phrase='Ten gold pieces each, on safe delivery.' if language=='en' else 'Dez peças de ouro por pessoa, na entrega segura.'
        voice=SpeechSnapshot.model_validate({**private['voice'],'job_id':str(uuid4()),'context':None,'language':language,'text':phrase,'spoken_text':phrase})
        async def progress(phase):pass
        async def speak():
            r=await app.state.speech.engine.synthesize(voice,progress);samples,rate=sf.read(folder/r['artifact']);assert np.isfinite(samples).all() and len(samples)>rate*.2 and float(np.sqrt(np.mean(samples**2)))>.00001
            return {'audio_seconds':len(samples)/rate}
        async def reason():
            question='What is the escort pay?' if language=='en' else 'Qual é o pagamento da escolta?'
            result=''.join([part async for part in app.state.coordinator.language.stream(config,[],question)]);assert result.strip();return {'reply_characters':len(result)}
        key=str(uuid4());backgrounds[key]=[asyncio.create_task(trace('background-tts',speak)()),asyncio.create_task(trace('background-lm',reason)())]
        await asyncio.sleep(0);return {'id':key,'at':perf_counter()-epoch}
    @app.post('/probe/wait/{key}',dependencies=[Depends(guard)])
    async def wait(key:str):
        if key not in backgrounds:raise HTTPException(404,'Unknown probe operation.')
        results=await asyncio.gather(*backgrounds[key]);return {'results':results,'at':perf_counter()-epoch}
    @app.post('/probe/release',dependencies=[Depends(guard)])
    async def release():
        if app.state.coordinator.recording_tasks:raise HTTPException(409,'Wait for recordings.')
        await app.state.coordinator.transcriber.stop();await app.state.speakers.engine.stop();await app.state.speech.engine.stop();return {'released':True}
    @app.post('/probe/kill/{name}',dependencies=[Depends(guard)])
    async def kill(name:str):
        engine={'asr':app.state.coordinator.transcriber,'speaker':app.state.speakers.engine}.get(name)
        if engine is None or engine.process is None or engine.process.returncode is not None:raise HTTPException(409,'No live owned fixture worker.')
        process=engine.process;busy=engine.lock.locked();pid=process.pid
        killer=await asyncio.create_subprocess_exec('taskkill.exe','/PID',str(pid),'/T','/F',stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL,creationflags=0x08000000)
        assert await killer.wait()==0;await asyncio.wait_for(process.wait(),15)
        return {'pid':pid,'was_busy':busy,'returncode':process.returncode,'at':perf_counter()-epoch}
    @app.post('/probe/shutdown',dependencies=[Depends(guard)])
    async def shutdown():
        async def finish():
            await asyncio.sleep(.1)
            for group in backgrounds.values():await asyncio.gather(*group,return_exceptions=True)
            app.state.probe_server.should_exit=True
        asyncio.create_task(finish());return {'stopping':True}
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('port',type=int);args=parser.parse_args()
    app=build(args.folder,args.port);server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=args.port,log_level='warning'));app.state.probe_server=server;server.run()
