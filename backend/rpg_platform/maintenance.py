"""Runtime settings, local diagnostics and previewed derived-audio retention."""
from dataclasses import replace
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from .library import LibraryError, identifier
from .portability import asset_path, digest

RUNTIME_KEYS=('data_dir','port','lm_studio_url','lm_studio_model','probe_timeout','speech_python','speech_device','speech_timeout','speech_cache_entries','speech_queue_limit','transcription_model','transcription_device','turn_queue_limit','retention_days')
RUNTIME_KEYS+=('speaker_python','speaker_model','speaker_threads','speaker_timeout','speaker_queue_limit')
def settings_values(settings):return {k:str(getattr(settings,k)) if isinstance(getattr(settings,k),Path) else getattr(settings,k) for k in RUNTIME_KEYS}
def settings_etag(settings):return digest(settings.settings_path.read_bytes()) if settings.settings_path.exists() else 'new'
def save_settings(settings,values,expected):
    if settings_etag(settings)!=expected:raise LibraryError(409,'Settings changed. Reload before saving.')
    if set(values)!=set(RUNTIME_KEYS):raise LibraryError(422,'Provide all supported runtime settings.')
    try:
        updated=replace(settings,**values)
        if not updated.lm_studio_model.strip() or len(updated.lm_studio_model)>200 or not updated.transcription_model.strip():raise ValueError('Enter a model identifier.')
    except (ValueError,TypeError) as exc:raise LibraryError(422,str(exc)) from exc
    q=lambda value:json.dumps(str(value),ensure_ascii=False)
    content=f'''# TableTale settings. Restart to apply; environment overrides take precedence.
[app]
host = "127.0.0.1"
port = {updated.port}
data_dir = {q(updated.data_dir)}
[lm_studio]
base_url = {q(updated.lm_studio_url)}
model = {q(updated.lm_studio_model)}
timeout_seconds = {updated.probe_timeout}
[speech]
python = {q(updated.speech_python)}
device = {q(updated.speech_device)}
timeout_seconds = {updated.speech_timeout}
cache_entries = {updated.speech_cache_entries}
queue_limit = {updated.speech_queue_limit}
[conversation]
transcription_model = {q(updated.transcription_model)}
transcription_device = {q(updated.transcription_device)}
queue_limit = {updated.turn_queue_limit}
[speaker]
python = {q(updated.speaker_python)}
model = {q(updated.speaker_model)}
threads = {updated.speaker_threads}
timeout_seconds = {updated.speaker_timeout}
queue_limit = {updated.speaker_queue_limit}
[retention]
generated_audio_days = {updated.retention_days}
'''
    path=settings.settings_path;path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():shutil.copy2(path,path.with_suffix('.toml.bak'))
    temporary=path.with_name(identifier()+'.tmp');temporary.write_text(content,encoding='utf-8');temporary.replace(path)
    return {'saved':settings_values(updated),'etag':settings_etag(settings),'restart_required':True,'detail':'Restart the platform to apply. Data location selects a library; restore or import before switching if needed. LM Studio remains separately managed.'}

def disk_usage(root):
    root=Path(root);groups={};count=0
    for folder in ('assets/voice-originals','assets/voice-references','assets/generated-audio','assets/input-audio','assets/speaker-enrollment','assets/speaker-validation','backups','exports','imports','logs'):
        total=0
        for path in (root/folder).rglob('*'):
            if path.is_file() and path.resolve().is_relative_to(root.resolve()):total+=path.stat().st_size;count+=1
        groups[folder]=total
    return {'groups_bytes':groups,'database_bytes':(root/'platform.sqlite3').stat().st_size if (root/'platform.sqlite3').exists() else 0,'free_bytes':shutil.disk_usage(root).free,'file_count':count}

def retention_preview(root,days):
    cutoff=datetime.now(timezone.utc).timestamp()-days*86400;files=[]
    for path in (root/'assets/generated-audio').glob('*.wav'):
        relative=path.relative_to(root).as_posix();resolved=asset_path(root,relative)
        if resolved.stat().st_mtime<cutoff:files.append({'path':relative,'bytes':resolved.stat().st_size,'sha256':digest(resolved.read_bytes())})
    files.sort(key=lambda f:f['path']);token=digest(json.dumps(files,sort_keys=True).encode())
    return {'token':token,'days':days,'files':files,'reclaimable_bytes':sum(f['bytes'] for f in files),'detail':'Deletes only expired generated speech. Profiles, transcripts, receipts, memories and original/reference audio are retained. Saved replay may need Retry reply or a new voice preview.'}

def retention_apply(root,days,token):
    preview=retention_preview(root,days)
    if preview['token']!=token:raise LibraryError(409,'Cleanup candidates changed. Preview again.')
    for item in preview['files']:
        path=asset_path(root,item['path'])
        if not path.is_relative_to(root/'assets/generated-audio'):raise LibraryError(422,'Cleanup target is outside derived speech.')
        path.unlink()
    return {'deleted_files':len(preview['files']),'reclaimed_bytes':preview['reclaimable_bytes']}

def gpu_info():
    try:
        result=subprocess.run(['nvidia-smi','--query-gpu=name,memory.used,memory.total,utilization.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=4,creationflags=0x08000000 if __import__('os').name=='nt' else 0)
        return {'available':result.returncode==0,'rows':result.stdout.strip().splitlines() if result.returncode==0 else [],'detail':'Memory includes LM Studio and other applications.'}
    except (OSError,subprocess.TimeoutExpired):return {'available':False,'rows':[],'detail':'NVIDIA diagnostics unavailable.'}

def diagnostics(state):
    with state.db.connect() as db:
        failures=[dict(r) for r in db.execute("SELECT id,character_id,state,error,updated_at FROM conversation_turns WHERE error IS NOT NULL ORDER BY updated_at DESC LIMIT 15")]
        timings=[{'id':r['id'],'state':r['state'],'timings':json.loads(r['context_json']).get('timings',{}),'total_seconds':max(0,(datetime.fromisoformat(r['updated_at'])-datetime.fromisoformat(r['created_at'])).total_seconds())} for r in db.execute('SELECT * FROM conversation_turns ORDER BY created_at DESC LIMIT 30')]
        playback=dict(db.execute('SELECT count(*) AS turns,COALESCE(sum(playback_complete),0) AS fully_played,COALESCE(sum(played_seconds),0) AS played_seconds FROM conversation_turns').fetchone())
    logpath=state.settings.data_dir/'logs/platform.log'
    # Logs contain operation metadata; transcript/profile content is not logged.
    recent_log=logpath.read_text('utf-8',errors='replace').splitlines()[-45:] if logpath.exists() else []
    result={'database':state.db.health(),'worker':state.coordinator.status(),'speech':state.speech.status(),'gpu':gpu_info(),'disk':disk_usage(state.settings.data_dir),'failures':failures,'recent_turn_timings':timings,'playback':playback,'recent_log':recent_log,'data_dir':str(state.settings.data_dir),'lm_studio_ownership':'External service: platform never starts, unloads or stops LM Studio models.'}
    if hasattr(state,'models'):
        current=state.models.readiness_config();result['selected_model']={k:current[k] for k in ('model','model_selection') if k in current};result['model_connections']=state.models.list()
    return result
