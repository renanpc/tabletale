"""Verified source/frontend release with explicit account/acoustic test limits."""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4
import zipfile
from rpg_platform import __version__
from rpg_platform.config import ROOT
from rpg_platform.database import MIGRATIONS


def sha(raw):return hashlib.sha256(raw).hexdigest()


def build(frontend,destination=None):
    frontend=Path(frontend).resolve()
    if not frontend.is_relative_to(ROOT) or not (frontend/'index.html').is_file():raise ValueError('Use a built frontend inside this workspace.')
    files={}
    for folder in ('backend/rpg_platform','frontend/src','frontend/e2e','frontend/public','tests','tools'):
        for path in (ROOT/folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix not in {'.pyc','.log','.wav','.mp3','.onnx','.pt','.safetensors'}:files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    for path in (ROOT/'docs').rglob('*.md'):files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    for path in frontend.rglob('*'):
        if path.is_file():files['frontend/dist/'+path.relative_to(frontend).as_posix()]=path.read_bytes()
    for path in ROOT.iterdir():
        if path.is_file() and (path.suffix in {'.ps1','.lock'} or path.name in {'README.md','CONTRIBUTING.md','LICENSE','NOTICE','pyproject.toml','.python-version','.node-version','settings.example.toml'}):files[path.name]=path.read_bytes()
    for path in (ROOT/'frontend').iterdir():
        if path.is_file() and path.suffix in {'.json','.ts','.html'}:files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    forbidden={'data','work','models','node_modules','__pycache__','.venv','.qwen-fast-venv','.qwen-tts-venv','.speaker-venv','.kokoro-venv','.separation-venv','.ecapa-venv'}
    for name in files:
        if set(Path(name).parts)&forbidden or name=='settings.toml' or name.endswith(('.sqlite3','.rpgbackup','.pem','.cer','.key')):raise ValueError('Runtime/private file in release: '+name)
    required={'backend/rpg_platform/model_providers/basalt.py','backend/rpg_platform/model_providers/llama_cpp.py','backend/rpg_platform/model_providers/openai.py','backend/rpg_platform/model_providers/anthropic.py','backend/rpg_platform/model_providers/ollama_cloud.py','frontend/src/components/ModelConnections.tsx','tools/provider_live_probe.py','docs/model-configuration-ui.md'}
    if not required<=files.keys():raise ValueError('Required provider release files missing.')
    manifest={'application_version':__version__,'schema_version':len(MIGRATIONS),'channel':'model-providers','implemented_milestones':['MP-01','MP-02','MP-03','MP-04','MP-05','MP-06'],
              'providers':{'lm_studio':['local'],'llama_cpp':['local'],'basalt':['local'],'ollama':['local','cloud'],'openai':['cloud'],'anthropic':['cloud']},
              'actual_cloud_generation':'Requires configured accounts and explicit billable-test scope; see MP-06 verification.',
              'speaker_room_qualification':'Actual-player acoustic calibration/overlap/echo and physical-phone qualification remain separate; no accuracy claim.',
              'user_data_settings_credentials_biometrics_weights_included':False,'files':{name:sha(raw) for name,raw in sorted(files.items())}}
    target=Path(destination).resolve() if destination else ROOT/'releases'/f'rpg-platform-model-providers-schema{len(MIGRATIONS)}-{uuid4().hex[:12]}.zip'
    if not target.is_relative_to(ROOT) or target.exists():raise ValueError('Choose a new release path inside this workspace; existing releases are never replaced.')
    target.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as archive:
        for name,raw in sorted(files.items()):archive.writestr(name,raw)
        archive.writestr('release-manifest.json',json.dumps(manifest,indent=2))
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None and set(archive.namelist())=={*files,'release-manifest.json'}
        for name,value in manifest['files'].items():assert sha(archive.read(name))==value
    report={'passed':True,'bundle':str(target),'sha256':sha(target.read_bytes()),'bytes':target.stat().st_size,'file_count':len(files),'schema_version':len(MIGRATIONS),'archive_hashes_verified':True,'private_runtime_files_excluded':True}
    target.with_suffix('.json').write_text(json.dumps(report,indent=2),encoding='utf-8');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--frontend-dir',required=True,type=Path);parser.add_argument('--destination',type=Path);args=parser.parse_args();print(json.dumps(build(args.frontend_dir,args.destination),indent=2))
