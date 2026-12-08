from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from .library_api import library
from .library import LibraryError
from .conversation_models import Activate,ConversationCreate,ConversationEdit,Deactivate,SubmitTurn,Draft,Playback,Scope
from .conversation_models import SubmitGroup,CorrectGroup,ReplaceOverlap,ReplaceCapture
from .conversation_models import RecoverSource
from .reply_models import ReplySettings,ResolveInput
from .frame_models import FrameReview
from .handoff_models import RecorderHandoff
from .conversation_models import Command,Retry,AcceptRecording,ApplyDraft,CaptureMetadata,CorrectInput
from .conversation_models import ConversationDelete
from .conversation_models import ApplyModel,RetryCurrentModel
from .library_models import ExpectedVersion

router=APIRouter(prefix="/api",tags=["Conversation activation"])
def state(request:Request):
    library(request)
    return request.app.state

@router.get("/characters/{character_id}/conversations")
def conversations(character_id:UUID,s=Depends(state)): return s.conversations.list(str(character_id))

@router.post("/characters/{character_id}/conversations",status_code=201)
def create(character_id:UUID,body:ConversationCreate,s=Depends(state)): return s.conversations.create(str(character_id),body.title)

@router.put("/conversations/{conversation_id}")
async def edit(conversation_id:UUID,body:ConversationEdit,s=Depends(state)): return await s.coordinator.edit(str(conversation_id),body)

@router.delete("/conversations/{conversation_id}")
async def delete(conversation_id:UUID,body:ConversationDelete,s=Depends(state)):
    return await s.coordinator.delete(str(conversation_id),body.expected_version,body.identity_policy,body.expected_identity_etag)

@router.get('/conversations/{conversation_id}/identity-impact')
def identity_impact(conversation_id:UUID,s=Depends(state)):
    from .conversation_delete import identity_impact
    with s.library.db.connect() as db:
        s.conversations._conversation(db,str(conversation_id))
        return identity_impact(db,str(conversation_id))

@router.get("/conversations/{conversation_id}/turns")
def history(conversation_id:UUID,s=Depends(state)): return s.conversations.history(str(conversation_id))

@router.get("/coordinator/state")
def recover(client_id:UUID,after:int=Query(0,ge=0),recording_id:UUID|None=None,s=Depends(state)):
    value=s.conversations.state(str(client_id),after)
    with s.db.connect() as db:
        ids=[r[0] for r in db.execute("SELECT r.id FROM recordings r LEFT JOIN recording_speakers s ON s.recording_id=r.id WHERE r.client_id=? AND r.conversation_id=? AND r.state NOT IN ('cancelled','submitted') ORDER BY COALESCE(s.capture_sequence,0),r.created_at,r.id LIMIT 10",(str(client_id),value['activation']['conversation_id'] if value['activation'] else ''))]
        if recording_id and str(recording_id) not in ids and value['activation']:
            selected=db.execute("SELECT id FROM recordings WHERE id=? AND client_id=? AND conversation_id=? AND state NOT IN ('cancelled','submitted')",(str(recording_id),str(client_id),value['activation']['conversation_id'])).fetchone()
            if selected:ids.append(selected[0])
        from .capture_repairs import CaptureRepairs
        pending_count=CaptureRepairs.waiting_count(db,value['activation']['conversation_id'],str(client_id)) if value['activation'] else 0
    value['recordings']=[s.conversations.recording(rid) for rid in ids]
    return {**value,"pending_capture_count":pending_count,"worker":s.coordinator.status()}

@router.post('/activations/{activation_id}/prepare',status_code=202)
async def prepare(activation_id:UUID,body:Scope,s=Depends(state)):return s.coordinator.prepare(str(activation_id),str(body.client_id))

@router.get('/activations/{activation_id}/pending-recorder-sessions')
def pending_recorder_sessions(activation_id:UUID,client_id:UUID,s=Depends(state)):
    from .recorder_handoffs import RecorderHandoffs
    return RecorderHandoffs(s.conversations).preview(str(activation_id),str(client_id))

@router.post('/activations/{activation_id}/take-over-recorder')
async def take_over_recorder(activation_id:UUID,body:RecorderHandoff,s=Depends(state)):
    return await s.coordinator.take_over_recorder(str(activation_id),body)

@router.post('/activations/{activation_id}/interrupt')
async def interrupt(activation_id:UUID,body:Command,s=Depends(state)):return await s.coordinator.interrupt(str(activation_id),str(body.client_id),str(body.command_id))

