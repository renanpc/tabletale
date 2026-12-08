"""Durable source clocks and conservative multi-speaker review drafts."""
import asyncio
import hashlib
import io
import json
from math import gcd
from pathlib import Path
from uuid import UUID,uuid5

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from .library import LibraryError,identifier,timestamp
from .utterance_alignment import align_utterances


def normalize_source(root,capture):
    root=Path(root).resolve();original=(root/capture['input_path']).resolve()
    if not original.is_relative_to(root/'assets/input-audio') or not original.is_file():raise LibraryError(410,'Original recording audio is unavailable.')
    raw=original.read_bytes();sha=hashlib.sha256(raw).hexdigest()
    try:
        with sf.SoundFile(io.BytesIO(raw)) as audio:
            rate=audio.samplerate
            if audio.channels not in (1,2) or not 8000<=rate<=96000 or not .2<=len(audio)/rate<=60:raise ValueError('Use 0.2–60 seconds of mono/stereo audio at 8–96 kHz.')
            samples=audio.read(dtype='float32',always_2d=True).mean(axis=1)
    except (ValueError,RuntimeError,sf.LibsndfileError) as exc:raise LibraryError(422,'Multi-speaker capture needs PCM WAV or supported local audio. Original audio is retained. '+str(exc)) from exc
    if not np.isfinite(samples).all():raise LibraryError(422,'Recording contains invalid samples.')
    if rate!=16000:
        divisor=gcd(rate,16000);samples=resample_poly(samples,16000//divisor,rate//divisor)
    if not 3200<=len(samples)<=960000:raise LibraryError(422,'Recording is outside the 0.2–60 second source-clock limit.')
    output=io.BytesIO();sf.write(output,samples,16000,format='WAV',subtype='PCM_16');normalized=output.getvalue()
    relative=f"assets/input-audio/{capture['id']}.normalized.wav";destination=root/relative;temporary=destination.with_suffix('.tmp')
    temporary.write_bytes(normalized);temporary.replace(destination)
    return {'path':destination,'normalized_path':relative,'normalized_sha256':hashlib.sha256(normalized).hexdigest(),'source_sha256':sha,'sample_count':len(samples)}


def unresolved_timeline(count,reason):
    return {'sample_rate':16000,'sample_count':count,'segments':[{'start_sample':0,'end_sample':count,'speaker':None,'state':'unassigned'}],
            'requires_review':True,'unavailable_reason':reason}


class RecordingAnalysis:
    def __init__(self,store):self.store=store;self.library=store.library

    @staticmethod
    def latest(db,rid):
        row=db.execute('SELECT * FROM recording_analyses WHERE recording_id=? ORDER BY revision DESC LIMIT 1',(rid,)).fetchone()
        return RecordingAnalysis.describe(row)

    @staticmethod
    def describe(row):
        if not row:return None
        result=dict(row)
        for column in ('transcript','diarization','draft'):result[column]=json.loads(result.pop(column+'_json'))
        result.pop('normalized_path',None)
        return result

    async def run(self,capture,language,transcriber,speakers):
        source=await asyncio.to_thread(normalize_source,self.store.settings.data_dir,capture)
        if not hasattr(transcriber,'transcribe_detailed'):raise LibraryError(503,'Local ASR does not support word timestamps. Original recording retained; recover the local runtime before retrying.')
        metadata=capture['speaker']['capture'];session=metadata['table_session_id']
        from .capture_choices import bypassed,bypass_draft,apply_modes
        skip_recognition=bypassed(metadata)
        excluded=bool(not skip_recognition and speakers and hasattr(speakers,'excludes_capture') and await speakers.excludes_capture({source['source_sha256'],source['normalized_sha256']}))
        async def segmentation():
            if skip_recognition:return unresolved_timeline(source['sample_count'],'Speaker recognition bypassed by the captured choice.')
            if excluded:return unresolved_timeline(source['sample_count'],'Known NPC reference/generated speech. No physical speaker or anonymous identity inferred.')
            if metadata.get('playback_active'):return unresolved_timeline(source['sample_count'],'NPC playback was active. Possible echo/player overlap requires explicit review; no physical identity inferred.')
            if not speakers or not hasattr(speakers,'segment_capture'):return unresolved_timeline(source['sample_count'],'Local segmentation is unavailable; assign boundaries and speakers manually.')
            try:return await speakers.segment_capture(session,source['path'])
            except Exception as exc:return unresolved_timeline(source['sample_count'],'Segmentation unavailable; manual review required. '+str(exc))
        async def transcription():return await asyncio.wait_for(transcriber.transcribe_detailed(source['path'],language),self.store.settings.speech_timeout)
        transcript,diarization=await asyncio.gather(transcription(),segmentation())
        if transcript.get('sample_count')!=source['sample_count'] or transcript.get('sample_rate')!=16000:raise LibraryError(422,'ASR returned a different source clock; original recording retained for review/retry.')
        if not transcript.get('words') or not transcript.get('text','').strip():raise LibraryError(422,'No complete source words were recognized. Retain the recording for manual recovery or repeat the speech.')
        try:draft=align_utterances(transcript,diarization)
        except (ValueError,KeyError,TypeError) as exc:
            # A broken segmenter cannot discard otherwise valid ASR words.
            diarization=unresolved_timeline(source['sample_count'],'Invalid segmentation output; manual boundaries required. '+str(exc));draft=align_utterances(transcript,diarization)
        analysis_id=identifier();timings={}
        from time import perf_counter
        started=perf_counter()
        completed=None
        # Recognize the complete PCM turn rather than punctuation/word crops.
        # Every proposed voice/sentence is checked independently; labels alone
        # never grant a physical identity. Preserve original boundary evidence.
        if not skip_recognition and metadata.get('detect_speakers') and not excluded and not metadata.get('playback_active') and speakers and hasattr(speakers,'verify_complete_turns'):
            from .complete_turns import candidates
            turns=candidates(transcript,diarization,analysis_id)
            try:verified=await speakers.verify_complete_turns(session,source['path'],turns) if turns else None
            except Exception:verified=None
            if verified and len(verified)==len(turns):
                consistent=True
                for turn,decision in zip(turns,verified):
                    selection=decision.get('suggested_selection') or {}
                    if not selection.get('casting_id') or metadata.get('casting_versions',{}).get(selection['casting_id'])!=selection['expected_casting_version']:consistent=False;break
                    from .table_store import TableStore
                    try:
                        with self.library.db.connect() as db:decision['preview']=TableStore(self.library).resolve(db,capture['character_id'],selection)
                    except LibraryError:consistent=False;break
                    turn.pop('checks',None)
                    turn.pop('word_ranges',None)
                    turn['transcript_review_required']=turn.pop('weak_text_review_required',turn['transcript_review_required']) or not decision.get('audio_alignment_confirmed',True)
                    turn.pop('alignment_review_words',None);turn['decision']=decision
                if consistent:
                    completed=turns
        for index,utterance in enumerate(draft['utterances']):
            utterance['id']=str(uuid5(UUID(analysis_id),':'.join(map(str,utterance['word_ids']))))
            decision={'state':'uncertain','reason':'Assign the speaker independently for this source span.','candidates':[]}
            # Capture-local diarization labels are hints, never identity keys.
            # Unknown/overlap words do not inherit an adjacent matched voice.
            if excluded:decision={'state':'excluded_echo','reason':'Known NPC audio; review manually as GM. No physical identity was inferred.','candidates':[]}
            elif not completed and not skip_recognition and utterance['state']=='clean' and speakers and not metadata.get('playback_active') and index<32 and utterance['end_sample']-utterance['start_sample']>=24000:
                try:decision=await speakers.analyze_capture(session,source['path'],start_sample=utterance['start_sample'],end_sample=utterance['end_sample'])
                except Exception as exc:decision={'state':'uncertain','reason':'Independent speaker matching unavailable. '+str(exc),'candidates':[]}
            elif utterance['state']!='clean':decision['reason']='Boundary, alignment or overlap is uncertain. Check the original words and select the intended speaker manually.'
            elif index>=32:decision['reason']='Automatic matching budget reached. All source words are retained; assign remaining spans manually.'
            else:decision['reason']='Speech span is too short for reliable independent matching; assign this speaker manually.'
            selection=decision.get('suggested_selection') or {}
            if selection.get('casting_id') and metadata.get('casting_versions',{}).get(selection['casting_id'])!=selection['expected_casting_version']:
                decision={**decision,'state':'uncertain','reason':'Casting changed after capture. Select the intended portrayal manually.'};decision.pop('suggested_selection',None)
            if decision.get('suggested_selection'):
                from .table_store import TableStore
                try:
                    with self.library.db.connect() as db:decision['preview']=TableStore(self.library).resolve(db,capture['character_id'],decision['suggested_selection'])
                except LibraryError as exc:
                    decision={**decision,'state':'uncertain','reason':exc.detail};decision.pop('suggested_selection',None)
            utterance['decision']=decision
        timings['independent_matching_seconds']=round(perf_counter()-started,4)
        if completed:
            draft['boundary_review_utterances']=draft['utterances'];draft['utterances']=completed
        # A coarse diarization cluster may contain different people. Never copy
        # another phrase's identity onto short speech, or discard independent
        # qualified matches merely because their coarse cluster is the same.
        if not completed and not skip_recognition and metadata.get('detect_speakers') and not excluded and not metadata.get('playback_active') and not diarization.get('overlap_spans') and not diarization.get('unavailable_reason') and speakers and hasattr(speakers,'verify_capture_phrases') and any(u['state']!='clean' or u['decision']['state']!='matched' for u in draft['utterances']):
            from .phrase_consistency import review_phrases
            phrases=review_phrases(transcript,diarization)
            try:verified=await speakers.verify_capture_phrases(session,source['path'],phrases) if phrases else None
            except Exception:verified=None # Original independent review stays available.
            if verified and len(verified)==len(phrases):
                for phrase,decision in zip(phrases,verified):
                    phrase['id']=str(uuid5(UUID(analysis_id),':'.join(map(str,phrase['word_ids']))))
                    selection=decision.get('suggested_selection') or {}
                    if selection.get('casting_id') and metadata.get('casting_versions',{}).get(selection['casting_id'])!=selection['expected_casting_version']:
                        decision={**decision,'state':'uncertain','reason':'Casting changed after capture. Confirm the speaker.'};decision.pop('suggested_selection',None)
                    elif selection:
                        from .table_store import TableStore
                        try:
                            with self.library.db.connect() as db:decision['preview']=TableStore(self.library).resolve(db,capture['character_id'],selection)
                        except LibraryError as exc:
                            decision={**decision,'state':'uncertain','reason':exc.detail};decision.pop('suggested_selection',None)
                    phrase['decision']=decision
                draft['boundary_review_utterances']=draft['utterances'];draft['utterances']=phrases
        # A brief uncertain gap inside one sentence must not force a sequence of
        # tiny identity questions. Verify the complete source and every clean
        # region independently; an overlap or conflicting match cannot qualify.
        from .speech_turns import bridged_regions,review_turns
        if not completed and not skip_recognition and metadata.get('detect_speakers') and not excluded and not metadata.get('playback_active') and speakers and hasattr(speakers,'verify_capture_phrases') and any(u['state']!='clean' for u in draft['utterances']):
            regions=bridged_regions(transcript,diarization)
            try:verified=await speakers.verify_capture_phrases(session,source['path'],regions) if regions else None
            except Exception:verified=None
            if verified and len(verified)==len(regions):
                decision=verified[0];selection=decision.get('suggested_selection') or {}
                existing=[u['decision'].get('player_id') for u in draft['utterances'] if u['decision']['state']=='matched']
                consistent=decision.get('state')=='matched' and bool(decision.get('player_id')) and all(v.get('player_id')==decision.get('player_id') for v in verified) and all(v==decision.get('player_id') for v in existing)
                if consistent and selection.get('casting_id') and metadata.get('casting_versions',{}).get(selection['casting_id'])==selection['expected_casting_version']:
                    from .table_store import TableStore
                    try:
                        with self.library.db.connect() as db:decision['preview']=TableStore(self.library).resolve(db,capture['character_id'],selection)
                    except LibraryError:consistent=False
                else:consistent=False
                if consistent:
                    ids=[w['word_id'] for w in transcript['words']]
                    draft['boundary_review_utterances']=draft['utterances']
                    draft['utterances']=[{'id':str(uuid5(UUID(analysis_id),':'.join(map(str,ids)))),'order':0,'text':transcript['text'].strip(),'source_text':transcript['text'],'word_ids':ids,'start_sample':transcript['words'][0]['start_sample'],'end_sample':max(w['end_sample'] for w in transcript['words']),'state':'clean','speaker':None,'attribution_required':True,'transcript_review_required':False,'decision':{**decision,'reason':'Complete speech and every clean region independently match the same saved player voice.'}}]
        automatic=bool(metadata.get('detect_speakers') and not excluded and not metadata.get('playback_active') and not diarization.get('unavailable_reason') and not diarization.get('overlap_spans') and draft['utterances'] and len(draft['utterances'])<=32 and all(u['state']=='clean' and not u.get('transcript_review_required') and u['decision']['state']=='matched' for u in draft['utterances']))
        draft.update(timings=timings,automatic_acceptance=automatic,requires_review=not automatic)
        tracks=[]
        if metadata.get('detect_speakers') and not excluded and not metadata.get('playback_active') and diarization.get('overlap_spans') and (metadata.get('recognition_modes') or {}).get('multiple',True) and speakers and hasattr(speakers,'separation'):
            from .overlap_recovery import recover_overlaps
            transcript,draft,tracks=await recover_overlaps({**source,'language':language},transcript,draft,diarization,speakers,transcriber,session,analysis_id,self.store.settings.data_dir)
            for span in draft['utterances']:
                selection=span['decision'].get('suggested_selection')
                if selection:
                    from .table_store import TableStore
                    try:
                        if selection.get('casting_id') and metadata.get('casting_versions',{}).get(selection['casting_id'])!=selection['expected_casting_version']:raise LibraryError(409,'Player assignment changed during capture.')
                        with self.library.db.connect() as db:span['decision']['preview']=TableStore(self.library).resolve(db,capture['character_id'],selection)
                    except LibraryError as exc:
                        span['decision']={'state':'uncertain','reason':str(exc),'candidates':[]}
        if skip_recognition:draft=bypass_draft(self.library,capture,transcript,analysis_id)
        else:apply_modes(metadata,draft,diarization)
        draft['review_turns']=review_turns(draft['utterances'],analysis_id)
        with self.library.transaction() as db:
            row=db.execute('SELECT * FROM recordings WHERE id=?',(capture['id'],)).fetchone()
            if not row or row['state'] not in {'queued','transcribing'} or row['turn_id']:
                for track in tracks:
                    path=(self.store.settings.data_dir/track['normalized_path']).resolve()
                    if path.is_relative_to((self.store.settings.data_dir/'assets/input-audio').resolve()):path.unlink(missing_ok=True)
                return None
            revision=db.execute('SELECT COALESCE(max(revision),0)+1 FROM recording_analyses WHERE recording_id=?',(capture['id'],)).fetchone()[0]
            db.execute('INSERT INTO recording_analyses VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (analysis_id,capture['id'],revision,source['source_sha256'],source['normalized_path'],source['normalized_sha256'],json.dumps(transcript,ensure_ascii=False),json.dumps(diarization,ensure_ascii=False),json.dumps(draft,ensure_ascii=False),timestamp()))
            for track in tracks:
                db.execute('INSERT INTO recording_voice_tracks VALUES (?,?,?,?,?,?,?,?,?,?,?)',(track['id'],capture['id'],analysis_id,track['overlap_group_id'],track['channel'],track['start_sample'],track['end_sample'],track['normalized_path'],track['sha256'],json.dumps(track['model_json']),timestamp()))
            return self.latest(db,capture['id'])

    def validate_sources(self,db,active,members,*,correcting_group=None,repair_original=None,defer_order=False):
        """Every bound source word is owned exactly once, in capture order."""
        from .overlap_replacements import validate_exclusions
        validate_exclusions(db,members)
        from .capture_repairs import CaptureRepairs
        CaptureRepairs(self.store).validate_intents(db,members,correcting_group,repair_original)
        grouped={};order=[]
        for member in members:
            source=getattr(member,'source',None)
            attribution=getattr(member,'attribution',None)
            reviewed=attribution.unidentified_source if attribution else None
            if reviewed and (not source or str(attribution.unidentified_span_id)!=str(member.id) or str(attribution.unidentified_id)!=str(source.recording_id) or str(reviewed.analysis_id)!=str(source.analysis_id) or reviewed.word_ids!=source.word_ids):raise LibraryError(422,'An unidentified phrase must retain its exact recording, analysis and source words.')
            if not source:continue
            rid=str(source.recording_id)
            if rid not in grouped:grouped[rid]=[];order.append(rid)
            elif order[-1]!=rid:raise LibraryError(422,'Keep each source recording contiguous in the group.')
            grouped[rid].append(member)
        from .capture_chains import CaptureChains
        chain_states={} if defer_order else CaptureChains(self.store).validate(db,active,grouped,correcting=bool(correcting_group))
        capture_order=[];bindings=[]
        for rid in order:
            row=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
            if not row:raise LibraryError(404,'Source recording not found.')
            if any(row[key]!=active[key] for key in ('character_id','conversation_id','client_id')):raise LibraryError(409,'Source words belong to their original NPC, conversation and recorder session.')
            analysis=self.latest(db,rid)
            if not analysis or any(str(m.source.analysis_id)!=analysis['id'] for m in grouped[rid]):raise LibraryError(409,'Recording analysis changed. Reload the current word source before accepting.')
            existing=db.execute('SELECT * FROM recording_group_sources WHERE recording_id=?',(rid,)).fetchone()
            if existing and existing['group_id']!=correcting_group:raise LibraryError(409,'This recording is already part of another accepted group.')
            if not existing and row['state']!='review':raise LibraryError(409,'Wait for complete source analysis and review before accepting.')
            ids=[i for member in grouped[rid] for i in member.source.word_ids]
            if ids!=list(range(len(analysis['transcript']['words']))):raise LibraryError(422,'Every source word must appear exactly once in spoken order. Mark excluded words OOC or inaudible explicitly.')
            automatic=[m for m in grouped[rid] if m.source.automatic]
            captured=[m for m in grouped[rid] if m.source.capture_confirmed]
            if captured:
                from .capture_choices import validate_capture_choice
                if len(captured)!=len(grouped[rid]):raise LibraryError(409,'Review mixed confirmation methods explicitly.')
                validate_capture_choice(db,rid,analysis,captured)
            if automatic:
                spans=analysis['draft']['utterances']
                if not analysis['draft'].get('automatic_acceptance') or len(automatic)!=len(grouped[rid]) or len(automatic)!=len(spans):raise LibraryError(409,'This recording needs speaker/transcript review before sending.')
                for member,span in zip(automatic,spans):
                    selection=member.attribution.model_dump(mode='json',exclude_none=True) if member.attribution else None
                    suggested={k:v for k,v in (span['decision'].get('suggested_selection') or {}).items() if v is not None}
                    if member.source.word_ids!=span['word_ids'] or member.text!=span['text'] or selection!=suggested or not member.audible or member.role or member.listening_npc_ids or member.introduction_subject:raise LibraryError(409,'Automatic intake must preserve the complete detected contributions. Review edited speech explicitly.')
                    if not getattr(self.store,'validate_speaker_decision',lambda d:False)(span['decision']):raise LibraryError(409,'Saved player voices changed. Review who spoke before sending.')
            from .source_frames import SourceFrames
            frames=SourceFrames(self.store);frame_event=frames.validate(db,rid,grouped[rid],correcting=bool(correcting_group))
            if frames.supported(db) and not correcting_group:
                clock=db.execute('SELECT * FROM recording_frame_sources WHERE recording_id=?',(rid,)).fetchone()
                if clock:
                    for earlier in order[:order.index(rid)]:
                        if db.execute('SELECT 1 FROM recording_frame_sources WHERE recording_id=? AND stream_id=? AND start_frame<? AND end_frame>?',(earlier,clock['stream_id'],clock['end_frame'],clock['start_frame'])).fetchone():raise LibraryError(409,'Accept the earlier overlapping capture first, then review reused frames in this recording. No words have been accepted from this batch.')
            capture=db.execute('SELECT s.capture_sequence,a.created_at FROM recording_speakers s JOIN activations a ON a.id=s.activation_id WHERE s.recording_id=?',(rid,)).fetchone()
            if not capture:raise LibraryError(422,'Multi-speaker source is missing its capture order.')
            recovered=chain_states.get(rid,{})
            origin=recovered.get('effective_order')
            capture_order.append(tuple(origin) if origin else (capture['created_at'],capture['capture_sequence']))
            if not correcting_group and not CaptureChains.supported(db):
                current=(capture['created_at'],capture['capture_sequence'])
                siblings=list(db.execute('SELECT r.id,r.state,s.capture_sequence,a.created_at FROM recordings r JOIN recording_speakers s ON s.recording_id=r.id JOIN activations a ON a.id=s.activation_id WHERE r.conversation_id=? AND r.client_id=?',(row['conversation_id'],row['client_id'])))
                for sibling in siblings:
                    key=(sibling['created_at'],sibling['capture_sequence'])
                    if key<current and sibling['id'] not in grouped and sibling['state'] not in {'cancelled','submitted'}:raise LibraryError(409,'An earlier capture is still unresolved. Review, recover or explicitly discard it before accepting a later source.')
                    if key>current and sibling['state']=='submitted':raise LibraryError(409,'This source arrived after a later capture was accepted. Retain it for explicit GM recovery; it cannot silently rewrite source order.')
            bindings.append({'recording_id':rid,'analysis_id':analysis['id'],'original_text':analysis['transcript']['text'],'review_text':' '.join(m.text.strip() for m in grouped[rid]),'frame_event_id':frame_event})
        if capture_order!=sorted(capture_order):raise LibraryError(422,'Recording sources are out of capture order.')
        return bindings

    @staticmethod
    def bind(db,gid,tid,bindings):
        for binding in bindings:
            db.execute('INSERT INTO recording_group_sources VALUES (?,?,?,?)',(binding['recording_id'],gid,binding['analysis_id'],timestamp()))
            from .source_frames import SourceFrames
            SourceFrames.bind(db,binding['recording_id'],tid,binding.get('frame_event_id'))
            db.execute("UPDATE recordings SET state='submitted',turn_id=?,review_text=?,updated_at=? WHERE id=?",(tid,binding['review_text'],timestamp(),binding['recording_id']))
        if bindings:db.execute("UPDATE conversation_turns SET input_kind='reviewed_audio_group',original_transcript=? WHERE id=?",('\n'.join(b['original_text'] for b in bindings),tid))
