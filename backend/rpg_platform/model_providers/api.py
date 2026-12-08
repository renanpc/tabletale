"""Configuration APIs. Secret mutation is deliberately PC-only."""
import ipaddress
import asyncio
from uuid import UUID
from fastapi import APIRouter,Depends,Request,Query
from dataclasses import asdict
from pydantic import SecretStr
from ..library import LibraryError
from ..library_models import Input
from ..library_api import library
from .settings import ConnectionCreate,ConnectionUpdate,SelectionSave
from .checks import ConnectionCheck,TestReply,check_connection,test_reply
from .contracts import ProviderError

router=APIRouter(prefix='/api',tags=['AI models'])

def services(request:Request,repo=Depends(library)):return request.app.state

def pc_only(request:Request):
    try:local=ipaddress.ip_address(request.client.host).is_loopback
    except (ValueError,AttributeError):local=False
    origin=request.headers.get('origin')
    if not local or request.headers.get('x-rpg-remote-client') is not None or request.url.hostname not in {'127.0.0.1','localhost','::1'} or origin and origin!=str(request.base_url).rstrip('/'):
        raise LibraryError(403,'API keys can only be changed from the PC using its local application address.')

class KeySave(Input):
    expected_version:int
    key:SecretStr

class KeyRemove(Input):
    expected_version:int

@router.get('/model-connections')
def connections(request:Request,state=Depends(services)):
    adapters=getattr(state.coordinator.language,'adapters',{})
    try:pc_only(request);allowed=True
    except LibraryError:allowed=False
    return {'can_manage_credentials':allowed,'connections':state.models.list(),'adapters':list(adapters) if adapters else ['lm_studio'],'adapter_modes':{name:list(getattr(adapter,'modes',('local',))) for name,adapter in adapters.items()}}

@router.get('/model-connections/{connection_id}/capabilities')
def capabilities(connection_id:UUID,model:str=Query(min_length=1,max_length=200),state=Depends(services)):
    from .contracts import ModelSelection
    with state.db.connect() as db:row=state.models.connection_row(db,str(connection_id))
    adapter=getattr(state.coordinator.language,'adapters',{}).get(row['provider'])
    if not adapter:raise LibraryError(409,'This language engine does not expose model capabilities.')
    choice=ModelSelection(row['provider'],model,row['endpoint'],row['id'],row['active_revision_id'],mode=row['mode'])
    return asdict(adapter.capabilities(choice))

@router.post('/model-connections',status_code=201)
def create_connection(body:ConnectionCreate,state=Depends(services)):return state.models.create(body)

@router.put('/model-connections/{connection_id}')
async def update_connection(connection_id:UUID,body:ConnectionUpdate,state=Depends(services)):
    value=await asyncio.to_thread(state.models.update,str(connection_id),body);state.readiness.refresh();return value

@router.put('/model-credentials/{connection_id}',dependencies=[Depends(pc_only)])
async def save_key(connection_id:UUID,body:KeySave,state=Depends(services)):
    value=await asyncio.to_thread(state.models.change_key,str(connection_id),body.expected_version,body.key.get_secret_value());state.readiness.refresh();return value

@router.delete('/model-credentials/{connection_id}',dependencies=[Depends(pc_only)])
async def remove_key(connection_id:UUID,body:KeyRemove,state=Depends(services)):
    value=await asyncio.to_thread(state.models.change_key,str(connection_id),body.expected_version);state.readiness.refresh();return value

@router.get('/model-connections/{connection_id}/catalogue')
async def catalogue(connection_id:UUID,refresh:bool=False,state=Depends(services)):
    return await state.model_catalogue.get(str(connection_id),refresh=refresh)

@router.post('/model-connections/{connection_id}/check')
async def connection_check(connection_id:UUID,body:ConnectionCheck,state=Depends(services)):
    return await check_connection(state,str(connection_id),body)

@router.post('/model-connections/{connection_id}/test-reply')
async def connection_test_reply(connection_id:UUID,body:TestReply,state=Depends(services)):
    return await test_reply(state,str(connection_id),body)

@router.get('/model-connections/{connection_id}/availability')
async def availability(connection_id:UUID,model:str=Query(min_length=1,max_length=200),expected_version:int=Query(ge=1),state=Depends(services)):
    with state.db.connect() as db:row=state.models.connection_row(db,str(connection_id))
    state.models.cas(row,expected_version)
    choice={'connection_id':row['id'],'connection_revision_id':row['active_revision_id'],'provider':row['provider'],'mode':row['mode'],'endpoint':row['endpoint'],'model':model.strip()}
    try:return await state.models.availability.check(state,choice)
    except (ProviderError,LibraryError) as exc:
        return {'state':'unavailable','can_select':False,'detail':str(exc) if isinstance(exc,ProviderError) else exc.detail,'source':'connection','valid_for_seconds':0}

@router.get('/model-selections/application')
def application_selection(state=Depends(services)):return state.models.selection('application')

@router.put('/model-selections/application')
async def save_application_selection(body:SelectionSave,state=Depends(services)):
    value=await asyncio.to_thread(state.models.save_selection,'application',None,body);state.readiness.refresh();return value

@router.get('/campaigns/{campaign_id}/model-selection')
def campaign_selection(campaign_id:UUID,state=Depends(services)):return state.models.selection('campaign',str(campaign_id))

@router.put('/campaigns/{campaign_id}/model-selection')
async def save_campaign_selection(campaign_id:UUID,body:SelectionSave,state=Depends(services)):
    value=await asyncio.to_thread(state.models.save_selection,'campaign',str(campaign_id),body);state.readiness.refresh();return value

@router.get('/characters/{character_id}/model-selection')
def npc_selection(character_id:UUID,state=Depends(services)):return state.models.selection('npc',str(character_id))

@router.put('/characters/{character_id}/model-selection')
async def save_npc_selection(character_id:UUID,body:SelectionSave,state=Depends(services)):
    value=await asyncio.to_thread(state.models.save_selection,'npc',str(character_id),body);state.readiness.refresh();return value

@router.get('/turns/{turn_id}/model-executions')
def executions(turn_id:UUID,state=Depends(services)):
    import json
    with state.db.connect() as db:
        if not db.execute('SELECT 1 FROM conversation_turns WHERE id=?',(str(turn_id),)).fetchone():raise LibraryError(404,'Turn not found.')
        rows=[dict(r) for r in db.execute('SELECT e.*,r.state,r.metadata_json,r.created_at AS finished_at FROM model_executions e LEFT JOIN model_execution_results r ON r.execution_id=e.id WHERE e.turn_id=? ORDER BY attempt',(str(turn_id),))]
    for row in rows:
        row['selection']=json.loads(row.pop('snapshot_json'));row['result']=json.loads(row.pop('metadata_json') or '{}')
    return rows