@router.get('/conversations/{conversation_id}/pending-inputs')
def pending_inputs(conversation_id:UUID,s=Depends(state)):
    from .reply_sources import ReplySources
    return ReplySources(s.conversations).summary(str(conversation_id))

@router.put('/conversations/{conversation_id}/reply-settings')
async def reply_settings(conversation_id:UUID,body:ReplySettings,s=Depends(state)):
    return await s.coordinator.reply_settings(str(conversation_id),body)

@router.post('/activations/{activation_id}/answer-pending',status_code=202)
async def answer_pending(activation_id:UUID,body:Command,s=Depends(state)):
    return await s.coordinator.answer_pending(str(activation_id),body)

@router.post('/activations/{activation_id}/inputs/{turn_id}/resolve')
async def resolve_pending(activation_id:UUID,turn_id:UUID,body:ResolveInput,s=Depends(state)):
    return await s.coordinator.resolve_pending(str(activation_id),str(turn_id),body)

@router.post('/activations/{activation_id}/apply-profile-draft')
async def apply_draft(activation_id:UUID,body:ApplyDraft,s=Depends(state)):return await s.coordinator.apply_draft(str(activation_id),body)

@router.post('/activations/{activation_id}/turns/{turn_id}/retry',status_code=202)
async def retry(activation_id:UUID,turn_id:UUID,body:Retry,s=Depends(state)):return await s.coordinator.retry(str(activation_id),str(turn_id),body)

@router.post('/activations/{activation_id}/apply-model')
async def apply_model(activation_id:UUID,body:ApplyModel,s=Depends(state)):return await s.coordinator.apply_model(str(activation_id),body)

@router.post('/activations/{activation_id}/turns/{turn_id}/retry-current-model',status_code=202)
async def retry_current_model(activation_id:UUID,turn_id:UUID,body:RetryCurrentModel,s=Depends(state)):return await s.coordinator.retry(str(activation_id),str(turn_id),body)

@router.get('/turns/{turn_id}/attempts')
def attempts(turn_id:UUID,s=Depends(state)):
    import json
    s.conversations.turn(str(turn_id))
    with s.db.connect() as db:
        values=[]
        for row in db.execute('SELECT * FROM turn_attempts WHERE turn_id=? ORDER BY attempt',(str(turn_id),)):
            value=json.loads(row['snapshot_json']);value.pop('input_path',None);value['config']=s.conversations._public_activation({'config':value['config']})['config'];values.append(value)
        return values

@router.post('/activations/{activation_id}/turns/{turn_id}/correct-input')
async def correct_input(activation_id:UUID,turn_id:UUID,body:CorrectInput,s=Depends(state)):
    return await s.coordinator.correct_input(str(activation_id),str(turn_id),body)

@router.get('/turns/{turn_id}/input-corrections')
def input_corrections(turn_id:UUID,s=Depends(state)):
    import json
    s.conversations.turn(str(turn_id))
    with s.db.connect() as db:
        result=[]
        for row in db.execute('SELECT * FROM input_corrections WHERE turn_id=? ORDER BY revision',(str(turn_id),)):
            value=dict(row);before=json.loads(value.pop('before_json'));before.pop('input_path',None);before.pop('request_hash',None);before['config']=s.conversations._public_activation({'config':before['config']})['config']
            value['before']=before;value['after']=json.loads(value.pop('after_json'));value['affected_turn_ids']=json.loads(value.pop('affected_turn_ids_json'));value.pop('request_hash')
            value['playback_receipts']=[dict(receipt) for chunk in before.get('audio_chunks',[]) if (receipt:=db.execute('SELECT id,played_seconds,playback_complete FROM turn_audio_chunks WHERE id=? AND turn_id=?',(chunk['chunk_id'],str(turn_id))).fetchone())]
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='input_boundary_revisions'").fetchone():
                boundary=db.execute('SELECT revision,before_revision,mapping_json FROM input_boundary_revisions WHERE correction_id=?',(value['id'],)).fetchone()
                if boundary:value['boundary_revision']={'revision':boundary['revision'],'before_revision':boundary['before_revision'],'mapping':json.loads(boundary['mapping_json'])}
            result.append(value)
        return result

@router.get('/conversations/{conversation_id}/summaries')
def summaries(conversation_id:UUID,s=Depends(state)):
    import json
    with s.db.connect() as db:
        s.conversations._conversation(db,str(conversation_id))
        return [{**dict(r),'source_ids':json.loads(r['source_ids_json'])} for r in db.execute('SELECT * FROM conversation_summaries WHERE conversation_id=? ORDER BY created_at DESC',(str(conversation_id),))]

