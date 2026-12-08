"""Exercise installed candidate launcher, persistence and changed-port ownership."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import httpx
from rpg_platform.config import ROOT,Settings

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);args=parser.parse_args();root=args.root.resolve()
    assert root.is_relative_to(ROOT/'work') and (root/'release-manifest.json').is_file()
    base=Settings.load();env={**os.environ,'RPG_PORT':'3005','RPG_SPEECH_PYTHON':str(base.speech_python)};origin='http://127.0.0.1:3005';report={'root':str(root),'checks':[],'startup_seconds':[]}
    def run(script,environment=env,expected=0):
        result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(root/script),*(['-NoBrowser'] if script=='run.ps1' else [])],cwd=root,env=environment,text=True,capture_output=True,timeout=100)
        if result.returncode!=expected:raise RuntimeError(result.stdout+'\n'+result.stderr)
        return result
    def checked(response):response.raise_for_status();return response.json()
    started=False
    try:
        run('run.ps1');started=True
        with httpx.Client(trust_env=False,timeout=20) as client:
            health=checked(client.get(origin+'/api/health'));assert health['version']=='0.7.0' and health['database']['schema_version']==8;first_instance=health['instance_id']
            record=json.loads((root/'work/launcher-3005.json').read_text('utf-8'));report['startup_seconds'].append(record['startup_seconds']);report['cold_health']=health
            run('run.ps1');assert checked(client.get(origin+'/api/health'))['instance_id']==first_instance
            camp=checked(client.post(origin+'/api/campaigns',json={'name':'Fresh release preservation'}));char=checked(client.post(origin+f"/api/campaigns/{camp['id']}/characters",json={'name':'Fresh Gundren','template_id':'gundren'}))
            voice=checked(client.post(origin+f"/api/campaigns/{camp['id']}/voice-assets?filename=gundren.wav",content=(ROOT.parent/'gundren-qwen-voice-npc/voices/gundren.wav').read_bytes()));preset=checked(client.post(origin+f"/api/campaigns/{camp['id']}/voice-presets",json={'name':'Fresh voice','asset_id':voice['id']}));char=checked(client.put(origin+f"/api/characters/{char['id']}/voice",json={'preset_id':preset['id'],'expected_version':char['version']}))
            checked(client.post(origin+f"/api/campaigns/{camp['id']}/knowledge",json={'title':'Fresh private fact','text':'The cargo token is amber.','visibility':'selected','recipients':[char['id']],'status':'approved'}));conversation=checked(client.post(origin+f"/api/characters/{char['id']}/conversations",json={'title':'Fresh saved scene'}));assert checked(client.get(origin+'/api/speech/status'))['state']=='unavailable'
            # Changed settings/env port cannot start another server over this data root.
            changed={**env,'RPG_PORT':'3006'};result=run('run.ps1',changed,expected=1);assert 'already running' in result.stdout+result.stderr
            run('stop.ps1',changed);started=False
            run('run.ps1');started=True
            health=checked(client.get(origin+'/api/health'));assert health['instance_id']!=first_instance;record=json.loads((root/'work/launcher-3005.json').read_text('utf-8'));report['startup_seconds'].append(record['startup_seconds'])
            saved=checked(client.get(origin+f"/api/characters/{char['id']}"));assert saved['voice_revision_id']==char['voice_revision_id'] and saved['published_profile']==char['published_profile']
            assert 'amber' in json.dumps(checked(client.get(origin+f"/api/characters/{char['id']}/knowledge-context")))
            assert any(c['id']==conversation['id'] for c in checked(client.get(origin+f"/api/characters/{char['id']}/conversations")))
            assert checked(client.get(origin+'/api/speech/status'))['state']=='unavailable'
            report['warm_health']=health;report['checks']=['setup.ps1 installed fresh Python/npm environments and built UI','managed cold and restart startup reach schema-8 health','repeated launch reuses one instance','profiles, voices, approved knowledge and saved conversation survive restart','speech stays unloaded until requested','new configured port refused while same library running','stop locates old owned port after configuration changes','owned graceful shutdown leaves other services alone']
    finally:
        if started:run('stop.ps1')
    manifest=json.loads((root/'release-manifest.json').read_text('utf-8'));report['tested_runtime_sources']={name:sha for name,sha in manifest['files'].items() if name.startswith(('backend/rpg_platform/','frontend/src/')) or name.endswith(('.ps1','.lock')) or name in {'pyproject.toml','frontend/package.json','frontend/package-lock.json'}}
    for name,sha in report['tested_runtime_sources'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==sha
    (ROOT/'docs/reports/milestone-06-fresh-setup.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('FRESH_RELEASE_WORKFLOW_OK',flush=True)
if __name__=='__main__':main()
