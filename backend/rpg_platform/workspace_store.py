"""Reviewed utterances, interrupted attempts, speech receipts and grounded context."""
import hashlib
import json
from .conversation_store import ConversationStore,TERMINAL
from .library import LibraryError,identifier,timestamp
from .table_models import selection_values

def speech_parts(text,limit=280):
    """Contiguous sentence spans so the first reply plays before later synthesis."""
    import re
    start=0
    while start<len(text):
        end=min(start+limit,len(text))
        window=text[start:end];cut=None
        for match in re.finditer(r'''[.!?]["'”’)\]]*\s+''',window):
            # Keep short interjections with the next sentence and avoid cutting
            # titles/initials into unnatural isolated speech clips.
            if match.end()<min(12,limit):continue
            word=re.search(r'''([A-Za-z.]+)\.["'”’)\]]*\s*$''',window[:match.end()])
            if word and (word[1].casefold() in {'mr','mrs','ms','dr','st','prof','capt','sgt','jr','sr','etc','e.g','i.e'} or len(word[1])==1):continue
            cut=match.end();break
        if cut is not None:end=start+cut
        elif end<len(text):
            cut=window.rfind(' ')
            if cut>0:end=start+cut
        yield start,end,text[start:end]
        start=end

def continuous_speech_parts(text,limit=900):
    """Keep normal replies together; bound unusually long replies without loss."""
    start=end=0
    for a,b,_ in speech_parts(text,limit):
        if b-start>limit and end>start:
            yield start,end,text[start:end]
            start=a
        end=b
    if end>start:yield start,end,text[start:end]

