from uuid import UUID
from fastapi import APIRouter, Depends
from .library_api import library
from .table_store import TableStore
from .table_models import PlayerCreate, PlayerEdit, PCCreate, PCEdit, TableCreate, TableEdit, CastingCreate, CastingEdit, AttributionPreview
from .acquaintance import AcquaintanceStore
from .acquaintance_models import PriorAcquaintance,RetconIdentity,PerceptionChange,ApproveIntroduction
from .acquaintance_models import ContactRelationship,ApplyContactRelationship

router=APIRouter(prefix='/api',tags=['Private player roster and NPC contact boundaries'])

def store(repo=Depends(library)):return TableStore(repo)

@router.get('/campaigns/{campaign_id}/table-roster')
def roster(campaign_id:UUID,s=Depends(store)):return s.list(str(campaign_id))

@router.post('/campaigns/{campaign_id}/players',status_code=201)
def player(campaign_id:UUID,body:PlayerCreate,s=Depends(store)):return s.create(str(campaign_id),'player',body.model_dump(mode='json'))

@router.put('/players/{player_id}')
def edit_player(player_id:UUID,body:PlayerEdit,s=Depends(store)):return s.edit('player',str(player_id),body.model_dump(mode='json'))

@router.post('/campaigns/{campaign_id}/player-characters',status_code=201)
def pc(campaign_id:UUID,body:PCCreate,s=Depends(store)):return s.create(str(campaign_id),'pc',body.model_dump(mode='json'))

@router.put('/player-characters/{pc_id}')
def edit_pc(pc_id:UUID,body:PCEdit,s=Depends(store)):return s.edit('pc',str(pc_id),body.model_dump(mode='json'))

@router.post('/campaigns/{campaign_id}/table-sessions',status_code=201)
def session(campaign_id:UUID,body:TableCreate,s=Depends(store)):return s.create(str(campaign_id),'session',body.model_dump(mode='json'))

@router.put('/table-sessions/{session_id}')
def edit_session(session_id:UUID,body:TableEdit,s=Depends(store)):return s.edit('session',str(session_id),body.model_dump(mode='json'))

@router.post('/table-sessions/{session_id}/castings',status_code=201)
def casting(session_id:UUID,body:CastingCreate,s=Depends(store)):return s.casting(str(session_id),body.model_dump(mode='json'))

@router.put('/table-sessions/{session_id}/castings/{casting_id}')
def edit_casting(session_id:UUID,casting_id:UUID,body:CastingEdit,s=Depends(store)):return s.casting(str(session_id),body.model_dump(mode='json'),str(casting_id))

@router.post('/table-attribution/preview')
def preview(body:AttributionPreview,s=Depends(store)):return s.preview(str(body.npc_id),body.selection)

@router.get('/characters/{npc_id}/acquaintances')
def contacts(npc_id:UUID,s=Depends(store)):return s.contacts(str(npc_id))

def acquaintance(repo=Depends(library)):return AcquaintanceStore(repo)

@router.get('/characters/{npc_id}/personal-acquaintance')
def identity_history(npc_id:UUID,s=Depends(acquaintance)):return s.list(str(npc_id))

@router.post('/characters/{npc_id}/prior-acquaintance')
def prior_acquaintance(npc_id:UUID,body:PriorAcquaintance,s=Depends(acquaintance)):return s.prior(str(npc_id),body)

@router.post('/identity-events/{event_id}/retcon')
def retcon_identity(event_id:UUID,body:RetconIdentity,s=Depends(acquaintance)):return s.retcon(str(event_id),body)

@router.post('/identity-events/{event_id}/approve')
def approve_identity(event_id:UUID,body:ApproveIntroduction,s=Depends(acquaintance)):return s.approve(str(event_id),body)

@router.post('/characters/{npc_id}/perception')
def perception(npc_id:UUID,body:PerceptionChange,s=Depends(acquaintance)):return s.perception(str(npc_id),body)

@router.post('/characters/{npc_id}/contact-relationships/preview')
def preview_contact_relationship(npc_id:UUID,body:ContactRelationship,s=Depends(acquaintance)):
    from .contact_relationships import preview
    with s.library.db.connect() as db:return preview(s,db,str(npc_id),body.model_dump(mode='json'))

@router.post('/characters/{npc_id}/contact-relationships')
def apply_contact_relationship(npc_id:UUID,body:ApplyContactRelationship,s=Depends(acquaintance)):
    from .contact_relationships import apply
    return apply(s,str(npc_id),body)
