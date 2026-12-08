import asyncio
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from .library import LibraryError
from .library_api import library
from .voice_assets import MAX_UPLOAD
from .voice_catalog import VOICES,builtin_voice,speech_engine
from .voice_models import SimpleVoiceRequest,ReferenceTranscriptRequest
from .voice_models import (PresetCreate, PresetSave, PresetCopy, VoiceAssignment, VoiceRestore, TrimReference, PreviewRequest)

router = APIRouter(prefix="/api", tags=["Independent voices"])

def services(request: Request):
    library(request)
    return request.app.state

@router.get("/campaigns/{campaign_id}/voice-assets")
def assets(campaign_id: UUID, state=Depends(services)):
    return state.voice_assets.list(str(campaign_id))

@router.post("/campaigns/{campaign_id}/voice-assets", status_code=201)
async def upload(campaign_id: UUID, request: Request, filename: str = Query("reference", max_length=200),
                 start_seconds: float = Query(0, ge=0), end_seconds: float | None = Query(None, gt=0), state=Depends(services)):
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_UPLOAD: raise LibraryError(413, "Choose an audio recording smaller than 25 MiB.")
        chunks.append(chunk)
    return await asyncio.to_thread(state.voice_assets.upload, str(campaign_id), b"".join(chunks), filename, start_seconds, end_seconds)

@router.post("/voice-assets/{asset_id}/trim", status_code=201)
def trim(asset_id: UUID, body: TrimReference, state=Depends(services)):
    return state.voice_assets.trim(str(asset_id), body.start_seconds, body.end_seconds)

@router.get("/voice-assets/{asset_id}/audio")
def reference_audio(asset_id: UUID, original: bool = False, state=Depends(services)):
    import json
    from .voice_assets import MIME
    asset = state.voice_assets.get(str(asset_id), public=False)
    path = state.voice_assets.path(asset["original_path" if original else "normalized_path"])
    mime = MIME[json.loads(asset["source_json"])["format"]] if original else "audio/wav"
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=31536000, immutable"})

@router.get("/campaigns/{campaign_id}/voice-presets")
def presets(campaign_id: UUID, state=Depends(services)):
    return state.voice_store.list(str(campaign_id))

@router.get('/campaigns/{campaign_id}/voice-options')
def voice_options(campaign_id:UUID,state=Depends(services)):
    with state.library.db.connect() as db:campaign=state.library._campaign(db,str(campaign_id))
    return {'language':campaign['language'],'voices':[{'id':v[0],'name':v[1],'gender':v[2]} for v in VOICES[campaign['language']]]}

@router.put('/characters/{character_id}/voice-settings')
def simple_voice(character_id:UUID,body:SimpleVoiceRequest,state=Depends(services)):
    return state.voice_store.simple_save(str(character_id),body)

@router.get('/characters/{character_id}/voice-settings')
def get_simple_voice(character_id:UUID,state=Depends(services)):
    char=state.library.get(str(character_id))
    language=char['effective_preferences']['language']
    preset=state.voice_store.get(char['voice_preset_id']) if char['voice_preset_id'] else None
    settings=preset['settings'] if preset else {}
    source='builtin' if not preset or speech_engine(settings,language)=='kokoro' else 'recording'
    asset=state.voice_assets.get(preset['asset_id']) if preset and preset['asset_id'] else None
    from .voice_expression import supported
    return {'automatic_expression':char['automatic_expression'],'expression_supported':supported(state.settings,{'settings':settings}),
            'expression_available':state.settings.qwen_backend=='fast' and state.settings.speech_device=='cuda',
            'language':language,'voices':[{'id':v[0],'name':v[1],'gender':v[2]} for v in VOICES[language]],'asset':asset,
            'engine':speech_engine(settings,language) if preset else 'kokoro','reference_text':settings.get('reference_text',''),
            'qwen_setup':state.voice_setup.status(),
            'expected_character_version':char['version'],'expected_voice_revision_id':char['voice_revision_id'],
            'source':source,'builtin_voice':builtin_voice(settings,language),'asset_id':preset['asset_id'] if preset else None,
            'volume':settings.get('volume',1),'playback_speed':settings.get('playback_speed',1)}

@router.get('/voice-models/qwen3/setup')
def model_setup_status(state=Depends(services)):
    return state.voice_setup.status()

@router.post('/voice-models/qwen3/setup',status_code=202)
async def setup_model(state=Depends(services)):
    return await state.voice_setup.start()

@router.post('/voice-models/qwen3/setup/cancel')
async def cancel_setup(state=Depends(services)):
    return await state.voice_setup.cancel()

