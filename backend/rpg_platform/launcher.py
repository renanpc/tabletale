"""Health-gated local launcher. LM Studio and unrelated processes are never owned."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import webbrowser
import httpx
from .config import ROOT,Settings
from .library import identifier

def state_path(settings):return Path(os.getenv('RPG_LAUNCH_STATE',str(ROOT/'work'/f'launcher-{settings.port}.json')))
def origin(settings):return f'http://127.0.0.1:{settings.port}'
def health(url):
    try:
        with httpx.Client(trust_env=False,timeout=1) as client:return client.get(url+'/api/health').json()
    except (httpx.HTTPError,ValueError):return None

def process_identity(pid):
    if os.name!='nt':
        try:os.kill(pid,0);return str(pid)
        except ProcessLookupError:return None
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.GetProcessTimes.argtypes=[wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)]
    kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)];kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=kernel.OpenProcess(0x1000,False,int(pid))
    if not handle:return None
    try:
        code=wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value!=259:return None
        times=[wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle,*(ctypes.byref(t) for t in times)):return None
        return str((times[0].dwHighDateTime<<32)|times[0].dwLowDateTime)
    finally:kernel.CloseHandle(handle)

def owned_records(settings):
    candidates={state_path(settings),*(ROOT/'work').glob('launcher-*.json')};owned=[]
    for path in candidates:
        if not path.is_file():continue
        try:
            record=json.loads(path.read_text('utf-8'));status=health(record['url'])
            if status and record.get('instance_id') and status.get('instance_id')==record['instance_id'] and status.get('process_id')==record['pid'] and process_identity(record['pid'])==record.get('process_identity'):owned.append((path,record,status))
        except (ValueError,KeyError,OSError):continue
    return owned

def start(settings,open_browser=True):
    started=time.monotonic()
    record=state_path(settings);url=origin(settings);existing=health(url)
    for _,known,_ in owned_records(settings):
        if known['url']!=url and known['data_dir']==str(settings.data_dir):raise RuntimeError('This library is already running at '+known['url']+'. Run stop.ps1 before applying the new port.')
    if existing:
        known=json.loads(record.read_text('utf-8')) if record.exists() else {}
        if existing.get('instance_id')!=known.get('instance_id') or not known.get('instance_id'):raise RuntimeError('The port belongs to an existing service. It was left running; stop its owning launcher first.')
        if existing.get('state')!='ready':raise RuntimeError('The existing platform needs recovery. Check its logs before restarting.')
        print('Already running: '+url)
        if open_browser:webbrowser.open(url)
        return existing
    # A non-HTTP listener must also be respected.
    import socket
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',settings.port))==0:raise RuntimeError('The port is occupied by another service; it was left running.')
    record.parent.mkdir(parents=True,exist_ok=True);settings.data_dir.mkdir(parents=True,exist_ok=True)
    logs=settings.data_dir/'logs';logs.mkdir(parents=True,exist_ok=True)
    instance=identifier();token=secrets.token_urlsafe(32);env={**os.environ,'RPG_INSTANCE_ID':instance,'RPG_SHUTDOWN_TOKEN':token}
    print('Starting TableTale; validating database, assets and frontend...',flush=True)
    if not (settings.frontend_dir/'index.html').is_file():raise RuntimeError('Frontend is missing. Run setup.ps1 first.')
    with (logs/'launcher-output.log').open('ab') as output:
        process=subprocess.Popen([sys.executable,'-m','rpg_platform'],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=output,creationflags=0x08000000 if os.name=='nt' else 0,start_new_session=os.name!='nt')
    value={'instance_id':instance,'token':token,'pid':process.pid,'url':url,'data_dir':str(settings.data_dir)}
    record.write_text(json.dumps(value),encoding='utf-8')
    for tick in range(120):
        status=health(url)
        if status and status.get('instance_id')==instance:
            if status.get('state')!='ready':raise RuntimeError('Database initialization failed. The owned process remains available for diagnostics; see launcher-output.log and backups.')
            value['pid']=status['process_id'];value['process_identity']=process_identity(value['pid']);value['startup_seconds']=round(time.monotonic()-started,3);record.write_text(json.dumps(value),encoding='utf-8')
            print('Ready: '+url+f" ({value['startup_seconds']:.2f}s) - engines load only when requested.",flush=True)
            if open_browser:webbrowser.open(url)
            return status
        if process.poll() is not None:raise RuntimeError('Platform exited during startup; inspect data/logs/launcher-output.log.')
        if tick and tick%10==0:print('Still preparing the local database and application...',flush=True)
        time.sleep(.5)
    raise RuntimeError('Startup exceeded 60 seconds. Inspect the owned process/logs; no unrelated service was stopped.')

def stop(settings):
    record=state_path(settings)
    owned=owned_records(settings)
    matches=[item for item in owned if item[0]==record]
    if not matches and len(owned)==1:record=owned[0][0]
    elif not matches and len(owned)>1:raise RuntimeError('Several managed ports are running. Set RPG_PORT to the intended port before stopping.')
    if not record.exists():raise RuntimeError('No managed launcher record exists. No process was stopped.')
    value=json.loads(record.read_text('utf-8'));status=health(value['url'])
    if not status:
        print('No responding owned server. Inspect launcher-output.log; no process was killed.');return False
    if status.get('instance_id')!=value['instance_id'] or status.get('process_id')!=value['pid']:raise RuntimeError('Service ownership changed. Refusing to stop it.')
    with httpx.Client(trust_env=False,timeout=5) as client:
        response=client.post(value['url']+'/api/admin/shutdown',headers={'X-RPG-Shutdown-Token':value['token']});response.raise_for_status()
    print('Stopping owned platform; draining workers and saving state...',flush=True)
    for _ in range(100):
        current=health(value['url'])
        if process_identity(value['pid'])!=value.get('process_identity'):
            record.unlink(missing_ok=True);print('Stopped. LM Studio and other applications were left running.');return True
        if current and current.get('instance_id')!=value['instance_id']:raise RuntimeError('Port ownership changed while stopping; no additional action taken.')
        time.sleep(.3)
    if process_identity(value['pid'])!=value.get('process_identity'):record.unlink(missing_ok=True);return True
    if os.name=='nt':subprocess.run(['taskkill.exe','/PID',str(value['pid']),'/T','/F'],check=True,capture_output=True,creationflags=0x08000000)
    else:os.kill(value['pid'],15)
    record.unlink(missing_ok=True);print('Stopped the verified owned process tree after the graceful deadline; unfinished operations recover on restart.');return True

def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['start','stop','status']);parser.add_argument('--no-browser',action='store_true');args=parser.parse_args();settings=Settings.load()
    try:
        if args.action=='start':start(settings,not args.no_browser)
        elif args.action=='stop':stop(settings)
        else:print(json.dumps(health(origin(settings)) or {'state':'stopped'},indent=2))
    except (RuntimeError,httpx.HTTPError,OSError,ValueError) as exc:print(str(exc),file=sys.stderr);raise SystemExit(1)
if __name__=='__main__':main()
