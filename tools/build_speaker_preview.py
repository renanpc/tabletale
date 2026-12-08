"""Build a separate, explicitly unqualified speaker preview; preserve archived releases."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
from uuid import uuid4
import zipfile

from rpg_platform import __version__
from rpg_platform.config import ROOT
from rpg_platform.database import MIGRATIONS
from rpg_platform.speaker_catalog import MODELS,VAD,SEGMENTATION_ARCHIVE,SEGMENTATION_FILES
from rpg_platform.speaker_matching import CALIBRATION_PROTOCOL


def sha(raw):return hashlib.sha256(raw).hexdigest()


def build(frontend):
    frontend=Path(frontend).resolve();assert frontend.is_relative_to(ROOT) and (frontend/'index.html').is_file()
    files={}
    for folder in ('backend/rpg_platform','frontend/src','frontend/e2e','frontend/public','docs','tests','tools'):
        for path in (ROOT/folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    for path in frontend.rglob('*'):
        if path.is_file():files['frontend/dist/'+path.relative_to(frontend).as_posix()]=path.read_bytes()
    for path in ROOT.iterdir():
        if path.is_file() and (path.suffix in {'.ps1','.lock'} or path.name in {'README.md','CONTRIBUTING.md','LICENSE','NOTICE','pyproject.toml','.python-version','.node-version','settings.example.toml'}):files[path.name]=path.read_bytes()
    for path in (ROOT/'frontend').iterdir():
        if path.is_file() and path.suffix in {'.json','.ts','.html'}:files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    forbidden={'.venv','.speaker-venv','.speech-venv','node_modules','data','work','models','__pycache__'}
    for name in files:
        assert not set(Path(name).parts)&forbidden,name
        assert name!='settings.toml' and not name.endswith(('.safetensors','.pt','.sqlite3','.rpgbackup','.wav','.mp3','.onnx')),name
    assert all(name in files for name in ('setup-speaker.ps1','setup-portuguese.ps1','requirements-speaker.lock','frontend/e2e/capture-recoveries.mjs','docs/reports/speaker-feature-requirement-audit.md'))
    manifest={'application_version':__version__,'schema_version':len(MIGRATIONS),'channel':'speaker-preview','speaker_feature_release_qualified':False,'remaining_gates':'Actual-player enrollment/calibration/held-out corpus, room echo/acting/overlap, physical phone and sustained real-table/release qualification; see docs/reports/speaker-feature-requirement-audit.md.','python':platform.python_version(),'dependencies':{name:importlib.metadata.version(name) for name in ('fastapi','uvicorn','httpx','pydantic','Pillow','numpy','scipy','soundfile')},'speaker_artifact_catalog':{'embeddings':MODELS,'vad':VAD,'segmentation_archive':SEGMENTATION_ARCHIVE,'segmentation_files':SEGMENTATION_FILES},'models_included':False,'user_data_included':False,'settings_credentials_and_biometrics_included':False,'files':{name:sha(raw) for name,raw in sorted(files.items())}}
    manifest['speaker_calibration_protocol']=CALIBRATION_PROTOCOL
    folder=ROOT/'releases';folder.mkdir(exist_ok=True);target=folder/f'rpg-platform-speaker-preview-schema{len(MIGRATIONS)}-{uuid4().hex[:12]}.zip';assert not target.exists()
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as archive:
        for name,raw in sorted(files.items()):archive.writestr(name,raw)
        archive.writestr('release-manifest.json',json.dumps(manifest,indent=2))
    with zipfile.ZipFile(target) as archive:
        assert set(archive.namelist())=={'release-manifest.json',*files}
        for name,value in manifest['files'].items():assert sha(archive.read(name))==value
    report={'passed':True,'bundle':str(target),'sha256':sha(target.read_bytes()),'bytes':target.stat().st_size,'file_count':len(files),'schema_version':len(MIGRATIONS),'channel':'speaker-preview','full_feature_qualified':False,'archive_hashes_verified':True,'weights_user_data_credentials_and_biometrics_excluded':True,'archived_0_7_0_bundle_untouched':True}
    (target.with_suffix('.json')).write_text(json.dumps(report,indent=2),'utf-8');print(json.dumps(report,indent=2),flush=True);return target


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--frontend-dir',type=Path,required=True);args=parser.parse_args();build(args.frontend_dir)