@router.post('/characters/{character_id}/reference-transcript')
async def reference_transcript(character_id:UUID,body:ReferenceTranscriptRequest,request:Request,state=Depends(services)):
    char=state.library.get(str(character_id));asset=state.voice_assets.get(str(body.asset_id),public=False)
    if asset['campaign_id']!=char['campaign_id']:raise LibraryError(422,'Choose a sample belonging to this campaign.')
    path=state.voice_assets.path(asset['normalized_path'])
    task=asyncio.create_task(state.coordinator.transcriber.transcribe_reference(path,char['effective_preferences']['language'],asset['normalized_sha256']))
    try:
        async with asyncio.timeout(state.settings.speech_timeout):
            while not task.done():
                if await request.is_disconnected():raise asyncio.CancelledError()
                await asyncio.sleep(.1)
            text=await task
        return {'asset_id':str(body.asset_id),'reference_sha256':asset['normalized_sha256'],'text':text}
    except TimeoutError:raise LibraryError(504,'Local transcription timed out. Retry or type the words in the sample.')
    except RuntimeError as exc:raise LibraryError(503,'Local transcription failed. Type the words in the sample or retry. '+str(exc))
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)

@router.post('/characters/{character_id}/voice-draft-preview',status_code=202)
async def draft_preview(character_id:UUID,body:SimpleVoiceRequest,state=Depends(services)):
    return await state.speech.submit_draft(str(character_id),body)

@router.post("/campaigns/{campaign_id}/voice-presets", status_code=201)
def create_preset(campaign_id: UUID, body: PresetCreate, state=Depends(services)):
    return state.voice_store.create(str(campaign_id), body.name, str(body.asset_id), body.settings.model_dump(mode="json"))

@router.put("/voice-presets/{preset_id}")
def save_preset(preset_id: UUID, body: PresetSave, state=Depends(services)):
    values = body.model_dump(mode="json")
    return state.voice_store.save(str(preset_id), values)

@router.post("/voice-presets/{preset_id}/copy", status_code=201)
def copy(preset_id: UUID, body: PresetCopy, state=Depends(services)):
    return state.voice_store.copy(str(preset_id), body.name, body.expected_version)

@router.get("/voice-presets/{preset_id}/revisions")
def revisions(preset_id: UUID, state=Depends(services)):
    return state.voice_store.revisions(str(preset_id))

@router.post("/voice-presets/{preset_id}/revisions/{revision_id}/restore")
def restore(preset_id: UUID, revision_id: UUID, body: VoiceRestore, state=Depends(services)):
    return state.voice_store.restore(str(preset_id), str(revision_id), body.expected_version, body.confirm_shared)

@router.put("/characters/{character_id}/voice")
def assign(character_id: UUID, body: VoiceAssignment, state=Depends(services)):
    return state.voice_store.assign(str(character_id), str(body.preset_id) if body.preset_id else None, body.expected_version)

@router.get("/speech/status")
def status(state=Depends(services)):
    return state.speech.status()

@router.post("/speech/prepare", status_code=202)
async def prepare(language: Literal['en','pt-BR']='en',character_id: UUID | None=None,state=Depends(services)):
    voice = None
    if character_id:
        character = state.library.get(str(character_id))
        voice = state.voice_store.snapshot(str(character_id), character['version'], character['voice_revision_id']).model_dump(mode='json')
        language = voice['language']
    return await state.speech.prepare(language, voice=voice)

@router.post("/speech/release")
async def release(state=Depends(services)):
    return await state.speech.release()

@router.post("/characters/{character_id}/voice-preview", status_code=202)
async def preview(character_id: UUID, body: PreviewRequest, state=Depends(services)):
    return await state.speech.submit(str(character_id), body)

@router.get("/speech/jobs/{job_id}")
def job(job_id: UUID, state=Depends(services)):
    return state.voice_store.job(str(job_id))

@router.post("/speech/jobs/{job_id}/cancel")
async def cancel(job_id: UUID, state=Depends(services)):
    return await state.speech.cancel(str(job_id))

@router.get("/speech/jobs/{job_id}/audio")
def generated_audio(job_id: UUID, state=Depends(services)):
    row = state.voice_store.job(str(job_id), internal=True)
    if row["state"] != "completed" or not row["artifact_path"]:
        raise LibraryError(409, "This preview has not completed successfully.")
    path = (state.settings.data_dir / row["artifact_path"]).resolve()
    if not path.is_relative_to(state.settings.data_dir / "assets" / "generated-audio") or not path.is_file():
        raise LibraryError(410, "Preview audio is unavailable. Test the voice again.")
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})

