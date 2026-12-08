"""Final manifest/content and tested-runtime-source audit, without modifying data."""
import hashlib
import json
from pathlib import Path
import re
import zipfile
from rpg_platform import __version__
from rpg_platform.config import ROOT

def sha(data):return hashlib.sha256(data).hexdigest()
def main():
    path=ROOT/'releases'/f'rpg-platform-{__version__}.zip';fresh=json.loads((ROOT/'docs/reports/milestone-06-fresh-setup.json').read_text('utf-8'));broken=[]
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist();manifest=json.loads(archive.read('release-manifest.json'))
        assert manifest['application_version']==__version__ and manifest['schema_version']==8
        assert set(names)=={'release-manifest.json',*manifest['files']}
        for name,value in manifest['files'].items():
            assert sha(archive.read(name))==value==sha((ROOT/name).read_bytes()),name
            assert not set(Path(name).parts)&{'.venv','.speech-venv','node_modules','data','work','__pycache__'}
            assert name!='settings.toml' and not name.endswith(('.safetensors','.pt','.sqlite3','.rpgbackup'))
        for name,value in fresh['tested_runtime_sources'].items():assert manifest['files'][name]==value,('untested runtime change',name)
    for doc in [ROOT/'README.md',*(ROOT/'docs').rglob('*.md')]:
        for target in re.findall(r'\]\(([^)]+)\)',doc.read_text('utf-8')):
            if target.startswith(('http:','https:','#','mailto:')):continue
            if not (doc.parent/target.split('#')[0]).exists():broken.append((doc.relative_to(ROOT).as_posix(),target))
    assert not broken,broken
    report={'version':__version__,'bundle':str(path),'bytes':path.stat().st_size,'sha256':sha(path.read_bytes()),'manifest_files':len(manifest['files']),'tested_runtime_sources_match':len(fresh['tested_runtime_sources']),'all_source_and_archive_hashes_match':True,'user_data_settings_credentials_models_excluded':True,'missing_documentation_links':broken}
    (ROOT/'docs/reports/milestone-06-bundle.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