@router.post('/activations/{activation_id}/overlap-replacements')
async def replace_overlap(activation_id:UUID,body:ReplaceOverlap,s=Depends(state)):
    return await s.coordinator.replace_overlap(str(activation_id),body)

@router.get('/activations/{activation_id}/recordings/{recording_id}/repair-source')
def repair_source(activation_id:UUID,recording_id:UUID,client_id:UUID,s=Depends(state)):
    from .capture_repairs import CaptureRepairs
    return CaptureRepairs(s.conversations).preview(str(activation_id),str(recording_id),str(client_id))

@router.post('/activations/{activation_id}/capture-replacements')
async def replace_capture(activation_id:UUID,body:ReplaceCapture,s=Depends(state)):
    return await s.coordinator.replace_capture(str(activation_id),body)

@router.post('/activations/{activation_id}/capture-recoveries/{reservation_id}/commit')
async def commit_capture_recovery(activation_id:UUID,reservation_id:UUID,body:Scope,s=Depends(state)):
    return await s.coordinator.commit_capture_recovery(str(activation_id),str(reservation_id),str(body.client_id))

@router.get('/activations/{activation_id}/capture-recoveries/{reservation_id}')
def saved_capture_recovery(activation_id:UUID,reservation_id:UUID,client_id:UUID,s=Depends(state)):
    from .capture_repairs import CaptureRepairs
    return CaptureRepairs(s.conversations).saved(str(activation_id),str(reservation_id),str(client_id))

@router.get('/conversations/{conversation_id}/overlap-replacements')
def overlap_history(conversation_id:UUID,s=Depends(state)):
    from .overlap_replacements import OverlapReplacements
    return OverlapReplacements(s.conversations).history(str(conversation_id))

@router.post("/coordinator/activate")
async def activate(body:Activate,s=Depends(state)): return await s.coordinator.activate(body)

@router.post("/activations/{activation_id}/deactivate")
async def deactivate(activation_id:UUID,body:Deactivate,s=Depends(state)): return await s.coordinator.deactivate(str(activation_id),body)

@router.put("/activations/{activation_id}/draft")
def draft(activation_id:UUID,body:Draft,s=Depends(state)): return s.conversations.draft(str(activation_id),str(body.client_id),body.text)

@router.post("/activations/{activation_id}/turns",status_code=202)
async def submit(activation_id:UUID,body:SubmitTurn,s=Depends(state)): return await s.coordinator.submit(str(activation_id),str(body.client_id),str(body.command_id),body.text,attribution=body.attribution,delivery=body.delivery(),close_now=body.close_now)

@router.post('/activations/{activation_id}/input-groups',status_code=202)
async def submit_group(activation_id:UUID,body:SubmitGroup,s=Depends(state)):
    return await s.coordinator.submit_group(str(activation_id),body)

@router.post('/activations/{activation_id}/input-groups/{turn_id}/revise-boundaries')
async def revise_boundaries(activation_id:UUID,turn_id:UUID,body:CorrectGroup,s=Depends(state)):
    return await s.coordinator.correct_group(str(activation_id),str(turn_id),body,boundaries=True)

@router.get('/activations/{activation_id}/turns/{turn_id}/source-analyses')
def accepted_sources(activation_id:UUID,turn_id:UUID,client_id:UUID,s=Depends(state)):
    from .recording_analysis import RecordingAnalysis
    from .source_frames import SourceFrames
    with s.library.db.connect() as db:
        active=s.conversations._active(db,str(activation_id),str(client_id));turn=s.conversations.turn(str(turn_id))
        if turn['conversation_id']!=active['conversation_id']:raise LibraryError(409,'Source analyses belong to their original NPC conversation.')
        rows=list(db.execute('SELECT r.id AS recording_id,b.analysis_id,r.original_text,r.review_text FROM recordings r LEFT JOIN recording_group_sources b ON b.recording_id=r.id WHERE r.turn_id=? AND r.state=\'submitted\' ORDER BY r.created_at,r.id',(str(turn_id),)))
        result=[]
        for row in rows:
            analysis=db.execute('SELECT * FROM recording_analyses WHERE id=?',(row['analysis_id'],)).fetchone()
            result.append({'recording_id':row['recording_id'],'analysis':RecordingAnalysis.describe(analysis),'original_text':row['original_text'],'review_text':row['review_text'],'frames':SourceFrames(s.conversations).state(db,row['recording_id'])})
        from .capture_repairs import CaptureRepairs
        if CaptureRepairs.supported(db):
            original=db.execute('SELECT r.id,r.original_text,r.review_text FROM capture_replacements c JOIN input_groups g ON g.id=c.replacement_group_id JOIN recordings r ON r.id=c.original_recording_id WHERE g.turn_id=?',(str(turn_id),)).fetchone()
            if original:result.append({'recording_id':original['id'],'analysis':None,'original_text':original['original_text'],'review_text':original['review_text'],'whole_source_superseded':True})
        if not rows and turn['input_kind']=='audio':result.append({'recording_id':None,'analysis':None,'original_text':turn['original_transcript'] or turn['user_text'],'review_text':turn['user_text'],'source_audio_url':f'/api/activations/{activation_id}/turns/{turn_id}/source-audio?client_id={client_id}'})
        return result

