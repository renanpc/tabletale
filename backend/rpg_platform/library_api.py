from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from .library import SQLiteLibrary
from .library_models import (ArchiveChange, CampaignCreate, CampaignUpdate, CampaignDelete, CharacterCreate,
                             CharacterSave, DefaultsSave, DuplicateCharacter, ExpectedVersion, PortraitUpload)
from .templates import TEMPLATES

router = APIRouter(prefix="/api", tags=["Character library"])


def library(request: Request) -> SQLiteLibrary:
    if request.app.state.database_error:
        raise HTTPException(503, "The local database is unavailable. Check diagnostics before editing.")
    return request.app.state.library


@router.get("/templates")
def templates():
    return list(TEMPLATES.values())


@router.get("/campaigns")
def campaigns(repo: SQLiteLibrary = Depends(library)):
    return repo.campaigns()


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignCreate, repo: SQLiteLibrary = Depends(library)):
    return repo.create_campaign(**body.model_dump())


@router.put("/campaigns/{campaign_id}")
def update_campaign(campaign_id: UUID, body: CampaignUpdate, repo: SQLiteLibrary = Depends(library)):
    return repo.update_campaign(str(campaign_id), body.model_dump())


@router.get('/campaigns/{campaign_id}/deletion-preview')
def campaign_deletion_preview(campaign_id: UUID, request: Request, repo: SQLiteLibrary = Depends(library)):
    from .campaign_delete import preview
    return preview(repo,request.app.state.settings.data_dir,str(campaign_id))


@router.delete('/campaigns/{campaign_id}')
async def delete_campaign(campaign_id: UUID, body: CampaignDelete, request: Request, repo: SQLiteLibrary = Depends(library)):
    return await request.app.state.coordinator.delete_campaign(str(campaign_id),body)


@router.post('/campaign-deletions/cleanup')
async def cleanup_deleted_campaign_files(request: Request, repo: SQLiteLibrary = Depends(library)):
    from .campaign_delete import cleanup_files
    async with request.app.state.coordinator.lock:
        return cleanup_files(repo,request.app.state.settings.data_dir)


@router.get("/campaigns/{campaign_id}/characters")
def characters(campaign_id: UUID, query: str = Query("", max_length=200), tag: str = Query("", max_length=40),
               favorites: bool = False, archived: str = Query("active", pattern="^(active|archived|all)$"),
               repo: SQLiteLibrary = Depends(library)):
    return repo.list_for_campaign(str(campaign_id), query, tag, favorites, archived)


@router.post("/campaigns/{campaign_id}/characters", status_code=201)
def create_character(campaign_id: UUID, body: CharacterCreate, repo: SQLiteLibrary = Depends(library)):
    return repo.create(str(campaign_id), **body.model_dump())


@router.get("/characters/{character_id}")
def character(character_id: UUID, repo: SQLiteLibrary = Depends(library)):
    return repo.get(str(character_id))


@router.put("/characters/{character_id}")
def save_character(character_id: UUID, body: CharacterSave, repo: SQLiteLibrary = Depends(library)):
    return repo.save(str(character_id), body.model_dump())


@router.post("/characters/{character_id}/publish")
def publish_character(character_id: UUID, body: CharacterSave, repo: SQLiteLibrary = Depends(library)):
    return repo.save(str(character_id), body.model_dump(), publish=True)


@router.post("/characters/{character_id}/duplicate", status_code=201)
def duplicate(character_id: UUID, body: DuplicateCharacter, repo: SQLiteLibrary = Depends(library)):
    return repo.duplicate(str(character_id), body.name, body.expected_version)


@router.put("/characters/{character_id}/archive")
def archive(character_id: UUID, body: ArchiveChange, repo: SQLiteLibrary = Depends(library)):
    return repo.archive(str(character_id), body.archived, body.expected_version)


@router.get("/characters/{character_id}/revisions")
def revisions(character_id: UUID, repo: SQLiteLibrary = Depends(library)):
    return repo.revisions(str(character_id))


@router.post("/characters/{character_id}/revisions/{revision_id}/restore")
def restore_revision(character_id: UUID, revision_id: UUID, body: ExpectedVersion, repo: SQLiteLibrary = Depends(library)):
    return repo.restore_revision(str(character_id), str(revision_id), body.expected_version)


@router.put("/characters/{character_id}/portrait")
def portrait(character_id: UUID, body: PortraitUpload, repo: SQLiteLibrary = Depends(library)):
    return repo.portrait(str(character_id), body.expected_version, body.data_base64)


@router.delete("/characters/{character_id}/portrait")
def remove_portrait(character_id: UUID, body: ExpectedVersion, repo: SQLiteLibrary = Depends(library)):
    return repo.portrait(str(character_id), body.expected_version)


@router.get("/portraits/{portrait_id}")
def portrait_image(portrait_id: UUID, repo: SQLiteLibrary = Depends(library)):
    return Response(repo.portrait_bytes(str(portrait_id)), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.get("/settings/response-defaults")
def defaults(repo: SQLiteLibrary = Depends(library)):
    return repo.defaults()


@router.put("/settings/response-defaults")
def save_defaults(body: DefaultsSave, repo: SQLiteLibrary = Depends(library)):
    return repo.save_defaults(body.model_dump())