class WorkspaceStore(ConversationStore):
    def can_output(self,tid,attempt=None):
        turn=self.turn(tid)
        unresolved=any(turn.get('context',{}).get(key,{}).get('needs_resolution') for key in ('input_correction','input_correction_dependency'))
        return not unresolved and (attempt is None or turn['attempt']==attempt) and turn['state'] not in {'failed','obsolete','interrupted'} and self.is_current(turn['activation_id'])

    def interrupt(self,aid,client,command):
        with self.library.transaction() as db:
            known=db.execute('SELECT activation_id FROM interruption_commands WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known[0]!=aid:raise LibraryError(409,'Interruption ID belongs to another activation.')
                return {'interrupted':True}
            active=self._active(db,aid,client)
            db.execute('INSERT INTO interruption_commands VALUES (?,?,?)',(client,command,aid))
            latest=db.execute('SELECT id FROM conversation_turns WHERE activation_id=? ORDER BY created_at DESC,id DESC LIMIT 1',(aid,)).fetchone()
            db.execute("UPDATE conversation_turns SET state='interrupted',error='Interrupted by the GM. Unplayed text is not confirmed heard.',updated_at=? WHERE activation_id=? AND (state NOT IN ('completed','failed','obsolete','interrupted') OR (id=? AND state='completed' AND audio_json IS NOT NULL AND playback_complete=0))",(timestamp(),aid,latest[0] if latest else ''))
            db.execute("UPDATE recordings SET state='cancelled',updated_at=? WHERE activation_id=? AND state IN ('queued','transcribing') AND NOT EXISTS(SELECT 1 FROM recording_speakers s WHERE s.recording_id=recordings.id)",(timestamp(),aid))
            self._event(db,active,'turn.interrupted')
        return {'interrupted':True}

    def create_recording(self,aid,client,command,raw,metadata=None,origin_aid=None):
        values=metadata.model_dump(mode='json') if hasattr(metadata,'model_dump') else metadata
        if values and values.get('multi_speaker') is False:values={k:v for k,v in values.items() if k!='multi_speaker'}
        if values and values.get('detect_speakers') is False:values={k:v for k,v in values.items() if k!='detect_speakers'}
        if values:values={k:v for k,v in values.items() if k not in {'chain_id','previous_sequence'} or v is not None}
        if values and values.get('frame_clock') is None:values.pop('frame_clock',None)
        if values and values.get('repair') is None:values.pop('repair',None)
        if values and values.get('frame_clock',{}).get('interrupted') is False:values['frame_clock'].pop('interrupted')
        digest=hashlib.sha256(raw+(b'\x00capture:'+json.dumps(values,sort_keys=True).encode() if values else b'')).hexdigest()
        with self.library.transaction() as db:
            previous=db.execute('SELECT id,request_hash FROM recordings WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if previous:
                if previous[1]!=digest:raise LibraryError(409,'Recording command already used with different audio.')
                return previous[0],False
            active=self._active(db,aid,client)
            from .capture_repairs import CaptureRepairs
            repair=CaptureRepairs(self).prepare(db,active,values)
            if values:
                from .table_store import TableStore
                table=TableStore(self.library).row(db,'table_sessions',values['table_session_id'])
                npc=self.library._row(db,active['character_id'])
                if table['campaign_id']!=npc['campaign_id'] or not table['enabled']:raise LibraryError(422,'Choose an enabled table in this NPC campaign.')
                if values.get('manual_speaker'):
                    selected=values['manual_speaker'];casting=TableStore(self.library).row(db,'session_castings',selected['casting_id'])
                    if casting['session_id']!=table['id'] or selected['table_session_id']!=table['id']:raise LibraryError(422,'Choose a player from this NPC campaign.')
                if db.execute('SELECT 1 FROM recording_speakers WHERE activation_id=? AND table_session_id=? AND capture_sequence=?',(aid,table['id'],values['sequence'])).fetchone():raise LibraryError(409,'This capture sequence already exists. Retry its original command ID.')
                if values.get('playback_chunk_id'):
                    chunk=db.execute('SELECT c.envelope_json FROM turn_audio_chunks c JOIN conversation_turns t ON t.id=c.turn_id WHERE c.id=? AND t.activation_id=?',(values['playback_chunk_id'],aid)).fetchone()
                    if not chunk:raise LibraryError(422,'Playback reference does not belong to this activation.')
            if values:
                from .capture_chains import CaptureChains
                origin=self._activation(db,origin_aid or aid)
                CaptureChains(self).prepare(db,origin,values)
            from .source_frames import SourceFrames
            frame_source=SourceFrames(self).prepare(db,origin,values,raw) if values else None
            rid=identifier();path=f'assets/input-audio/{rid}.audio';dest=self.settings.data_dir/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            db.execute("INSERT INTO recordings(id,client_id,command_id,request_hash,activation_id,character_id,conversation_id,input_path,state,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,'queued',?,?)",(rid,client,command,digest,aid,active['character_id'],active['conversation_id'],path,timestamp(),timestamp()))
            if repair:db.execute('INSERT INTO capture_repair_intents VALUES (?,?,?,?)',(rid,repair['recording_id'],repair['reason'].strip(),timestamp()))
            if values:
                origin=self._activation(db,origin_aid or aid)
                frozen={**values,'origin_activation_id':origin_aid or aid,'language':origin['config']['preferences'].get('language','en'),'casting_versions':{r['id']:r['version'] for r in db.execute('SELECT id,version FROM session_castings WHERE session_id=?',(values['table_session_id'],))}}
                db.execute('INSERT INTO recording_speakers(recording_id,activation_id,table_session_id,capture_sequence,capture_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',(rid,aid,values['table_session_id'],values['sequence'],json.dumps(frozen),timestamp(),timestamp()))
                CaptureChains.link(db,rid,values)
                SourceFrames.register(db,rid,frame_source)
            return rid,True

    def recording(self,rid,internal=False):
        with self.library.db.connect() as db:
            row=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
            if not row:raise LibraryError(404,'Recording not found.')
            result=dict(row)
            from .capture_repairs import CaptureRepairs
            if CaptureRepairs.supported(db):
                repair=db.execute('SELECT original_recording_id FROM capture_repair_intents WHERE recording_id=?',(rid,)).fetchone()
                if repair:result['repair_for']=repair[0]
                reservation=db.execute('SELECT id FROM capture_recovery_reservations WHERE recording_id=? AND NOT EXISTS(SELECT 1 FROM capture_recovery_reservations later WHERE later.supersedes_id=capture_recovery_reservations.id) ORDER BY created_at DESC,id DESC LIMIT 1',(rid,)).fetchone()
                if reservation:result['repair_reservation_id']=reservation[0]
            from .recording_analysis import RecordingAnalysis
            analysis=RecordingAnalysis.latest(db,rid)
            if analysis:result['analysis']=analysis
            from .capture_chains import CaptureChains
            if CaptureChains.supported(db):result['source_recovery']=CaptureChains(self).state(db,rid)
            from .source_frames import SourceFrames
            if SourceFrames.supported(db):result['source_frames']=SourceFrames(self).state(db,rid)
            speaker=db.execute('SELECT * FROM recording_speakers WHERE recording_id=?',(rid,)).fetchone()
            if speaker:result['speaker']={**dict(speaker),'capture':json.loads(speaker['capture_json']),'decision':json.loads(speaker['decision_json'])};result['speaker'].pop('capture_json',None);result['speaker'].pop('decision_json',None)
            if not internal:result.pop('input_path');result.pop('request_hash')
            return result

    def recording_transition(self,rid,state,text='',error=None):
        row=self.recording(rid)
        if not text and state!='review':text=row['original_text']
        with self.library.transaction() as db:
            if not self.is_current(row['activation_id'],row['client_id']):
                state='failed' if row.get('speaker') else 'cancelled'
                error='Selection changed while this recording was processed. Audio/transcript retained; resume its conversation and review or retry.'
            db.execute("UPDATE recordings SET state=?,original_text=CASE WHEN original_text='' THEN ? ELSE original_text END,review_text=?,error=?,updated_at=? WHERE id=? AND state IN ('queued','transcribing')",(state,text,text,error,timestamp(),rid))

    def speaker_decision(self, rid, decision):
        """Only pending captures may receive a late private analysis result."""
        with self.library.transaction() as db:
            capture=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
            if not capture or capture['state'] not in {'queued','transcribing'} or capture['turn_id']:return False
            if not self.is_current(capture['activation_id'],capture['client_id']):
                decision={'state':'uncertain','reason':'This analysis belongs to a previous activation. Review its original conversation.','candidates':[]}
            selection=decision.get('suggested_selection')
            if selection:
                from .table_store import TableStore
                try:decision['preview']=TableStore(self.library).resolve(db,capture['character_id'],selection)
                except LibraryError as exc:decision={**decision,'state':'uncertain','reason':exc.detail};decision.pop('suggested_selection',None)
            db.execute('UPDATE recording_speakers SET decision_json=?,version=version+1,updated_at=? WHERE recording_id=?',(json.dumps(decision),timestamp(),rid))
            return True

    def accept_recording(self,aid,rid,client,command,text,attribution=None,delivery=None,close_now=True):
        capture=self.recording(rid)
        if capture.get('speaker',{}).get('capture',{}).get('multi_speaker') or capture.get('analysis'):raise LibraryError(409,'Review and submit every source-word contribution together; this capture may contain several speakers or reused frames.')
        with self.library.db.connect() as db:active=self._active(db,aid,client)
        if capture['conversation_id']!=active['conversation_id'] or capture['client_id']!=client:raise LibraryError(409,'Recording does not belong to this conversation.')
        if capture['turn_id']:
            from .reply_sources import ReplySources
            with self.library.db.connect() as db:
                control=db.execute('SELECT close_now FROM turn_reply_controls WHERE turn_id=?',(capture['turn_id'],)).fetchone() if ReplySources.supported(db) else None
                if bool(control['close_now'] if control else True)!=close_now:raise LibraryError(409,'This recording was already submitted with different reply timing.')
            if capture['review_text']!=text.strip():raise LibraryError(409,'This recording was already submitted with a different transcript.')
            existing=self.turn(capture['turn_id'])['attribution']
            with self.library.db.connect() as db:
                original=db.execute('SELECT before_json FROM input_corrections WHERE turn_id=? ORDER BY revision LIMIT 1',(capture['turn_id'],)).fetchone()
                if original:existing=json.loads(original['before_json'])['attribution']
            requested=selection_values(attribution)
            if (existing['selection'] if existing else None)!=requested:raise LibraryError(409,'This recording was already submitted with different speaker attribution.')
            if self.turn(capture['turn_id'])['config'].get('input_delivery')!=delivery:raise LibraryError(409,'This recording was already submitted with different listening/hearing details.')
            return capture['turn_id'],False
        if capture['state']!='review':raise LibraryError(409,'Wait for the transcript, or record again.')
        from .source_frames import SourceFrames
        with self.library.db.connect() as db:frame_event=SourceFrames(self).validate(db,rid)
        # The recording itself is the canonical idempotency key, including a
        # crash between turn insertion and linking this reviewed recording.
        tid,created=self.insert_turn(aid,client,rid,text.strip(),attribution=attribution,delivery=delivery,close_now=close_now)
        with self.library.transaction() as db:
            db.execute('UPDATE conversation_turns SET original_transcript=?,input_kind=\'reviewed_audio\' WHERE id=?',(capture['original_text'],tid))
            db.execute("UPDATE recordings SET state='submitted',review_text=?,turn_id=?,updated_at=? WHERE id=?",(text.strip(),tid,timestamp(),rid))
            SourceFrames.bind(db,rid,tid,frame_event)
        return tid,created

    def retry(self,aid,tid,client,command,expected,model_choice=None):
        with self.library.transaction() as db:
            turn=self.turn(tid,internal=True)
            active=self._active(db,aid,client)
            if turn['conversation_id']!=active['conversation_id']:raise LibraryError(409,'Retry belongs to another conversation.')
            known=db.execute('SELECT turn_id,expected_attempt FROM turn_retries WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known[0]!=tid or known[1]!=expected:raise LibraryError(409,'Retry ID already used.')
                saved=db.execute('SELECT snapshot_json FROM turn_attempts WHERE turn_id=? AND attempt=?',(tid,expected)).fetchone()
                audit=json.loads(saved[0]).get('context',{}).get('model_retry') if saved else None
                if bool(audit)!=bool(model_choice) or audit and (audit['command_id']!=command or audit['choice']!=model_choice):raise LibraryError(409,'Retry command was already used for a different model choice.')
                return False
            if turn['attempt']!=expected or turn['state'] not in {'failed','interrupted'}:raise LibraryError(409,'Only the latest failed/interrupted attempt can be retried.')
            if (turn['config'].get('speaker_context') or {}).get('role')=='out_of_character':raise LibraryError(409,'Out-of-character input has no NPC reply to regenerate.')
            pending=db.execute("SELECT 1 FROM conversation_turns WHERE activation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')",(aid,)).fetchone()
            if pending:raise LibraryError(409,'Wait for the current turn before retrying.')
            prior=turn
            if model_choice:
                choice=self.model_settings.resolved(db,character_id=turn['character_id'])
                if choice!=model_choice:raise LibraryError(409,'The saved model choice changed. Reload before retrying with it.')
                self.model_settings.check_frozen(choice)
                prior={**turn,'context':{**turn.get('context',{}),'model_retry':{'command_id':command,'choice':choice,'kind':'current_model'}}}
            db.execute('INSERT INTO turn_attempts VALUES (?,?,?,?,?)',(identifier(),tid,expected,json.dumps(prior),timestamp()))
            db.execute('INSERT INTO turn_retries VALUES (?,?,?,?)',(client,command,tid,expected))
            now=timestamp()
            db.execute("UPDATE conversation_turns SET activation_id=?,attempt=attempt+1,state='queued',assistant_text='',audio_json=NULL,speech_job_id=NULL,played_seconds=0,playback_complete=0,context_json=?,error=NULL,updated_at=? WHERE id=?",(aid,json.dumps({'attempt_started_at':now}),now,tid))
            if model_choice:
                config={**turn['config'],'model_selection':model_choice,'model':model_choice['model']}
                db.execute('UPDATE conversation_turns SET config_json=? WHERE id=?',(json.dumps(config),tid))
            from .acquaintance import AcquaintanceStore
            AcquaintanceStore(self.library).refresh(db,tid)
            self._event(db,active,'turn.retry_current_model' if model_choice else 'turn.retry',{'attempt':expected+1,**({'selection':model_choice} if model_choice else {})},tid)
        return True

    def add_chunk(self,tid,envelope):
        with self.library.transaction() as db:
            turn=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
            if envelope.get('attempt',1)!=turn['attempt'] or envelope['activation_id']!=turn['activation_id']:return False
            if turn['state'] in TERMINAL or not self.is_current(turn['activation_id']):return False
            db.execute('INSERT INTO turn_audio_chunks(id,turn_id,attempt,sequence,speech_job_id,envelope_json) VALUES (?,?,?,?,?,?)',(envelope['chunk_id'],tid,turn['attempt'],envelope['sequence'],envelope['speech_job_id'],json.dumps(envelope)))
            from datetime import datetime
            context=json.loads(turn['context_json']);context.setdefault('timings',{}).setdefault('first_audio_seconds',round((datetime.fromisoformat(timestamp())-datetime.fromisoformat(context.get('attempt_started_at',turn['created_at']))).total_seconds(),4))
            db.execute('UPDATE conversation_turns SET context_json=? WHERE id=?',(json.dumps(context),tid))
            if envelope['sequence']==0:db.execute('UPDATE conversation_turns SET audio_json=? WHERE id=?',(json.dumps(envelope),tid))
            self._event(db,self._activation(db,turn['activation_id']),'audio.chunk',{'audio':envelope},tid)
            return True

    def playback(self,aid,tid,body):
        with self.library.transaction() as db:
            active=self._activation(db,aid)
            turn=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
            chunk=db.execute('SELECT * FROM turn_audio_chunks WHERE id=? AND turn_id=?',(str(body.chunk_id),tid)).fetchone()
            if not turn or active['client_id']!=str(body.client_id) or active['conversation_id']!=turn['conversation_id'] or not chunk:raise LibraryError(409,'Playback receipt scope does not match this clip.')
            envelope=json.loads(chunk['envelope_json']);seconds=min(body.seconds,envelope['duration_seconds']);complete=body.complete and seconds>=envelope['duration_seconds']-.1
            db.execute('UPDATE turn_audio_chunks SET played_seconds=max(played_seconds,?),playback_complete=max(playback_complete,?) WHERE id=?',(seconds,int(complete),chunk['id']))
            rows=list(db.execute('SELECT * FROM turn_audio_chunks WHERE turn_id=? AND attempt=? ORDER BY sequence',(tid,turn['attempt'])))
            from .speech_delivery import streams_complete
            full=bool(rows) and streams_complete(rows) and all(r['playback_complete'] for r in rows) and turn['state']=='completed' and json.loads(rows[-1]['envelope_json']).get('text_end',len(turn['assistant_text']))>=len(turn['assistant_text'])
            db.execute('UPDATE conversation_turns SET played_seconds=?,playback_complete=? WHERE id=?',(sum(r['played_seconds'] for r in rows),int(full),tid))
            from .reply_sources import ReplySources
            if ReplySources.supported(db):ReplySources(self).reconcile(db,turn['conversation_id'])
        return {'saved':True}

    def complete_raw_transcript(self,tid,text,expected_attempt):
        with self.library.transaction() as db:
            row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
            if row['input_kind']!='audio' or row['attempt']!=expected_attempt:return
            db.execute('UPDATE conversation_turns SET original_transcript=COALESCE(original_transcript,?) WHERE id=?',(text,tid))
            if row['user_text']:return
            db.execute('UPDATE conversation_turns SET user_text=?,original_transcript=COALESCE(original_transcript,?),updated_at=? WHERE id=?',(text,text,timestamp(),tid))
            from .acquaintance import AcquaintanceStore
            AcquaintanceStore(self.library).accept(db,tid)

    def context(self,tid):
        turn=self.turn(tid);ordered=self.history(turn['conversation_id']);position=next(i for i,t in enumerate(ordered) if t['id']==tid)
        from .acquaintance import AcquaintanceStore
        acquaintance=AcquaintanceStore(self.library)
        with self.library.db.connect() as db:
            npc=self.library._row(db,turn['character_id']);scene_position=min(turn['config'].get('knowledge',{}).get('scene_position',0),acquaintance.scene(db,npc['campaign_id'])['position'])
        history=[t for t in ordered[:position] if (t['user_text'] or t['input_kind']=='reply_only') and t['state'] in TERMINAL and (t['config'].get('speaker_context') or {}).get('role')!='out_of_character' and t['config'].get('input_delivery',{}).get('audible',True) and t['config'].get('knowledge',{}).get('scene_position',0)<=scene_position]
        # Earlier attempts keep live chunk receipts. A retry replaces output,
        # never the fact that its earlier completed chunks were already heard.
        def heard(item,include_current=True):
            texts=[]
            with self.library.db.connect() as db:
                versions=[json.loads(r['snapshot_json']) for r in db.execute('SELECT snapshot_json FROM turn_attempts WHERE turn_id=? ORDER BY attempt',(item['id'],))]
                if include_current:versions.append(item)
                for version in versions:
                    if version['config'].get('voice_revision_id'):
                        chunks=list(db.execute('SELECT * FROM turn_audio_chunks WHERE turn_id=? AND attempt=? ORDER BY sequence',(item['id'],version['attempt'])))
                        from .speech_delivery import heard_text
                        text=heard_text(chunks)
                    else:
                        from .reply_sources import ReplySources
                        delivered=ReplySources.supported(db) and db.execute("SELECT 1 FROM reply_delivery_events WHERE reply_turn_id=? AND reply_attempt=? AND kind='text_available'",(item['id'],version['attempt'])).fetchone()
                        text=version['assistant_text'] if include_current or version['state']=='completed' or delivered else ''
                    if text.strip():texts.append(text)
            return '\n'.join(texts)
        previous=heard(turn,False)
        if previous:history.append({**turn,'user_text':'','input_kind':'reply_only','assistant_text':previous,'state':'interrupted','prior_attempt_only':True})
        rendered=[]
        for item in history:
            value={k:item[k] for k in ('id','user_text','assistant_text')}
            value['assistant_text']=item['assistant_text'] if item.get('prior_attempt_only') else heard(item)
            with self.library.db.connect() as db:
                projected=acquaintance.render_evidence(db,turn['character_id'],{**item,'assistant_text':value['assistant_text']},scene_position)
                from .input_groups import InputGroups
                group_view=None if item.get('prior_attempt_only') else InputGroups(self).model_view(db,{**item,'assistant_text':value['assistant_text']},scene_position)
                if group_view is not None:
                    projected.update(user_text=group_view['text'],identity_evidence_revised=group_view['identity_evidence_revised'],identity_projection_revised=group_view['identity_projection_revised'])
                    value['group_utterances']=group_view['members']
            value.update({k:projected[k] for k in ('user_text','assistant_text','speaker_context','unresolved_introductions','accepted_introductions')})
            value['reply_status']='interrupted_or_incomplete' if item['state']!='completed' or not value['assistant_text'].strip() else 'completed'
            if item.get('context',{}).get('input_correction') and item['context']['input_correction'].get('mode')!='queued_replace':value['reply_status']='input_corrected_reply_needs_gm_resolution'
            elif item.get('context',{}).get('input_correction_dependency'):value['reply_status']='earlier_input_corrected_heard_reply_kept_for_gm_resolution'
            if projected['identity_evidence_revised']:value['reply_status']='name_claim_withdrawn_by_gm'
            elif projected['identity_projection_revised']:value['reply_status']='identity_projection_revised_heard_reply_needs_gm_resolution'
            # Keep bookkeeping in instructions/metadata, not in assistant speech
            # examples: otherwise the model can imitate it in the next reply.
            for marker in (' [NPC intention, not a resolved outcome.]',' [Generated NPC intention; GM resolves outcomes.]',' [Reply interrupted or not fully heard; no action outcome is established.]'):
                value['assistant_text']=value['assistant_text'].replace(marker,'')
            rendered.append(value)
        recent=[];size=0
        for item in reversed(rendered):
            cost=len(item['user_text'])+len(item['assistant_text'])
            if size+cost>8000 or len(recent)>=8:break
            recent.insert(0,item);size+=cost
        older=rendered[:len(rendered)-len(recent)]
        summary='';source_ids=[];summary_id=None
        if older:
            # Grounded extractive recap: no model invention, no original deletion.
            entries=[(t['id'],f"Input {json.dumps(t.get('group_utterances') or t.get('speaker_context') or {'role':'gm_narration'},ensure_ascii=False)} | Reported introductions {json.dumps(t.get('accepted_introductions',[]))} | Unresolved mentions {json.dumps(t.get('unresolved_introductions',[]))}: {t['user_text'][:280]} | NPC heard text ({t['reply_status']}): {t['assistant_text'][:160]}") for t in older]
            selected=entries[:2]
            for entry in reversed(entries[2:]):
                if sum(len(v[1]) for v in selected)+len(entry[1])<=3500:selected.append(entry)
            source_ids=[i for i,_ in selected];summary='Earlier conversation excerpts (truncated, original transcripts retained; NPC statements are intentions, never resolved actions):\n'+'\n'.join(v for _,v in selected)
            with self.library.transaction() as db:
                encoded=json.dumps(source_ids);existing=db.execute('SELECT id FROM conversation_summaries WHERE conversation_id=? AND source_ids_json=? AND text=?',(turn['conversation_id'],encoded,summary)).fetchone()
                summary_id=existing[0] if existing else identifier()
                if not existing:db.execute('INSERT INTO conversation_summaries VALUES (?,?,?,?,?)',(summary_id,turn['conversation_id'],encoded,summary,timestamp()))
        metadata={**turn.get('context',{}),'summary_id':summary_id,'summary_source_ids':source_ids,'recent_turn_ids':[t['id'] for t in recent],'history_characters':size,'summary_characters':len(summary),'knowledge_revision_ids':[r['id'] for r in turn['config'].get('knowledge',{}).get('entries',[])],'scene_version':turn['config'].get('knowledge',{}).get('scene_version')}
        with self.library.transaction() as db:db.execute('UPDATE conversation_turns SET context_json=? WHERE id=?',(json.dumps(metadata),tid))
        return recent,summary

    def recover(self):
        super().recover()
        with self.library.transaction() as db:db.execute("UPDATE recordings SET state='failed',error='Application restarted. Re-record or use the saved transcript.',updated_at=? WHERE state IN ('queued','transcribing')",(timestamp(),))