@router.get('/activations/{activation_id}/turns/{turn_id}/source-audio')
def direct_source_audio(activation_id:UUID,turn_id:UUID,client_id:UUID,s=Depends(state)):
    from fastapi.responses import FileResponse
    from .portability import asset_path
    with s.library.db.connect() as db:
        active=s.conversations._active(db,str(activation_id),str(client_id));turn=db.execute('SELECT * FROM conversation_turns WHERE id=?',(str(turn_id),)).fetchone()
        if not turn or turn['conversation_id']!=active['conversation_id'] or turn['input_kind']!='audio' or not turn['input_path']:raise LibraryError(409,'Original audio belongs to its accepted conversation.')
        path=asset_path(s.settings.data_dir,turn['input_path'])
        if not path.is_relative_to((s.settings.data_dir/'assets/input-audio').resolve()) or not path.is_file():raise LibraryError(410,'Original audio is unavailable. The transcript remains saved; restore its source from a backup if needed.')
        return FileResponse(path,media_type='audio/wav' if path.read_bytes()[:4]==b'RIFF' else 'application/octet-stream')

@router.post('/activations/{activation_id}/input-groups/{turn_id}/correct')
async def correct_group(activation_id:UUID,turn_id:UUID,body:CorrectGroup,s=Depends(state)):
    return await s.coordinator.correct_group(str(activation_id),str(turn_id),body)

@router.post("/activations/{activation_id}/audio-turns",status_code=202)
async def audio_turn(activation_id:UUID,client_id:UUID,command_id:UUID,request:Request,s=Depends(state)):
    chunks=[]; size=0
    async for chunk in request.stream():
        size+=len(chunk)
        if size>8*1024*1024: raise LibraryError(413,"Recording exceeds 8 MiB. Record at most 60 seconds.")
        chunks.append(chunk)
    if not size: raise LibraryError(422,"The recording is empty. Record again or type your message.")
    return await s.coordinator.submit(str(activation_id),str(client_id),str(command_id),raw=b"".join(chunks))

@router.post('/activations/{activation_id}/recordings',status_code=202)
async def recording(activation_id:UUID,client_id:UUID,command_id:UUID,request:Request,capture:str|None=Query(None,max_length=1200),origin_activation_id:UUID|None=None,s=Depends(state)):
    try:metadata=CaptureMetadata.model_validate_json(capture) if capture else None
    except ValueError as exc:raise LibraryError(422,'Invalid table capture metadata.') from exc
    chunks=[];size=0
    async for chunk in request.stream():
        size+=len(chunk)
        if size>8*1024*1024:raise LibraryError(413,'Recording exceeds 8 MiB. Send a shorter utterance.')
        chunks.append(chunk)
    if not size:raise LibraryError(422,'Recording is empty.')
    return await s.coordinator.recording(str(activation_id),str(client_id),str(command_id),b''.join(chunks),metadata,str(origin_activation_id) if origin_activation_id else None)

@router.post('/activations/{activation_id}/recordings/{recording_id}/submit',status_code=202)
async def accept(activation_id:UUID,recording_id:UUID,body:AcceptRecording,s=Depends(state)):return await s.coordinator.accept_recording(str(activation_id),str(recording_id),body)

@router.post('/activations/{activation_id}/recordings/{recording_id}/recover-source')
async def recover_source(activation_id:UUID,recording_id:UUID,body:RecoverSource,s=Depends(state)):
    from .capture_chains import CaptureChains
    async with s.coordinator.lock:return CaptureChains(s.conversations).decide(str(activation_id),str(recording_id),body)

@router.post('/activations/{activation_id}/recordings/{recording_id}/review-frames')
async def review_frames(activation_id:UUID,recording_id:UUID,body:FrameReview,s=Depends(state)):
    from .source_frames import SourceFrames
    async with s.coordinator.lock:return SourceFrames(s.conversations).decide(str(activation_id),str(recording_id),body)

