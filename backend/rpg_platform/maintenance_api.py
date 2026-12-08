import asyncio
import json
import os
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID
from fastapi import APIRouter, Depends, Request, Header
from fastapi.responses import FileResponse,Response
from pydantic import Field
from .library_models import Input
from .library_api import library
from .library import LibraryError, identifier
from .portability import Portability,MAX_PACKAGE,digest,unpack
from .maintenance import settings_values,settings_etag,save_settings,diagnostics,retention_preview,retention_apply

router=APIRouter(prefix='/api',tags=['Settings and portability'])
def services(request:Request,repo=Depends(library)):return request.app.state
def portability(state):return Portability(state.library,state.settings.data_dir)

class RuntimeSave(Input):
    values:dict[str,Any]
    expected_etag:str
class ImportApply(Input):
    expected_sha256:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
class RestoreInput(Input):
    destination:Annotated[str,Field(min_length=1,max_length=1000)]
class CleanupInput(Input):
    token:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
    days:Annotated[int,Field(ge=1,le=3650)]

@router.get('/settings/runtime')
def runtime(state=Depends(services)):
    return {'current':settings_values(state.settings),'etag':settings_etag(state.settings),'environment_overrides':[key for key in os.environ if key.startswith('RPG_') and key!='RPG_SHUTDOWN_TOKEN'],'detail':'Save for the next restart. Browser audio devices are selected separately. LM Studio is externally managed.'}

@router.put('/settings/runtime')
def runtime_save(body:RuntimeSave,state=Depends(services)):return save_settings(state.settings,body.values,body.expected_etag)

@router.get('/diagnostics')
def diagnostic(state=Depends(services)):return diagnostics(state)

async def download_package(state,kind,create):
    data=await asyncio.to_thread(create);token=identifier();path=state.settings.data_dir/'exports'/(token+'.'+kind);path.parent.mkdir(parents=True,exist_ok=True);await asyncio.to_thread(path.write_bytes,data)
    return {'id':token,'bytes':len(data),'sha256':digest(data),'download_url':f'/api/packages/{token}/{kind}'}

@router.post('/campaigns/{campaign_id}/export')
async def export_campaign(campaign_id:UUID,include_audio:bool=True,include_biometrics:bool=False,state=Depends(services)):
    return await download_package(state,'rpgcampaign',lambda:portability(state).export(str(campaign_id),include_audio=include_audio,include_biometrics=include_biometrics))

@router.post('/characters/{character_id}/export')
async def export_character(character_id:UUID,include_audio:bool=True,state=Depends(services)):
    char=state.library.get(str(character_id));return await download_package(state,'rpgcharacter',lambda:portability(state).export(char['campaign_id'],char['id'],include_audio))

@router.post('/backups')
async def backup(include_biometrics:bool=False,state=Depends(services)):return await download_package(state,'rpgbackup',lambda:portability(state).backup(include_biometrics))

@router.post('/backups/upload')
async def upload_backup(request:Request,state=Depends(services)):
    raw=bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>MAX_PACKAGE:raise LibraryError(413,'Backup exceeds 512 MiB.')
    manifest,files=await asyncio.to_thread(unpack,bytes(raw))
    if manifest.get('kind')!='backup' or 'platform.sqlite3' not in files:raise LibraryError(422,'Choose a full library backup.')
    return await download_package(state,'rpgbackup',lambda:bytes(raw))

@router.get('/conversations/{conversation_id}/export')
def export_conversation(conversation_id:UUID,state=Depends(services)):
    with state.db.connect() as db:conversation=state.conversations._conversation(db,str(conversation_id))
    turns=state.conversations.history(str(conversation_id))
    return Response(json.dumps({'format':'rpg-conversation','version':1,'conversation':conversation,'turns':turns},ensure_ascii=False,indent=2),media_type='application/json',headers={'Content-Disposition':f'attachment; filename="conversation-{conversation_id}.json"'})

@router.get('/packages/{package_id}/{kind}')
def package(package_id:UUID,kind:str,state=Depends(services)):
    if kind not in {'rpgcampaign','rpgcharacter','rpgbackup'}:raise LibraryError(404,'Unknown package type.')
    path=state.settings.data_dir/'exports'/(str(package_id)+'.'+kind)
    if not path.is_file():raise LibraryError(404,'Package is missing. Export it again.')
    return FileResponse(path,media_type='application/zip',filename='rpg-platform-'+str(package_id)+'.'+kind)

@router.post('/imports/preview')
async def preview_import(request:Request,state=Depends(services)):
    raw=bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>MAX_PACKAGE:raise LibraryError(413,'Package exceeds 512 MiB.')
    result=await asyncio.to_thread(portability(state).preview,bytes(raw));token=identifier();folder=state.settings.data_dir/'imports';folder.mkdir(parents=True,exist_ok=True)
    (folder/(token+'.zip')).write_bytes(raw)
    return {'id':token,**result}

@router.post('/imports/{import_id}/apply')
async def apply_import(import_id:UUID,body:ImportApply,state=Depends(services)):
    folder=state.settings.data_dir/'imports';path=folder/(str(import_id)+'.zip');receipt=folder/(str(import_id)+'.result.json')
    async with state.coordinator.lock,state.speakers.operation():
        if not path.is_file():raise LibraryError(404,'Preview this package before importing.')
        raw=path.read_bytes()
        if digest(raw)!=body.expected_sha256:raise LibraryError(409,'Package changed; preview again.')
        if receipt.exists():return json.loads(receipt.read_text('utf-8'))
        result=await asyncio.to_thread(portability(state).apply_import,raw,body.expected_sha256,str(import_id))
        receipt.write_text(json.dumps(result),encoding='utf-8');return result

@router.post('/backups/{backup_id}/restore')
async def restore(backup_id:UUID,body:RestoreInput,state=Depends(services)):
    path=state.settings.data_dir/'exports'/(str(backup_id)+'.rpgbackup')
    if not path.is_file():raise LibraryError(404,'Create a backup before restoring it.')
    return await asyncio.to_thread(Portability.restore,path.read_bytes(),Path(body.destination))

@router.get('/retention/preview')
def preview_cleanup(days:Annotated[int,Field(ge=1,le=3650)]|None=None,state=Depends(services)):
    return retention_preview(state.settings.data_dir,days or state.settings.retention_days)

@router.post('/retention/cleanup')
async def cleanup(body:CleanupInput,state=Depends(services)):
    async with state.coordinator.lock,state.speech.submit_lock:
        with state.db.connect() as db:active=db.execute('SELECT active_id FROM coordinator_state WHERE id=1').fetchone()[0]
        if active or state.coordinator.running or state.coordinator.recording_tasks or state.speech.running or not state.speech.queue.empty() or (state.speech.preparation and not state.speech.preparation.done()):raise LibraryError(409,'Suspend conversation and wait for occupied workers before cleanup.')
        return await asyncio.to_thread(retention_apply,state.settings.data_dir,body.days,body.token)

@router.post('/admin/shutdown')
async def shutdown(request:Request,x_rpg_shutdown_token:str|None=Header(default=None)):
    import secrets
    expected=os.getenv('RPG_SHUTDOWN_TOKEN')
    if not expected or not x_rpg_shutdown_token or not secrets.compare_digest(expected,x_rpg_shutdown_token):raise LibraryError(403,'Shutdown is available only to the owning launcher.')
    callback=getattr(request.app.state,'request_shutdown',None)
    if not callback:raise LibraryError(409,'This application was not started by a managed server.')
    asyncio.get_running_loop().call_later(.2,callback);return {'stopping':True}
