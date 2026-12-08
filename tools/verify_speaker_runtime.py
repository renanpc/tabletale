"""CPU/runtime smoke benchmark only; never estimates person recognition accuracy."""
import argparse
import asyncio
import ctypes
from ctypes import wintypes
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
import soundfile as sf

from rpg_platform.config import ROOT, Settings
from rpg_platform.speaker_engine import ProcessSpeakerEngine


def working_set(pid):
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(name,ctypes.c_size_t) for name in ('peak_working_set','working_set','peak_paged','paged','peak_nonpaged','nonpaged','pagefile','peak_pagefile')]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True);psapi=ctypes.WinDLL('psapi',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE];psapi.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
    handle=kernel.OpenProcess(0x410,False,pid)
    if not handle:return None
    try:
        counters=Counters();counters.cb=ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(handle,ctypes.byref(counters),counters.cb):return None
        return {'resident_bytes':counters.working_set,'peak_resident_bytes':counters.peak_working_set}
    finally:kernel.CloseHandle(handle)


async def main():
    parser=argparse.ArgumentParser();parser.add_argument('--smoke-source',type=Path,required=True);args=parser.parse_args()
    root=ROOT/'work'/('speaker-runtime-'+uuid4().hex);folder=root/'assets/speaker-validation';folder.mkdir(parents=True)
    samples,rate=sf.read(args.smoke_source,dtype='float32',always_2d=True);samples=samples.mean(axis=1)
    paths=[]
    for duration in (2,5,10):
        path=folder/f'{duration}.wav';sf.write(path,samples[:rate*duration],rate);paths.append(path)
    quiet=folder/'silence.wav';sf.write(quiet,np.zeros(rate*4),rate)
    report={'scope':'runtime_smoke_only','source_sha256':hashlib.sha256(args.smoke_source.read_bytes()).hexdigest(),'source_is_player_corpus':False,'recognition_accuracy_measured':False,'conditions':'Models run sequentially on CPU; LM Studio remains loaded, STT/TTS idle. No live contention claim.','models':{}}
    for model in ('resnet34','campp'):
        engine=ProcessSpeakerEngine(replace(Settings.load(),data_dir=root,speaker_model=model))
        try:
            start=perf_counter();await engine.prepare();cold=perf_counter()-start;metadata=engine.metadata
            measured=[]
            for path in paths:
                for repetition in range(10):
                    start=perf_counter();result=await engine.embed(path);elapsed=perf_counter()-start
                    assert result['metadata']['provider']=='cpu' and result['metadata']['dimension']==(256 if model=='resnet34' else 512)
                    assert result['eligible'],result
                    measured.append({'duration':int(path.stem),'wall_seconds':elapsed,'compute_seconds':result['elapsed_seconds'],'windows':len(result['windows'])})
            rejected=await engine.embed(quiet);assert not rejected['eligible']
            # A stopped worker is recoverable on its next prepare.
            memory=working_set(metadata['pid']);await engine.stop();await engine.prepare();assert engine.metadata['pid']!=metadata['pid']
            report['models'][model]={'metadata':metadata,'cold_prepare_seconds':cold,'memory':memory,'measurements':measured,'warm_p95_seconds':float(np.percentile([m['wall_seconds'] for m in measured],95)),'silence_reason':rejected['reason'],'stop_and_restart_passed':True}
            (root/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(json.dumps({model:{k:v for k,v in report['models'][model].items() if k not in ('measurements','metadata')}},ensure_ascii=True),flush=True)
        finally:await engine.stop()
    (root/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(root,flush=True)


if __name__=='__main__':asyncio.run(main())
