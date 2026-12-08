"""Single active conversation with generation-scoped, idempotent turn execution."""
import asyncio
import contextlib
import json
import re
from uuid import UUID
from .library import LibraryError, identifier,timestamp
from .conversation_store import TERMINAL
from .voice_models import SpeechSnapshot, SpeechScope
from .voice_store import pronunciations
from .workspace_store import speech_parts,continuous_speech_parts
from .model_providers.streams import closing_stream,model_text_stream

class ConversationCoordinator:
    def __init__(self,store,speech,language,transcriber,settings,speakers=None):
        self.store,self.speech,self.language,self.transcriber,self.settings=store,speech,language,transcriber,settings
        self.speakers=speakers
        store.validate_speaker_decision=speakers.validate_decision if speakers else lambda decision:False
        self.lock=asyncio.Lock(); self.queue=asyncio.Queue(maxsize=settings.turn_queue_limit)
        self.task=None; self.current_task=None; self.running=None; self.closing=False
        self.preparations={};self.preparation_tasks=set();self.recording_tasks={};self.capture_lock=asyncio.Lock();self.recording_running=None
        self.preparation_lock=asyncio.Lock();self.preparation_by_id={};self.preparing_id=None
        self.reply_changed=asyncio.Event()
        def current_speech(snapshot):
            if not snapshot.context:return True
            scope=snapshot.context
            try:
                turn=store.turn(str(scope.turn_id))
                return turn['activation_id']==str(scope.activation_id) and turn['conversation_id']==str(scope.conversation_id) and store.is_current(str(scope.activation_id),str(scope.client_id)) and turn['character_id']==str(snapshot.character_id) and store.can_output(str(scope.turn_id),scope.attempt)
            except LibraryError:return False
        speech.scope_current=current_speech

    async def start(self):
        self.store.recover(); self.task=asyncio.create_task(self._run())

    async def _discard(self):
        await self.speech.discard_obsolete()
        pending=[]
        while not self.queue.empty():
            tid=self.queue.get_nowait(); self.queue.task_done()
            if self.store.turn(tid)["state"] not in TERMINAL: pending.append(tid)
        for tid in pending: self.queue.put_nowait(tid)
        if self.running:
            turn=self.store.turn(self.running)
            # HTTP generation is cancellable; local transcription remains owned
            # and occupied until its actual process operation has finished.
            if turn["state"] in {"obsolete","interrupted"} and self.current_task and not self.current_task.done() and self.phase!="transcribing": self.current_task.cancel()
        return set(pending)

    async def activate(self,body):
        async with self.lock:
            result=self.store.activate(body)
            await self._discard()
            if result.get('state')=='ready':result['preparation']=self.prepare(result['id'],str(body.client_id))
            return result

    async def take_over_recorder(self,aid,body):
        from .recorder_handoffs import RecorderHandoffs
        async with self.lock:
            if self.closing:raise LibraryError(503,'Conversation service is stopping.')
            result=RecorderHandoffs(self.store).take_over(aid,body,busy_sources=set(self.recording_tasks))
            await self._discard()
            active=result['activation']
            if result['currently_active']:active['preparation']=self.prepare(active['id'],active['client_id'])
            return result

    async def replace_capture(self,aid,body):
        from .capture_repairs import CaptureRepairs
        async with self.lock:
            if self.closing:raise LibraryError(503,'Conversation service is stopping.')
            with self.store.library.db.connect() as db:
                supported=CaptureRepairs.supported(db)
                known=db.execute('SELECT 1 FROM capture_replacements WHERE client_id=? AND command_id=?',(str(body.client_id),str(body.command_id))).fetchone() if supported else None
            if not known and self.queue.full():raise LibraryError(429,'Input queue is full. Retain the whole reviewed replacement and retry.')
            result=CaptureRepairs(self.store).replace(aid,body,busy_sources=set(self.recording_tasks));tid=result.pop('turn_id',None)
            queued=await self._discard()
            if tid and result['created'] and self.store.turn(tid)['state'] not in TERMINAL and tid!=self.running and tid not in queued:self.queue.put_nowait(tid)
            self.reply_changed.set()
            return {**result,**({'turn':self.store.turn(tid)} if tid else {})}

    async def commit_capture_recovery(self,aid,reservation,client):
        from .capture_repairs import CaptureRepairs
        async with self.lock:
            result=CaptureRepairs(self.store).commit(aid,reservation,client);tid=result.pop('turn_id',None)
            queued=await self._discard()
            if tid and result['created'] and self.store.turn(tid)['state'] not in TERMINAL and tid!=self.running and tid not in queued:self.queue.put_nowait(tid)
            self.reply_changed.set()
            return {**result,**({'turn':self.store.turn(tid)} if tid else {})}

    def prepare(self,aid,client):
        if self.closing:raise LibraryError(503,'The conversation service is stopping.')
        with self.store.library.db.connect() as db:active=self.store._active(db,aid,client)
        existing=self.preparations.get(aid)
        if existing and existing['state']=='loading':return existing
        # Retain one actual preparation and only the newest pending selection.
        # Cancelling a task that has not entered the worker never frees or
        # pretends to cancel the occupied local operation.
        for old,task in list(self.preparation_by_id.items()):
            if old!=self.preparing_id and not task.done():
                if old in self.preparations:self.preparations[old].update(state='cancelled',detail='A newer selection superseded preparation.')
                task.cancel()
        progress={'state':'loading','detail':'Preparing local engines…','requires_speech':bool(active['config']['voice'])};self.preparations[aid]=progress
        async def run():
            try:
                async with self.preparation_lock:
                    if not self.store.is_current(aid,client):progress.update(state='cancelled',detail='Selection changed before preparation.');return
                    self.preparing_id=aid
                    try:
                        progress['detail']='Checking the selected language model…'
                        if active['config'].get('model_selection') and getattr(self.store,'model_settings',None):self.store.model_settings.check_frozen(active['config']['model_selection'])
                        if hasattr(self.language,'check'):await self.language.check(active['config'])
                        progress['detail']='Preparing local speech recognition…'
                        language=active['config']['preferences'].get('language','en')
                        if hasattr(self.transcriber,'prepare'):await self.transcriber.prepare(language)
                        if active['config']['voice']:
                            progress['detail']='Preparing the shared character voice model…'
                            await self.speech.prepare(language, voice=active['config']['voice'])
                            if self.speech.preparation:await self.speech.preparation
                            if self.speech.engine.state!='ready':raise RuntimeError(self.speech.engine.detail)
                        progress.update(state='ready',detail='Local engines prepared. Input is ready.')
                    finally:self.preparing_id=None
            except Exception as exc:progress.update(state='failed',detail=str(exc) or 'Engine preparation failed. Retry preparation.')
        task=asyncio.create_task(run());self.preparation_tasks.add(task);self.preparation_by_id[aid]=task;task.add_done_callback(self.preparation_tasks.discard)
        task.add_done_callback(lambda done:self.preparation_by_id.pop(aid,None) if self.preparation_by_id.get(aid) is done else None)
        if len(self.preparations)>16:
            for old in list(self.preparations):
                if old!=aid and self.preparations[old]['state']!='loading':self.preparations.pop(old)
        return progress

    async def interrupt(self,aid,client,command):
        async with self.lock:
            value=self.store.interrupt(aid,client,command);await self._discard();self.reply_changed.set();return value

    async def reply_settings(self,cid,body):
        from .reply_sources import ReplySources
        async with self.lock:
            value=ReplySources(self.store).update_settings(cid,body)
            if body.mode=='paused':
                with self.store.library.transaction() as db:db.execute("UPDATE conversation_turns SET state='interrupted',error='Replies paused; accepted input retained.',updated_at=? WHERE conversation_id=? AND (state IN ('transcribing','generating','synthesizing') OR (state='completed' AND audio_json IS NOT NULL AND playback_complete=0))",(timestamp(),cid))
                await self._discard()
            self.reply_changed.set();return value

    async def answer_pending(self,aid,body):
        from .reply_sources import ReplySources
        async with self.lock:
            tid,created=ReplySources(self.store).answer(aid,body)
            await self._discard()
            if created:self.queue.put_nowait(tid)
            self.reply_changed.set();return self.store.turn(tid)

    async def resolve_pending(self,aid,tid,body):
        from .reply_sources import ReplySources
        async with self.lock:
            value=ReplySources(self.store).resolve(aid,tid,body);await self._discard();self.reply_changed.set();return value

    async def retry(self,aid,tid,body):
        async with self.lock:
            if self.queue.full():raise LibraryError(429,'Wait for the occupied worker before retrying.')
            choice=body.expected_selection.snapshot() if hasattr(body,'expected_selection') else None
            if self.store.retry(aid,tid,str(body.client_id),str(body.command_id),body.expected_attempt,choice):self.queue.put_nowait(tid)
            return self.store.turn(tid)

    async def apply_model(self,aid,body):
        from .model_providers.transitions import apply_model
        async with self.lock:
            result=apply_model(self.store,aid,body);await self._discard()
            if result['state']=='ready' and self.store.is_current(result['id'],str(body.client_id)):result['preparation']=self.prepare(result['id'],str(body.client_id))
            return result

    async def correct_input(self,aid,tid,body):
        from .input_corrections import correct_input
        async with self.lock:
            correction,created=correct_input(self.store,aid,tid,body)
            queued=await self._discard()
            if created and self.store.turn(tid)['state']=='queued' and tid!=self.running and tid not in queued:self.queue.put_nowait(tid)
            self.reply_changed.set()
            if self.running and not self.store.can_output(self.running) and self.current_task and not self.current_task.done() and self.phase!='transcribing':self.current_task.cancel()
            return {'correction_id':correction,'created':created,'turn':self.store.turn(tid)}

    async def correct_group(self,aid,tid,body,boundaries=False):
        from .input_groups import InputGroups
        async with self.lock:
            correction,created=InputGroups(self.store).correct(aid,tid,body,boundaries=boundaries)
            queued=await self._discard()
            if created and self.store.turn(tid)['state']=='queued' and tid!=self.running and tid not in queued:self.queue.put_nowait(tid)
            self.reply_changed.set()
            if self.running and not self.store.can_output(self.running) and self.current_task and not self.current_task.done() and self.phase!='transcribing':self.current_task.cancel()
            return {'correction_id':correction,'created':created,'turn':self.store.turn(tid)}

    async def replace_overlap(self,aid,body):
        from .overlap_replacements import OverlapReplacements
        async with self.lock:
            if self.closing:raise LibraryError(503,'Conversation service is stopping.')
            replacement,tid,created=OverlapReplacements(self.store).replace(aid,body)
            queued=await self._discard()
            if created and self.store.turn(tid)['state']=='queued' and tid!=self.running and tid not in queued:self.queue.put_nowait(tid)
            self.reply_changed.set()
            if self.running and not self.store.can_output(self.running) and self.current_task and not self.current_task.done() and self.phase!='transcribing':self.current_task.cancel()
            return {'replacement_id':replacement,'created':created,'turn':self.store.turn(tid)}

    async def recording(self,aid,client,command,raw,metadata=None,origin_aid=None):
        async with self.lock:
            if origin_aid:
                with self.store.library.db.connect() as db:
                    active=self.store._active(db,aid,client);origin=self.store._activation(db,origin_aid)
                    if origin['client_id']!=client or origin['conversation_id']!=active['conversation_id'] or origin['character_id']!=active['character_id']:raise LibraryError(409,'Saved audio belongs to its original NPC, conversation and browser session. Resume those before retrying.')
            with self.store.library.db.connect() as db:known=db.execute('SELECT id FROM recordings WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if not known and self.speakers and getattr(self.speakers,'switching',False):raise LibraryError(409,'Recognition model is changing. Wait for saved voices to finish preparing, then retry.')
            if not known and len(self.recording_tasks)>=self.settings.turn_queue_limit:raise LibraryError(429,'Transcription queue is full. Wait and retry this recording.')
            if metadata and not known:
                with self.store.library.db.connect() as db:
                    active=self.store._active(db,aid,client)
                    from .capture_repairs import CaptureRepairs
                    waiting=CaptureRepairs.waiting_count(db,active['conversation_id'],client)
                if waiting>=self.settings.turn_queue_limit+(1 if getattr(metadata,'repair',None) else 0):raise LibraryError(429,'Table capture queue is full. Send or discard reviewed captures, then retry this recording.')
            rid,created=self.store.create_recording(aid,client,command,raw,metadata,origin_aid)
            if created:
                with self.store.library.db.connect() as db:language=self.store._activation(db,origin_aid or aid)['config']['preferences'].get('language','en')
                self._schedule_recording(rid,aid,client,language)
            return self.store.recording(rid)

    def _schedule_recording(self,rid,aid,client,language,word_review=False):
        async def run():
            try:
                async with self.capture_lock:
                    capture=self.store.recording(rid,True)
                    if capture['state']=='cancelled':return
                    if not self.store.is_current(aid,client):
                        self.store.recording_transition(rid,'failed',error='Selection changed before processing. Original audio retained for retry.');return
                    self.recording_running=rid;self.store.recording_transition(rid,'transcribing')
                    if word_review or capture.get('analysis') or any(capture.get('speaker',{}).get('capture',{}).get(k) is not None for k in ('manual_speaker','manual_role','recognition_modes')) or capture.get('speaker',{}).get('capture',{}).get('multi_speaker') or capture.get('speaker',{}).get('capture',{}).get('detect_speakers') or capture.get('source_frames',{}).get('requires_word_analysis'):
                        from .recording_analysis import RecordingAnalysis
                        analysis=await RecordingAnalysis(self.store).run(capture,language,self.transcriber,self.speakers)
                        if analysis:
                            self.store.speaker_decision(rid,{'state':'multi_speaker_review','reason':'Review every ordered source span and its independent speaker assignment before sending the complete group.','analysis_id':analysis['id'],'candidates':[]})
                            self.store.recording_transition(rid,'review',text=analysis['transcript']['text'])
                        return
                    async def speaker_analysis():
                        if not capture.get('speaker'):return
                        source=capture['speaker']['capture']
                        if source.get('playback_active'):
                            decision={'state':'uncertain_echo','reason':'NPC playback was active. Review possible echo or overlapping player speech; no automatic speaker/guest was created.','candidates':[]}
                        elif self.speakers:
                            try:decision=await self.speakers.analyze_capture(source['table_session_id'],self.settings.data_dir/capture['input_path'])
                            except Exception as exc:decision={'state':'uncertain','reason':'Speaker analysis failed; use manual attribution. '+str(exc),'candidates':[]}
                        else:decision={'state':'uncertain','reason':'Speaker engine unavailable; use manual attribution.','candidates':[]}
                        selection=decision.get('suggested_selection') or {}
                        if selection.get('casting_id') and source.get('casting_versions',{}).get(selection['casting_id'])!=selection['expected_casting_version']:
                            decision={**decision,'state':'uncertain','reason':'Casting changed after capture. Select the intended portrayal manually.'};decision.pop('suggested_selection',None)
                        self.store.speaker_decision(rid,decision)
                    async def transcription():return await asyncio.wait_for(self.transcriber.transcribe(self.settings.data_dir/capture['input_path'],language),self.settings.speech_timeout)
                    results=await asyncio.gather(transcription(),speaker_analysis(),return_exceptions=True)
                    if isinstance(results[0],BaseException):raise results[0]
                    if isinstance(results[1],BaseException):raise results[1]
                    text=results[0]
                    self.store.recording_transition(rid,'review',text=text)
            except Exception as exc:self.store.recording_transition(rid,'failed',error='Local transcription timed out. Prepare engines again or use typed input.' if isinstance(exc,TimeoutError) else str(exc))
            finally:self.recording_tasks.pop(rid,None);self.recording_running=None
        self.recording_tasks[rid]=asyncio.create_task(run())

    async def analyze_source_words(self,aid,rid,client):
        async with self.lock:
            capture=self.store.recording(rid,True)
            with self.store.library.transaction() as db:
                active=self.store._active(db,aid,client)
                if any(capture[k]!=active[k] for k in ('character_id','conversation_id','client_id')) or not capture.get('speaker'):raise LibraryError(409,'Source-word review belongs to its original table and recorder session.')
                if capture['turn_id'] or capture['state']=='cancelled':raise LibraryError(409,'This source is already resolved.')
                if rid in self.recording_tasks or capture.get('analysis') and capture['state']=='review':return capture
                if len(self.recording_tasks)>=self.settings.turn_queue_limit:raise LibraryError(429,'Local analysis queue is full. Retry after a worker finishes.')
                if capture['state'] not in {'review','failed'}:raise LibraryError(409,'Wait for this source to finish processing.')
                language=capture['speaker']['capture'].get('language','en')
                db.execute("UPDATE recordings SET state='queued',activation_id=?,error=NULL WHERE id=?",(aid,rid))
            self._schedule_recording(rid,aid,client,language,word_review=True)
            return self.store.recording(rid)

    async def retry_recording(self, aid, rid, client):
        async with self.lock:
            capture=self.store.recording(rid,True)
            with self.store.library.transaction() as db:
                active=self.store._active(db,aid,client)
                if capture['conversation_id']!=active['conversation_id'] or capture['client_id']!=client:raise LibraryError(409,'Resume this recording’s original conversation before retrying.')
                if rid in self.recording_tasks or capture['state']=='review':return self.store.recording(rid)
                if capture['state']!='failed':raise LibraryError(409,'Only a failed recording can be analyzed again.')
                if len(self.recording_tasks)>=self.settings.turn_queue_limit:raise LibraryError(429,'Transcription queue is full. Retry after a worker finishes.')
                # Reprocessing an existing durable source does not add input.
                # A failed predecessor must remain recoverable even when later
                # reviewed sources fill intake; actual worker slots stay bounded.
                path=(self.settings.data_dir/capture['input_path']).resolve()
                if not path.is_relative_to((self.settings.data_dir/'assets/input-audio').resolve()) or not path.is_file():raise LibraryError(410,'Original recording audio is missing. Use the retained transcript or record again.')
                language=capture.get('speaker',{}).get('capture',{}).get('language') or self.store._activation(db,capture['activation_id'])['config']['preferences'].get('language','en')
                db.execute("UPDATE recordings SET state='queued',activation_id=?,error=NULL WHERE id=?",(aid,rid))
            self._schedule_recording(rid,aid,client,language)
            return self.store.recording(rid)

    async def accept_recording(self,aid,rid,body):
        async with self.lock:
            if self.queue.full():raise LibraryError(429,'Turn queue is full. Retry after the current operation.')
            if not body.text.strip():raise LibraryError(422,'Enter the complete corrected transcript.')
            if not body.close_now:
                capture=self.store.recording(rid)
                if capture.get('speaker') and capture.get('source_frames',{}).get('state')=='unverifiable_manual_review':raise LibraryError(409,'This older table capture has no original frame clock. Review its complete transcript and send explicitly; automatic intake cannot infer reused audio.')
            attribution=body.attribution
            if attribution is not None and attribution.unidentified_id is not None and str(attribution.unidentified_id)!=rid:raise LibraryError(422,'Confirm the unidentified participant for this exact recording.')
            if body.use_speaker_suggestion:
                if attribution is not None:raise LibraryError(422,'Choose automatic suggestion or manual attribution, not both.')
                capture=self.store.recording(rid);speaker=capture.get('speaker')
                if not speaker or speaker['version']!=body.expected_speaker_version:raise LibraryError(409,'Speaker analysis changed. Reload this recording before accepting.')
                if not capture['turn_id'] and (not self.speakers or not self.speakers.validate_decision(speaker['decision'])):raise LibraryError(409,'Voice profiles, model or table calibration changed. Select the speaker manually or analyze a new recording.')
                attribution=speaker['decision'].get('suggested_selection')
                if not attribution or speaker['decision']['state'] not in {'matched','unknown'}:raise LibraryError(409,'No safe speaker suggestion. Select the speaker manually.')
            tid,created=self.store.accept_recording(aid,rid,str(body.client_id),str(body.command_id),body.text,attribution,body.delivery(),close_now=body.close_now)
            if created and body.use_speaker_suggestion:
                import json
                with self.store.library.transaction() as db:
                    turn=self.store.turn(tid)
                    snapshot=turn['attribution'];snapshot['method']='voice_match' if speaker['decision']['state']=='matched' else 'anonymous_review';snapshot['evidence']={'recording_id':rid,'speaker_version':speaker['version'],'model_id':speaker['decision'].get('model_id'),'calibration_id':speaker['decision'].get('calibration_id')}
                    db.execute('UPDATE conversation_turns SET attribution_json=? WHERE id=?',(json.dumps(snapshot),tid))
            if created and self.store.turn(tid)['state'] not in TERMINAL:self.queue.put_nowait(tid)
            self.reply_changed.set()
            return self.store.turn(tid)

    async def apply_draft(self,aid,body):
        async with self.lock:
            with self.store.library.db.connect() as db:active=self.store._active(db,aid,str(body.client_id))
            char=self.store.library.get(active['character_id'])
            if char['version']!=body.expected_character_version:raise LibraryError(409,'Character changed. Reload before applying its draft.')
            self.store.interrupt(aid,str(body.client_id),identifier());await self._discard()
            values={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values['expected_version']=char['version']
            saved=self.store.library.save(char['id'],values,publish=True)
            from .conversation_models import Activate
            with self.store.library.db.connect() as db:sequence=db.execute('SELECT selection_sequence FROM coordinator_clients WHERE id=?',(str(body.client_id),)).fetchone()[0]+1
            result=self.store.activate(Activate(client_id=body.client_id,command_id=identifier(),selection_sequence=sequence,character_id=char['id'],conversation_id=active['conversation_id']))
            await self._discard()
            if result['state']=='ready':result['preparation']=self.prepare(result['id'],str(body.client_id))
            return {'activation':result,'character':saved}

    async def deactivate(self,aid,body):
        async with self.lock:
            result=self.store.deactivate(aid,str(body.client_id),body.draft)
            await self._discard(); return result

    async def edit(self,cid,body):
        async with self.lock:
            result=self.store.edit(cid,body.model_dump()); await self._discard(); return result

    async def delete(self,cid,expected_version,identity_policy=None,expected_identity_etag=None):
        from .conversation_delete import delete_conversation
        async with self.lock:
            # Remove obsolete queued work before removing the rows it references.
            await self._discard()
            with self.store.library.db.connect() as db:
                turn=db.execute('SELECT conversation_id FROM conversation_turns WHERE id=?',(self.running,)).fetchone()
                captures={r[0] for r in db.execute('SELECT id FROM recordings WHERE conversation_id=?',(cid,))}
            speech=self.speech.store.job(self.speech.running,True) if self.speech.running else None
            if (turn and turn[0]==cid) or captures.intersection(self.recording_tasks) or (speech and (speech['snapshot'].get('context') or {}).get('conversation_id')==cid):
                raise LibraryError(409,'This conversation is still processing. Wait for its local workers to finish, then delete it again.')
            return delete_conversation(self.store,cid,expected_version,identity_policy,expected_identity_etag)

    async def delete_campaign(self,campaign_id,body):
        from .campaign_delete import delete
        async with self.lock, self.speech.submit_lock, self.speakers.operation():
            await self._discard()
            with self.store.library.db.connect() as db:
                self.store.library._campaign(db,campaign_id)
                chars={r[0] for r in db.execute('SELECT id FROM characters WHERE campaign_id=?',(campaign_id,))}
                turns={r[0] for r in db.execute('SELECT t.id FROM conversation_turns t JOIN characters c ON c.id=t.character_id WHERE c.campaign_id=?',(campaign_id,))}
                captures={r[0] for r in db.execute('SELECT r.id FROM recordings r JOIN characters c ON c.id=r.character_id WHERE c.campaign_id=?',(campaign_id,))}
                activations={r[0] for r in db.execute('SELECT a.id FROM activations a JOIN characters c ON c.id=a.character_id WHERE c.campaign_id=?',(campaign_id,))}
                voices={r[0] for r in db.execute('SELECT r.id FROM voice_revisions r JOIN voice_presets p ON p.id=r.preset_id WHERE p.campaign_id=?',(campaign_id,))}
            speech=self.speech.store.job(self.speech.running,True) if self.speech.running else None
            preparing=getattr(self.speech,'preparation',None)
            key=getattr(self.speech,'preparation_key',None)
            import json
            preparing_char=json.loads(key[1]).get('character_id') if preparing and not preparing.done() and key and key[1] else None
            if self.running in turns or captures.intersection(self.recording_tasks) or self.preparing_id in activations or preparing_char in chars or (speech and speech['character_id'] in chars) or any(str(item[2].character_id) in chars for item in self.speech.queue._queue):
                raise LibraryError(409,'This campaign is still processing. Pause the conversation and wait for its workers, then retry.')
            self.speakers.short_answer_banks.clear()
            result=delete(self.store.library,self.settings.data_dir,campaign_id,body)
            for aid in activations:self.preparations.pop(aid,None)
            self.speakers.npc_hash_cache.clear()
            self.speakers.short_answer_banks.clear()
            if not self.speech.running and self.speech.queue.empty() and self.speech.engine.metadata.get('voice_revision_id') in voices:
                await self.speech.engine.stop()
            return result

    async def submit_group(self,aid,body):
        from .input_groups import InputGroups
        async with self.lock:
            if self.closing:raise LibraryError(503,'Conversation service is stopping.')
            with self.store.library.db.connect() as db:known=db.execute('SELECT id FROM conversation_turns WHERE client_id=? AND command_id=?',(str(body.client_id),str(body.command_id))).fetchone()
            if not known and self.queue.full():raise LibraryError(429,'Input queue is full. Retain the whole group and retry.')
            tid,created=InputGroups(self.store).accept(aid,body)
            if created and self.store.turn(tid)['state'] not in TERMINAL:self.queue.put_nowait(tid)
            self.reply_changed.set()
            return self.store.turn(tid)

    async def submit(self,aid,client,command,text="",raw=None,attribution=None,delivery=None,close_now=True):
        async with self.lock:
            if self.closing: raise LibraryError(503,"Conversation service is stopping.")
            # Idempotency lookup must run even if the queue is full.
            with self.store.library.db.connect() as db:
                known=db.execute("SELECT id FROM conversation_turns WHERE client_id=? AND command_id=?",(client,command)).fetchone()
            if not known and self.queue.full(): raise LibraryError(429,"The conversation queue is full. Wait for the occupied worker or retry.")
            if raw is None and not text.strip(): raise LibraryError(422,"Enter a message or describe the scene.")
            tid,created=self.store.insert_turn(aid,client,command,text.strip(),raw,attribution,delivery,close_now=close_now)
            if created and self.store.turn(tid)['state'] not in TERMINAL: self.queue.put_nowait(tid)
            self.reply_changed.set()
            return self.store.turn(tid)

    def status(self):
        if hasattr(self.transcriber,'refresh_state'):self.transcriber.refresh_state()
        if hasattr(self.speech.engine,'refresh_state'):self.speech.engine.refresh_state()
        def dead(engine):
            process=getattr(engine,'process',None)
            return hasattr(engine,'process') and ((process is not None and process.returncode is not None) or (process is None and engine.state=='failed'))
        for progress in list(self.preparations.values()):
            if progress['state']=='ready' and (dead(self.transcriber) or (progress.get('requires_speech') and dead(self.speech.engine))):progress.update(state='failed',detail='A local worker exited. Prepare / recover engines before recording again.')
        return {"running_turn":self.running,"phase":getattr(self,"phase","idle") if self.running else "transcribing" if self.recording_running else "idle","queued":self.queue.qsize(),"queue_limit":self.settings.turn_queue_limit,"recording_running":self.recording_running,"recordings_queued":len(self.recording_tasks),"preparations":{key:dict(value) for key,value in list(self.preparations.items())},"transcription":{"state":self.transcriber.state,"detail":self.transcriber.detail}}

    async def _wait_reply_close(self,tid):
        from .reply_sources import ReplySources
        from datetime import datetime,timezone
        while True:
            self.reply_changed.clear()
            with self.store.library.db.connect() as db:
                row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
                if row['state'] in TERMINAL or not self.store.is_current(row['activation_id']):return None
                if not ReplySources.supported(db) or row['input_kind']=='audio' and not row['user_text']:return tid
                control=db.execute('SELECT * FROM turn_reply_controls WHERE turn_id=?',(tid,)).fetchone()
                if control and control['manual_answer']:return tid
                settings=ReplySources(self.store).settings(db,row['conversation_id'])
                if settings['mode']=='immediate':return tid
                latest=db.execute("SELECT t.*,COALESCE(c.close_now,1) AS close_now FROM conversation_turns t LEFT JOIN turn_reply_controls c ON c.turn_id=t.id WHERE t.activation_id=? AND t.state='queued' ORDER BY t.created_at DESC,t.id DESC LIMIT 1",(row['activation_id'],)).fetchone()
                if settings['mode']=='paused':delay=.5
                else:
                    due=datetime.fromisoformat(latest['created_at']).timestamp()+settings['close_ms']/1000
                    delay=0 if latest['close_now'] else max(0,due-datetime.now(timezone.utc).timestamp())
                    waiting_input=not latest['close_now'] and db.execute("SELECT 1 FROM recordings WHERE activation_id=? AND state IN ('queued','transcribing','review') LIMIT 1",(row['activation_id'],)).fetchone()
                    if waiting_input:
                        delay=.5
                        self.phase='waiting_input'
                    if delay<=0:
                        if latest['id']!=tid:
                            with self.store.library.transaction() as write:write.execute("UPDATE conversation_turns SET state='interrupted',error='Collected into the next grouped reply; accepted input retained.' WHERE activation_id=? AND state='queued' AND id!=?",(row['activation_id'],latest['id']))
                        return latest['id']
                if settings['mode']=='paused' or not waiting_input:self.phase='collecting'
            try:await asyncio.wait_for(self.reply_changed.wait(),min(.5,max(.01,delay)))
            except TimeoutError:pass

    async def _run(self):
        while True:
            tid=await self.queue.get()
            try:
                if self.store.turn(tid)["state"] in TERMINAL: continue
                self.running=tid; self.phase="queued"
                chosen=await self._wait_reply_close(tid)
                if chosen is None:continue
                tid=chosen;self.running=tid
                self.current_task=asyncio.create_task(self._execute(tid))
                try: await self.current_task
                except asyncio.CancelledError:
                    if self.closing: raise
            finally: self.running=None; self.current_task=None; self.queue.task_done()

    async def _execute(self,tid):
        attempt=None
        execution=None;model_finished=False;model_error='generation_failed';completion=None
        models=getattr(self.store,'model_settings',None)
        def completed(value):
            nonlocal completion
            completion=value
        def transition(state,**values):return self.store.transition(tid,state,expected_attempt=attempt,**values)
        try:
            from .acquaintance import AcquaintanceStore
            with self.store.library.transaction() as db:AcquaintanceStore(self.store.library).refresh(db,tid)
            turn=self.store.turn(tid,internal=True); config=turn["config"]
            with self.store.library.db.connect() as db:execution_client=self.store._activation(db,turn['activation_id'])['client_id']
            attempt=turn['attempt']
            if turn["input_kind"]=="audio" and not turn['user_text']:
                self.phase="transcribing"
                if not transition("transcribing"): return
                text=await self.transcriber.transcribe(self.settings.data_dir/turn["input_path"],config['preferences'].get('language','en'))
                self.store.complete_raw_transcript(tid,text,attempt)
            else: text=turn["user_text"]
            self.phase="generating"
            if not transition("generating",text=text): return
            from .reply_sources import ReplySources
            with self.store.library.db.connect() as db:source_support=ReplySources.supported(db)
            if source_support:
                ReplySources(self.store).suppress_unheard_before(tid);await self.speech.discard_obsolete()
                if not self.store.can_output(tid,attempt):return
                with self.store.library.transaction() as db:frozen=ReplySources(self.store).freeze(db,tid)
                if frozen is None:
                    transition('completed');return
                config,text,_=frozen
            history,summary=self.store.context(tid)
            if not source_support:
              with self.store.library.db.connect() as db:
                from .input_groups import InputGroups
                view=InputGroups(self.store).model_view(db,turn,config.get('knowledge',{}).get('scene_position',0))
                text=view['text'] if view is not None else AcquaintanceStore(self.store.library).render_evidence(db,turn['character_id'],{**turn,'user_text':text},config.get('knowledge',{}).get('scene_position',0))['user_text']
                if view is not None:config={**config,'group_utterances':view['members']}
            config={**config,'context_summary':summary}
            from .voice_expression import automatic
            from .npc_reply_expression import ExpressionReply
            decoder=ExpressionReply() if automatic(config) else None
            expression=None
            answer=""
            if models:
                execution=models.begin_execution(turn,config)
                if config.get('model_selection'):models.check_frozen(config['model_selection'])
            async with closing_stream(model_text_stream(self.language,config,history,text,completed)) as deltas:
                async for delta in deltas:
                    if decoder:delta=decoder.feed(delta)
                    if not delta:continue
                    if not transition("generating",delta=delta): return
                    answer+=delta
            if decoder:
                expression=decoder.finish(require_complete=hasattr(self.language,'stream_events'))
                with self.store.library.transaction() as db:
                    row=db.execute('SELECT attempt,state,context_json FROM conversation_turns WHERE id=?',(tid,)).fetchone()
                    if row['attempt']!=attempt or row['state'] in TERMINAL:return
                    context=json.loads(row['context_json']);context['voice_expression']=expression
                    db.execute('UPDATE conversation_turns SET context_json=? WHERE id=?',(json.dumps(context),tid))
            if not re.search(r'\w',answer): raise RuntimeError("The model returned no meaningful reply. Retry the turn.")
            if execution:models.finish_execution(execution,'completed',completion);model_finished=True
            if not config["voice"]:
                transition("completed"); return
            if len(answer)>8000: raise RuntimeError("Reply is too long for a voice turn. Ask for a shorter response; generated text is retained.")
            self.phase="synthesizing"
            if not transition("synthesizing"): return
            source=SpeechSnapshot.model_validate(config["voice"])
            if expression:
                from .voice_models import SpeechExpression
                source=source.model_copy(update={'expression':SpeechExpression.model_validate({k:v for k,v in expression.items() if k!='fallback_reason'})})
            # Resolve by content hash in the current root, including after restore.
            source=source.model_copy(update={'reference_path':str(self.settings.data_dir/'assets/voice-references'/(source.reference_sha256+'.wav'))})
            qwen=source.settings.engine=='qwen3'
            # Browser buffer scheduling preserves natural pitch at normal speed.
            # Custom playback rates retain the existing pitch-preserving player.
            stream_qwen=qwen and self.settings.qwen_backend=='fast' and self.settings.qwen_streaming and self.settings.speech_device=='cuda' and source.settings.playback_speed==1
            parts=continuous_speech_parts(answer) if qwen else speech_parts(answer)
            sequence=0
            for start,end,part in parts:
                if not self.store.can_output(tid,attempt):return
                spoken=pronunciations(part,source.settings)
                if len(spoken)>1200:raise RuntimeError('Pronunciation expansion is too long. Shorten replacements and retry.')
                snapshot=source.model_copy(update={"job_id":UUID(identifier()),"text":part,"spoken_text":spoken,"context":SpeechScope(client_id=execution_client,activation_id=turn["activation_id"],conversation_id=turn["conversation_id"],turn_id=tid,attempt=attempt)})
                emitted=0;last_final=False
                async def streamed_piece(derived):
                    nonlocal sequence,emitted,last_final
                    if not self.store.can_output(tid,attempt):return
                    meta=derived['metadata'];final=meta['stream_final']
                    audio={"chunk_id":identifier(),"character_id":turn["character_id"],"conversation_id":turn["conversation_id"],"activation_id":turn["activation_id"],"turn_id":tid,"sequence":sequence,"attempt":attempt,"text":part if final else '',"text_start":start,"text_end":end if final else start,"speech_job_id":derived['id'],"duration_seconds":meta['duration_seconds'],"volume":snapshot.settings.volume,"playback_speed":snapshot.settings.playback_speed,'stream_segment_id':str(snapshot.job_id),'stream_piece':meta['stream_piece'],'stream_final':final}
                    if self.store.add_chunk(tid,audio):sequence+=1;emitted+=1;last_final=final
                job=await self.speech.submit_active(snapshot,on_piece=streamed_piece if stream_qwen else None)
                if not transition("synthesizing",job_id=job["id"]):await self.speech.cancel(job['id']);return
                async with asyncio.timeout(650):
                    while True:
                        if not self.store.can_output(tid,attempt):await self.speech.cancel(job['id']);return
                        job=self.speech.store.job(job['id'])
                        if job['state'] in {'completed','failed','cancelled'}:break
                        await asyncio.sleep(.08)
                if job['state']!='completed':raise RuntimeError(job.get('error') or 'Speech was interrupted. Retry the reply.')
                if emitted:
                    if not last_final:raise RuntimeError('The streamed sentence did not finish. Retry the reply.')
                    continue
                audio={"chunk_id":identifier(),"character_id":turn["character_id"],"conversation_id":turn["conversation_id"],"activation_id":turn["activation_id"],"turn_id":tid,"sequence":sequence,"attempt":turn['attempt'],"text":part,"text_start":start,"text_end":end,"speech_job_id":job['id'],"duration_seconds":job['metadata'].get('duration_seconds',1),"volume":snapshot.settings.volume,"playback_speed":snapshot.settings.playback_speed}
                if not self.store.add_chunk(tid,audio):return
                sequence+=1
            transition('completed')
        except asyncio.CancelledError as exc:
            # Switch invalidation is already durable; never overwrite it.
            completion=getattr(exc,'completion',completion)
            model_error='cancelled'
            raise
        except Exception as exc:
            model_error=getattr(exc,'code','generation_failed')
            if execution and not model_finished:
                models.finish_execution(execution,'failed',getattr(exc,'completion',None),error_code=model_error,retry_after=getattr(exc,'retry_after',None));model_finished=True
            transition("failed",error='Local operation timed out. Prepare engines again and retry the reply.' if isinstance(exc,TimeoutError) else str(exc) or type(exc).__name__)
        finally:
            if execution and not model_finished:
                state=self.store.turn(tid)['state']
                models.finish_execution(execution,'cancelled' if state in {'obsolete','interrupted'} or model_error=='cancelled' else 'failed',completion,error_code=model_error)

    def audio(self,aid,tid,client,replay=False,chunk_id=None):
        with self.store.library.db.connect() as db: active=self.store._active(db,aid,client)
        turn=self.store.turn(tid)
        if turn["conversation_id"]!=active["conversation_id"] or not turn["audio"]: raise LibraryError(409,"This audio does not belong to the active conversation.")
        clip=next((c for c in turn['audio_chunks'] if c['chunk_id']==chunk_id),None) if chunk_id else turn['audio']
        if not clip:raise LibraryError(410,'This speech chunk is unavailable. Retry the reply.')
        if not replay and turn['state'] in {'interrupted','obsolete','failed'}:raise LibraryError(409,'This reply was superseded.')
        envelope={**clip,"activation_id":aid}
        if not replay and turn["activation_id"]!=aid: raise LibraryError(409,"Use Replay to explicitly hear an earlier turn.")
        envelope["audio_url"]=f"/api/activations/{aid}/turns/{tid}/audio?client_id={client}&chunk_id={clip['chunk_id']}&replay={str(replay).lower()}"
        return envelope

    async def close(self):
        self.closing=True
        for task in self.preparation_tasks:task.cancel()
        for task in self.recording_tasks.values():task.cancel()
        await asyncio.gather(*self.preparation_tasks,*list(self.recording_tasks.values()),return_exceptions=True)
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError): await self.task
        await self.transcriber.stop()
        self.store.recover()
