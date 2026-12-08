"""Install an isolated speaker preview and check real launcher/manual fallback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
from time import perf_counter,sleep
from uuid import uuid4
import zipfile

import httpx
from rpg_platform.config import ROOT,Settings


def main(bundle,corpus_check=None):
    bundle=Path(bundle).resolve();assert bundle.is_relative_to(ROOT/'releases') and bundle.is_file()
    root=ROOT/'work'/('speaker-preview-fresh-'+uuid4().hex);root.mkdir();app=root/'app';app.mkdir()
    with zipfile.ZipFile(bundle) as archive:
        manifest=json.loads(archive.read('release-manifest.json'));assert manifest['channel']=='speaker-preview' and not manifest['speaker_feature_release_qualified'] and manifest['schema_version']==22
        for name,value in manifest['files'].items():
            target=(app/name).resolve();assert target.is_relative_to(app) and hashlib.sha256(archive.read(name)).hexdigest()==value
        archive.extractall(app)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=Settings.load();env={**os.environ,'RPG_PORT':str(port),'RPG_HOST':'127.0.0.1','RPG_DATA_DIR':str(app/'data'),'RPG_SPEECH_PYTHON':str(base.speech_python),'RPG_SPEAKER_PYTHON':str(app/'missing-speaker-runtime.exe')};origin=f'http://127.0.0.1:{port}';report={'passed':False,'bundle':str(bundle),'bundle_sha256':hashlib.sha256(bundle.read_bytes()).hexdigest(),'scope':'Fresh isolated Python/npm installation, real launcher/SQLite/API and loaded local Qwen typed fallback. No new speaker environment/model install or actual-room/phone claim.','checks':[]};started=False
    def script(name,extra=(),timeout=300):
        log=root/(name+'.log');start=perf_counter()
        with log.open('w',encoding='utf-8') as stream:result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(app/name),*extra],cwd=app,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=timeout,creationflags=0x08000000)
        assert result.returncode==0,name+' failed; see '+str(log)
        return perf_counter()-start
    def checked(response):response.raise_for_status();return response.json()
    try:
        report['setup_seconds']=script('setup.ps1');report['checks'].append('fresh Python/npm environments installed and UI built without user settings/data')
        cli=subprocess.run([str(app/'.venv/Scripts/python.exe'),'-m','rpg_platform.speaker_corpus_cli','--help'],cwd=app,env=env,capture_output=True,text=True,timeout=30,creationflags=0x08000000)
        assert cli.returncode==0 and all(name in cli.stdout for name in ('inspect','prepare','add','check','run')),cli.stdout+cli.stderr
        report['checks'].append('packaged private corpus CLI imports from the fresh environment and exposes all commands')
        if corpus_check:
            cli=subprocess.run([str(app/'.venv/Scripts/python.exe'),'-m','rpg_platform.speaker_corpus_cli','check',str(Path(corpus_check).resolve())],cwd=app,env=env,capture_output=True,text=True,timeout=30,creationflags=0x08000000)
            assert cli.returncode==0,cli.stdout+cli.stderr
            result=json.loads(cli.stdout);assert result['recordings']>0 and result['full_feature_qualified'] is False
            report['checks'].append('fresh packaged CLI validates the explicitly supplied external synthetic corpus without importing it into the library');report['checked_synthetic_corpus_recordings']=result['recordings']
        report['startup_seconds']=script('run.ps1',['-NoBrowser']);started=True
        with httpx.Client(trust_env=False,timeout=30) as client:
            def get(path):return checked(client.get(origin+path))
            def post(path,body):return checked(client.post(origin+path,json=body))
            health=get('/api/health');assert health['database']['schema_version']==22 and health['state']=='ready';report['checks'].append('schema 22 starts with real owned launcher')
            script('run.ps1',['-NoBrowser']);assert get('/api/health')['instance_id']==health['instance_id'];report['checks'].append('repeated launch reuses one owned process')
            assert not get('/api/campaigns');campaign=post('/api/campaigns',{'name':'Isolated speaker preview'});cid=campaign['id'];npc=post(f'/api/campaigns/{cid}/characters',{'name':'Gundren','template_id':'gundren'});conversation=post(f"/api/characters/{npc['id']}/conversations",{'title':'Fresh manual fallback'})
            table=post(f'/api/campaigns/{cid}/table-sessions',{'title':'Fresh room'});table=checked(client.put(origin+f"/api/table-sessions/{table['id']}",json={'expected_version':1,'enabled':True,'title':table['title']}))
            player=post(f'/api/campaigns/{cid}/players',{'label':'FORBIDDEN_PREVIEW_PLAYER'});pc=post(f'/api/campaigns/{cid}/player-characters',{'name':'FORBIDDEN_PREVIEW_PC'});cast=post(f"/api/table-sessions/{table['id']}/castings",{'player_id':player['id'],'player_character_id':pc['id']});owner=str(uuid4());active=post('/api/coordinator/activate',{'client_id':owner,'command_id':str(uuid4()),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conversation['id']})
            assert not get(f"/api/conversations/{conversation['id']}/turns");report['checks'].append('enabling table and resuming NPC starts silently with no introduction')
            turn=post(f"/api/activations/{active['id']}/turns",{'client_id':owner,'command_id':str(uuid4()),'text':'What do you pay for escorting your wagon?','attribution':{'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'}})
            for _ in range(160):
                turns=get(f"/api/conversations/{conversation['id']}/turns");result=next(t for t in turns if t['id']==turn['id'])
                if result['state'] in {'completed','failed','interrupted','obsolete','cancelled'}:break
                sleep(.25)
            assert result['state']=='completed',result.get('error');assert result['assistant_text'].strip() and 'FORBIDDEN_' not in result['assistant_text'];assert result['attribution']['public']['name_known_to_npc'] is None
            report['checks'].append('typed manual casting works without speaker interpreter/models and keeps NPC contact unnamed');report['manual_reply']=result['assistant_text']
            script('stop.ps1');started=False;report['restart_seconds']=script('run.ps1',['-NoBrowser']);started=True
            assert get('/api/health')['instance_id']!=health['instance_id'];assert get(f"/api/characters/{npc['id']}")['published_profile']==npc['published_profile'];assert get(f"/api/conversations/{conversation['id']}/turns")[0]['id']==turn['id'];assert get(f'/api/campaigns/{cid}/table-roster')['players'][0]['label']==player['label'];report['checks'].append('NPC profile, private roster/casting and accepted conversation persist through restart')
        report['passed']=True
    finally:
        if started or list((app/'work').glob('launcher-*.json')):script('stop.ps1')
        report['owned_fixture_server_stopped']=True;(root/'report.json').write_text(json.dumps(report,indent=2),'utf-8');print(root,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('bundle',type=Path);parser.add_argument('--corpus-check',type=Path);args=parser.parse_args();main(args.bundle,args.corpus_check)
