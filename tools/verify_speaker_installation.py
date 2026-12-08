"""Read-only installed artifact/runtime audit; no downloads or model loading."""
import hashlib
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from rpg_platform.config import ROOT,Settings
from rpg_platform.speaker_catalog import MODELS,VAD,SEGMENTATION_ARCHIVE,SEGMENTATION_FILES,MODEL_RELEASE,VAD_RELEASE


def main():
    settings=Settings.load();root=ROOT/'work'/('speaker-installation-'+uuid4().hex);root.mkdir()
    versions={}
    for line in (ROOT/'requirements-speaker.lock').read_text('utf-8').splitlines():
        if line.strip() and not line.startswith('#'):
            name,version=line.strip().split('==');versions[name]=version
    code='import json,importlib.metadata as m;print(json.dumps({name:m.version(name) for name in '+repr(list(versions))+'}))'
    result=subprocess.run([str(settings.speaker_python),'-c',code],check=True,capture_output=True,text=True,creationflags=0x08000000)
    installed=json.loads(result.stdout);assert installed==versions,{'expected':versions,'installed':installed}
    artifacts=[]
    def artifact(relative,expected,source,license):
        path=ROOT/relative;actual=hashlib.sha256(path.read_bytes()).hexdigest()
        assert actual==expected,'Installed artifact hash differs: '+relative
        artifacts.append({'path':relative,'bytes':path.stat().st_size,'sha256':actual,'source':source,'license':license})
    for model in MODELS.values():artifact('models/speaker/'+model['filename'],model['sha256'],MODEL_RELEASE+model['filename'],model['license'])
    artifact('models/speaker/'+VAD['filename'],VAD['sha256'],VAD_RELEASE+VAD['filename'],VAD['license'])
    archive=SEGMENTATION_ARCHIVE
    artifact('models/speaker/'+archive['filename'],archive['sha256'],archive['release']+archive['filename'],'Bundled MIT license, Copyright 2022 CNRS; separate from embedding model licenses.')
    for name,sha in SEGMENTATION_FILES.items():artifact('models/speaker/segmentation/'+name,sha,archive['release']+archive['filename'],'Bundled MIT license, Copyright 2022 CNRS.')
    report={'passed':True,'operation':'read-only installed local files and isolated package metadata; no downloads/model loading/settings changes','configured_model':settings.speaker_model,'configured_threads':settings.speaker_threads,'configured_queue_limit':settings.speaker_queue_limit,'runtime_lock_sha256':hashlib.sha256((ROOT/'requirements-speaker.lock').read_bytes()).hexdigest(),'installed_versions':installed,'artifacts':artifacts,'license_reference':'docs/reports/milestone-08-verification.md and docs/features/speaker-aware-conversations/models-and-decisions.md; runtime code and pretrained weight licenses are distinct. Catalog declarations and bundled text are preserved; this is not a new independent legal assessment.'}
    (root/'report.json').write_text(json.dumps(report,indent=2),'utf-8');print(root,flush=True)


if __name__=='__main__':main()