@router.post('/activations/{activation_id}/recordings/{recording_id}/analyze-words',status_code=202)
async def analyze_words(activation_id:UUID,recording_id:UUID,body:Scope,s=Depends(state)):
    return await s.coordinator.analyze_source_words(str(activation_id),str(recording_id),str(body.client_id))

@router.get('/activations/{activation_id}/recordings/{recording_id}/source-audio')
def recording_audio(activation_id:UUID,recording_id:UUID,client_id:UUID,track_id:UUID|None=None,s=Depends(state)):
    from fastapi.responses import FileResponse
    from .portability import asset_path
    with s.conversations.library.db.connect() as db:
        active=s.conversations._active(db,str(activation_id),str(client_id));capture=db.execute('SELECT * FROM recordings WHERE id=?',(str(recording_id),)).fetchone()
        from .capture_repairs import CaptureRepairs
        retained=CaptureRepairs.supported(db) and db.execute('SELECT 1 FROM capture_replacements c JOIN input_groups g ON g.id=c.replacement_group_id WHERE c.original_recording_id=? AND g.conversation_id=?',(str(recording_id),active['conversation_id'])).fetchone()
        if not capture or capture['conversation_id']!=active['conversation_id'] or capture['client_id']!=str(client_id) and capture['state']!='submitted' and not retained:raise LibraryError(409,'Pending source audio belongs to its original conversation and recorder session; accepted recordings and their linked originals can be replayed in their conversation.')
        analysis=db.execute('SELECT normalized_path FROM recording_analyses WHERE recording_id=? ORDER BY revision DESC LIMIT 1',(str(recording_id),)).fetchone()
        relative=analysis['normalized_path'] if analysis and analysis['normalized_path'] else capture['input_path']
        if track_id:
            track=db.execute('SELECT * FROM recording_voice_tracks WHERE id=? AND recording_id=?',(str(track_id),str(recording_id))).fetchone()
            if not track:raise LibraryError(404,'Separated voice track not found in this recording.')
            relative=track['normalized_path']
        path=asset_path(s.settings.data_dir,relative)
        if not path.is_file():raise LibraryError(410,'Source audio is missing; the original word transcript remains available.')
        return FileResponse(path,media_type='audio/wav' if analysis and analysis['normalized_path'] else 'application/octet-stream')

@router.post('/activations/{activation_id}/recordings/{recording_id}/retry',status_code=202)
async def retry_recording(activation_id:UUID,recording_id:UUID,body:Scope,s=Depends(state)):return await s.coordinator.retry_recording(str(activation_id),str(recording_id),str(body.client_id))

@router.post('/activations/{activation_id}/recordings/{recording_id}/discard')
def discard(activation_id:UUID,recording_id:UUID,body:Scope,s=Depends(state)):
    capture=s.conversations.recording(str(recording_id))
    with s.conversations.library.transaction() as db:
        active=s.conversations._active(db,str(activation_id),str(body.client_id))
        if capture['conversation_id']!=active['conversation_id'] or capture['client_id']!=str(body.client_id):raise LibraryError(409,'Recording belongs to another conversation.')
        if capture['state']=='submitted':raise LibraryError(409,'The transcript was already submitted.')
        db.execute("UPDATE recordings SET state='cancelled' WHERE id=?",(str(recording_id),))
    return {'discarded':True}

@router.post("/activations/{activation_id}/turns/{turn_id}/playback")
def playback(activation_id:UUID,turn_id:UUID,body:Playback,s=Depends(state)): return s.conversations.playback(str(activation_id),str(turn_id),body)

@router.post("/activations/{activation_id}/turns/{turn_id}/replay")
def replay(activation_id:UUID,turn_id:UUID,body:Scope,chunk_id:UUID|None=None,s=Depends(state)): return s.coordinator.audio(str(activation_id),str(turn_id),str(body.client_id),True,str(chunk_id) if chunk_id else None)

@router.get("/activations/{activation_id}/turns/{turn_id}/audio")
def generated(activation_id:UUID,turn_id:UUID,client_id:UUID,chunk_id:UUID|None=None,replay:bool=False,s=Depends(state)):
    from .voice_api import generated_audio
    envelope=s.coordinator.audio(str(activation_id),str(turn_id),str(client_id),replay,str(chunk_id) if chunk_id else None)
    try:return generated_audio(UUID(envelope["speech_job_id"]),s)
    except LibraryError as exc:
        if exc.status==410:
            with s.conversations.library.transaction() as db:db.execute("UPDATE conversation_turns SET state='failed',error='Speech asset is missing. Retry the reply to regenerate it.' WHERE id=? AND state IN ('completed','synthesizing')",(str(turn_id),))
        raise
