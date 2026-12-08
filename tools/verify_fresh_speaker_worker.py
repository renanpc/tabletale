"""Install the optional CPU runtime in a fresh preview using verified cached weights."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

from rpg_platform.config import ROOT
from rpg_platform.speaker_catalog import MODELS,VAD,SEGMENTATION_ARCHIVE,SEGMENTATION_FILES


def main(folder):
    folder=Path(folder).resolve();assert folder.is_relative_to(ROOT/'work') and (folder/'report.json').is_file()
    assert json.loads((folder/'report.json').read_text('utf-8'))['passed'];app=folder/'app';assert (app/'release-manifest.json').is_file()
    artifacts={m['filename']:m['sha256'] for m in MODELS.values()};artifacts[VAD['filename']]=VAD['sha256'];artifacts[SEGMENTATION_ARCHIVE['filename']]=SEGMENTATION_ARCHIVE['sha256'];artifacts.update({'segmentation/'+name:value for name,value in SEGMENTATION_FILES.items()})
    for name,value in artifacts.items():
        raw=(ROOT/'models/speaker'/name).read_bytes();assert hashlib.sha256(raw).hexdigest()==value
        target=app/'models/speaker'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    assert not (app/'.speaker-venv').exists(),'Use a fresh optional runtime, not an already installed copy.'
    env={**os.environ,'RPG_DATA_DIR':str(app/'data'),'RPG_SPEAKER_PYTHON':str(app/'.speaker-venv/Scripts/python.exe')};start=perf_counter()
    with (folder/'setup-speaker.ps1.log').open('w',encoding='utf-8') as stream:result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(app/'setup-speaker.ps1'),'-CompareModels','-Segmentation'],cwd=app,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=300,creationflags=0x08000000)
    assert result.returncode==0,'Fresh speaker setup failed; see its local log.'
    setup_seconds=perf_counter()-start;source=app/'data/assets/speaker-validation/synthetic-smoke.wav';source.parent.mkdir(parents=True,exist_ok=True);source.write_bytes((ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav').read_bytes())
    code='''import asyncio,json
from pathlib import Path
from rpg_platform.config import Settings
from rpg_platform.speaker_engine import ProcessSpeakerEngine
async def main():
    settings=Settings.load();engine=ProcessSpeakerEngine(settings)
    try:
        await engine.prepare();result=await engine.embed(settings.data_dir/'assets/speaker-validation/synthetic-smoke.wav');assert result['eligible'] and result['metadata']['provider']=='cpu' and len(result['embedding'])==256
        dia=await engine.diarize(settings.data_dir/'assets/speaker-validation/synthetic-smoke.wav');assert dia['segments'] and dia['sample_count']>0
        print(json.dumps({'provider':result['metadata']['provider'],'dimension':len(result['embedding']),'threads':result['metadata']['threads'],'segments':len(dia['segments']),'quality_claim':False}),flush=True)
    finally:await engine.stop()
asyncio.run(main())
'''
    result=subprocess.run([str(app/'.venv/Scripts/python.exe'),'-c',code],cwd=app,env=env,capture_output=True,text=True,timeout=100,creationflags=0x08000000);assert result.returncode==0,result.stdout+result.stderr
    output=json.loads(result.stdout.strip().splitlines()[-1]);report={'passed':True,'fresh_optional_environment':True,'setup_seconds':setup_seconds,'weights_from_verified_local_cache':True,'artifact_sha256':artifacts,'worker_smoke':output,'owned_worker_stopped':True,'source_is_player_corpus':False,'original_platform_and_prototype_untouched':True}
    (folder/'fresh-speaker-installation.json').write_text(json.dumps(report,indent=2),'utf-8');print(folder,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);args=parser.parse_args();main(args.folder)
