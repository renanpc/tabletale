from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from .library import LibraryError
from .library_api import library
from .speaker_models import ConfirmEnrollment, DeleteProfile, DeleteEnrollmentDraft, CalibrationRequest, IdentificationRequest,SpeakerModelSelection
from .speakers import MAX_UPLOAD

router=APIRouter(prefix='/api',tags=['Private local speaker enrollment'])


def service(request:Request):
    library(request)
    return request.app.state.speakers


async def audio(request):
    parts=[];size=0
    async for chunk in request.stream():
        size+=len(chunk)
        if size>MAX_UPLOAD:raise LibraryError(413,'Choose an audio recording smaller than 8 MiB.')
        parts.append(chunk)
    return b''.join(parts)


@router.get('/speaker-engine')
def status(s=Depends(service)):return s.status()


@router.post('/speaker-engine/prepare')
async def prepare(s=Depends(service)):
    await s.prepare();await s.prepare_short_answers();return s.status()


@router.post('/speaker-engine/model')
async def select_model(body:SpeakerModelSelection,request:Request,s=Depends(service)):
    state=request.app.state;coordinator=state.coordinator
    if coordinator.running or not coordinator.queue.empty() or coordinator.recording_tasks or coordinator.preparation_tasks:raise LibraryError(409,'Pause conversation and wait for processing to finish before changing the recognition model.')
    from .speaker_switch import switch
    result=await switch(s,body.model,body.expected_model_id)
    state.settings=s.settings;coordinator.settings=s.settings
    return result


@router.get('/campaigns/{campaign_id}/speaker-enrollment')
def enrollment(campaign_id:UUID,s=Depends(service)):return s.list(str(campaign_id))


@router.post('/players/{player_id}/speaker-enrollments',status_code=201)
async def upload(player_id:UUID,request:Request,sample_tag:Literal['natural','acting']='natural',s=Depends(service)):
    return await s.upload(str(player_id),await audio(request),sample_tag=sample_tag)


@router.post('/players/{player_id}/speaker-profile')
async def confirm(player_id:UUID,body:ConfirmEnrollment,s=Depends(service)):return await s.confirm(str(player_id),body)


@router.delete('/players/{player_id}/speaker-enrollments')
async def discard_draft(player_id:UUID,body:DeleteEnrollmentDraft,s=Depends(service)):
    return await s.discard_draft(str(player_id),[str(v) for v in body.sample_ids])


@router.delete('/players/{player_id}/speaker-profile')
async def delete(player_id:UUID,body:DeleteProfile,s=Depends(service)):return await s.delete_profile(str(player_id),body.expected_version)


@router.post('/table-sessions/{session_id}/speaker-probes',status_code=201)
async def probe(session_id:UUID,request:Request,split:Literal['calibration','held_out']=Query(...),expected_player_id:UUID|None=None,s=Depends(service)):
    return await s.upload(str(session_id),await audio(request),split=split,expected_player_id=str(expected_player_id) if expected_player_id else None)


@router.post('/table-sessions/{session_id}/speaker-calibration')
async def calibration(session_id:UUID,body:CalibrationRequest,s=Depends(service)):return await s.calibrate(str(session_id),body.probe_ids)


@router.post('/table-sessions/{session_id}/speaker-identification')
async def identify(session_id:UUID,body:IdentificationRequest,s=Depends(service)):return await s.identify(str(session_id),body.probe_id,body.allow_anonymous)
