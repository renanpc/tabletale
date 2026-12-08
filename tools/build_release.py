"""Bundle source, built UI, locks and docs; exclude user data and model weights."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import zipfile
from rpg_platform import __version__
from rpg_platform.config import ROOT,Settings
from rpg_platform.database import MIGRATIONS

def main():
    files=[]
    for folder in ('backend/rpg_platform','frontend/src','frontend/dist','docs','tests','tools'):
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
    files.extend(p for p in ROOT.iterdir() if p.is_file() and (p.suffix in {'.ps1','.lock'} or p.name in {'README.md','CONTRIBUTING.md','LICENSE','NOTICE','pyproject.toml','.python-version','.node-version','settings.example.toml'}))
    files.extend(p for p in (ROOT/'frontend').iterdir() if p.is_file() and p.suffix in {'.json','.ts','.html'})
    # This post-build checksum report cannot include its own bundle hash.
    files=[p for p in files if p.relative_to(ROOT).as_posix()!='docs/reports/milestone-06-bundle.json']
    # Reports can describe local test paths, but no database, voice or model files are bundled.
    manifest={'application_version':__version__,'schema_version':len(MIGRATIONS),'python':platform.python_version(),'backend_dependencies':{name:importlib.metadata.version(name) for name in ('fastapi','uvicorn','httpx','pydantic','Pillow','numpy','scipy','soundfile','setuptools')},'frontend':json.loads((ROOT/'frontend/package.json').read_text('utf-8')),'models':{'llm':'Existing local model in LM Studio; selected in settings','recognition':'Systran/faster-distil-whisper-large-v3 (distil-large-v3), cached locally','speech':'ResembleAI/chatterbox-turbo, cached locally','weights_included':False},'exclusions':['user data','settings.toml','credentials','Python environments','node_modules','model weights','launcher ownership tokens'],'files':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}}
    release=ROOT/'releases';release.mkdir(exist_ok=True);path=release/f'rpg-platform-{__version__}.zip'
    manifest['models']['recognition_portuguese']='mobiuslabsgmbh/faster-whisper-large-v3-turbo, cached locally'
    manifest['models']['speech_portuguese']='ResembleAI/chatterbox multilingual, cached locally; inference language pt, Brazilian accent from reference'
    manifest['models']['tested_lm_studio_model']=Settings.load().lm_studio_model
    manifest['speech_runtime_locks']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ('requirements-speech.lock','requirements-transcription.lock')}
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as archive:
        for p in sorted(set(files)):archive.write(p,p.relative_to(ROOT).as_posix())
        archive.writestr('release-manifest.json',json.dumps(manifest,indent=2))
    (release/f'rpg-platform-{__version__}-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps({'path':str(path),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'files':len(files)},indent=2))
if __name__=='__main__':main()
