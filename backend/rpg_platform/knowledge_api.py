from uuid import UUID
from fastapi import APIRouter, Depends, Request
from .library_api import library
from .knowledge import KnowledgeStore, KnowledgeInput, KnowledgeUpdate, SceneInput, SuggestInput

router=APIRouter(prefix='/api',tags=['Campaign knowledge'])
def knowledge(request:Request,repo=Depends(library)):return KnowledgeStore(repo)

@router.get('/campaigns/{campaign_id}/knowledge')
def entries(campaign_id:UUID,store=Depends(knowledge)):return store.list(str(campaign_id))

@router.post('/campaigns/{campaign_id}/knowledge',status_code=201)
def create(campaign_id:UUID,body:KnowledgeInput,store=Depends(knowledge)):return store.create(str(campaign_id),body.model_dump(mode='json'))

@router.put('/knowledge/{entry_id}')
def update(entry_id:UUID,body:KnowledgeUpdate,store=Depends(knowledge)):return store.update(str(entry_id),body.model_dump(mode='json'))

@router.get('/knowledge/{entry_id}/revisions')
def revisions(entry_id:UUID,store=Depends(knowledge)):return store.revisions(str(entry_id))

@router.get('/campaigns/{campaign_id}/scene')
def scene(campaign_id:UUID,store=Depends(knowledge)):return store.scene(str(campaign_id))

@router.put('/campaigns/{campaign_id}/scene')
def set_scene(campaign_id:UUID,body:SceneInput,store=Depends(knowledge)):return store.set_scene(str(campaign_id),body.model_dump())

@router.post('/campaigns/{campaign_id}/knowledge/suggest',status_code=201)
def suggest(campaign_id:UUID,body:SuggestInput,store=Depends(knowledge)):return store.suggest(str(campaign_id),str(body.turn_id),body.source_role)

@router.get('/characters/{character_id}/knowledge-context')
def preview(character_id:UUID,store=Depends(knowledge)):return store.preview(str(character_id))
