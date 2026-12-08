"""Durable scoped state. Every state transition and ordered event is atomic."""
import hashlib
from contextlib import nullcontext
import json
from .library import LibraryError, identifier, timestamp
from .voice_models import SpeechSnapshot, SpeechScope
from .table_models import selection_values

TERMINAL = {"completed", "failed", "obsolete", "interrupted"}

class ConversationStore:
    def __init__(self, library, voices, settings):
        self.library, self.voices, self.settings = library, voices, settings

    def _conversation(self, db, conversation_id):
        row = db.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        if not row: raise LibraryError(404, "Conversation not found.")
        return dict(row)

    def list(self, character_id):
        with self.library.db.connect() as db:
            self.library._row(db, character_id)
            return [dict(r) for r in db.execute("SELECT * FROM conversations WHERE character_id=? ORDER BY archived,updated_at DESC,id", (character_id,))]

    def create(self, character_id, title):
        if not title.strip(): raise LibraryError(422, "Enter a conversation title.")
        with self.library.transaction() as db:
            char = self.library._row(db, character_id)
            self.library._writable(db, char, char["version"])
            if char["archived"]: raise LibraryError(409, "Restore the character first.")
            cid, now = identifier(), timestamp()
            db.execute("INSERT INTO conversations(id,character_id,title,created_at,updated_at) VALUES (?,?,?,?,?)", (cid,character_id,title.strip(),now,now))
            return self._conversation(db, cid)

    def edit(self, conversation_id, values):
        with self.library.transaction() as db:
            row = self._conversation(db, conversation_id)
            self.library._check(row, values["expected_version"])
            if not values["title"].strip(): raise LibraryError(422, "Enter a conversation title.")
            db.execute("UPDATE conversations SET title=?,archived=?,version=version+1,updated_at=? WHERE id=?", (values["title"].strip(),values["archived"],timestamp(),conversation_id))
            if values["archived"]:
                active = db.execute("SELECT a.* FROM activations a JOIN coordinator_state s ON s.active_id=a.id WHERE a.conversation_id=?", (conversation_id,)).fetchone()
                if active: self._invalidate(db, dict(active), "Conversation archived.")
            return self._conversation(db, conversation_id)

    def _activation(self, db, activation_id):
        row = db.execute("SELECT * FROM activations WHERE id=?", (activation_id,)).fetchone()
        if not row: raise LibraryError(404, "Activation not found. Resume the conversation.")
        value = dict(row); value["config"] = json.loads(value.pop("config_json"))
        return value

    def _active(self, db, activation_id, client_id):
        row = self._activation(db, activation_id)
        current = db.execute("SELECT active_id FROM coordinator_state WHERE id=1").fetchone()[0]
        if current != activation_id or row["state"] != "ready" or row["client_id"] != client_id:
            raise LibraryError(409, "This activation is no longer current. Resume the selected conversation before submitting.")
        conv = self._conversation(db, row["conversation_id"])
        char = self.library._row(db, row["character_id"])
        if conv["archived"] or char["archived"] or self.library._campaign(db,char["campaign_id"])["archived"]:
            raise LibraryError(409, "Restore the campaign, character and conversation before continuing.")
        return row

    def _event(self, db, active, kind, payload=None, turn_id=None):
        db.execute("INSERT INTO coordinator_events(activation_id,character_id,conversation_id,turn_id,kind,payload_json,created_at) VALUES (?,?,?,?,?,?,?)", (active["id"],active["character_id"],active["conversation_id"],turn_id,kind,json.dumps(payload or {}),timestamp()))

    def _invalidate(self, db, active, reason):
        db.execute("UPDATE activations SET state='obsolete' WHERE id=?", (active["id"],))
        db.execute("UPDATE conversation_turns SET state='obsolete',error=?,updated_at=? WHERE activation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')", (reason,timestamp(),active["id"]))
        db.execute("UPDATE coordinator_state SET active_id=NULL WHERE id=1 AND active_id=?", (active["id"],))
        self._event(db, active, "activation.obsolete", {"reason": reason})

    def activate(self, request, *, _db=None,_config=None):
        values = request.model_dump(mode="json")
        with self.library.transaction() if _db is None else nullcontext(_db) as db:
            previous = db.execute("SELECT id FROM activations WHERE client_id=? AND command_id=?", (values["client_id"],values["command_id"])).fetchone()
            if previous:
                result = self._activation(db, previous[0])
                if any(result[k] != values[k] for k in ("character_id","conversation_id","selection_sequence")):
                    raise LibraryError(409, "Activation command ID was already used for a different selection.")
                return self._public_activation(result)
            last = db.execute("SELECT selection_sequence FROM coordinator_clients WHERE id=?", (values["client_id"],)).fetchone()
            if last and values["selection_sequence"] <= last[0]: raise LibraryError(409, "A newer selection superseded this activation request.")
            db.execute("INSERT INTO coordinator_clients(id,selection_sequence) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET selection_sequence=excluded.selection_sequence", (values["client_id"],values["selection_sequence"]))
            current = db.execute("SELECT active_id,generation FROM coordinator_state WHERE id=1").fetchone()
            if current[0]: self._invalidate(db,self._activation(db,current[0]),"Another conversation was selected.")
            generation = current[1]+1
            db.execute("UPDATE coordinator_state SET generation=? WHERE id=1", (generation,))
            aid, config, error = identifier(), {}, None
            # A failed switch must still invalidate the previous activation.
            try:
                char = self.library._detail(db, values["character_id"])
                conv = self._conversation(db, values["conversation_id"])
                if conv["character_id"] != char["id"]: raise LibraryError(422,"Choose a conversation belonging to this character.")
                if conv["archived"] or char["archived"] or self.library._campaign(db,char["campaign_id"])["archived"]: raise LibraryError(409,"Restore the campaign, character and conversation first.")
                config = {"profile_revision_id":char["profile_revision_id"],"profile_revision":char["revision"],"profile":char["published_profile"],"preferences":char["effective_preferences"],"model":self.settings.lm_studio_model,"voice_revision_id":char["voice_revision_id"],"voice":None}
                if getattr(self,'model_settings',None):
                    config['model_selection']=self.model_settings.resolved(db,character_id=char['id']);config['model']=config['model_selection']['model']
                if char["voice_revision_id"]:
                    voice = self.voices.snapshot(char["id"],char["version"],char["voice_revision_id"])
                    config["voice"] = voice.model_dump(mode="json")
                from .voice_expression import supported,POLICY
                config['voice_expression']={'policy':POLICY,'enabled':char['automatic_expression'] and supported(self.settings,config['voice'])}
                if _config is not None:config=dict(_config)
                db.execute("UPDATE conversations SET profile_revision_id=?,voice_revision_id=?,updated_at=? WHERE id=?", (config['profile_revision_id'],config['voice_revision_id'],timestamp(),conv["id"]))
            except LibraryError as exc: error = exc.detail
            # Unknown IDs cannot satisfy foreign keys; record the failed intent
            # in client sequence/state, return a recoverable failure without an activation.
            if not db.execute("SELECT 1 FROM characters WHERE id=?", (values["character_id"],)).fetchone() or not db.execute("SELECT 1 FROM conversations WHERE id=?", (values["conversation_id"],)).fetchone():
                return {"id":None,"state":"failed","error":error or "Selection not found.","generation":generation,**values}
            db.execute("INSERT INTO activations(id,client_id,command_id,selection_sequence,generation,character_id,conversation_id,config_json,state,error,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (aid,values["client_id"],values["command_id"],values["selection_sequence"],generation,values["character_id"],values["conversation_id"],json.dumps(config),"failed" if error else "ready",error,timestamp()))
            active = self._activation(db,aid)
            if not error: db.execute("UPDATE coordinator_state SET active_id=? WHERE id=1", (aid,))
            self._event(db,active,"activation.failed" if error else "activation.ready",{"generation":generation,"error":error,"config":self._public_activation(active)["config"]})
            return self._public_activation(active)

    def _public_activation(self, value):
        result = dict(value); config = dict(result.get("config",{}))
        if config.get("voice"): config["voice"] = {k:v for k,v in config["voice"].items() if k != "reference_path"}
        config.pop("profile",None); result["config"] = config
        return result

    def deactivate(self, aid, client, draft=None):
        with self.library.transaction() as db:
            active = self._activation(db,aid)
            if active["client_id"] != client: raise LibraryError(409,"This activation belongs to another browser tab.")
            current = db.execute("SELECT active_id FROM coordinator_state WHERE id=1").fetchone()[0]
            # Late cleanup from an old component cannot overwrite a newer draft.
            if current == aid:
                if draft is not None: db.execute("UPDATE conversations SET draft=?,updated_at=? WHERE id=?",(draft,timestamp(),active["conversation_id"]))
                self._invalidate(db,active,"Conversation suspended.")
        return {"state":"suspended"}

    def draft(self, aid, client, text):
        with self.library.transaction() as db:
            active = self._active(db,aid,client)
            db.execute("UPDATE conversations SET draft=?,updated_at=? WHERE id=?",(text,timestamp(),active["conversation_id"]))
        return {"saved":True}

    def is_current(self, aid, client=None):
        with self.library.db.connect() as db:
            try:
                active = self._activation(db,aid)
                self._active(db,aid,client or active["client_id"])
                return True
            except LibraryError: return False

    def turn(self, turn_id, internal=False):
        with self.library.db.connect() as db:
            row = db.execute("SELECT * FROM conversation_turns WHERE id=?",(turn_id,)).fetchone()
            if not row: raise LibraryError(404,"Turn not found.")
            return self._turn(row,internal,db)

    def _turn(self,row,internal=False,db=None):
        result = dict(row); result["config"] = json.loads(result.pop("config_json")); result["audio"] = json.loads(result.pop("audio_json")) if row["audio_json"] else None
        result['attribution']=json.loads(result.pop('attribution_json')) if result.get('attribution_json') else None
        result.pop('attribution_json',None)
        result['reply_to']=(result['config'].get('speaker_context') or {}).get('contact_ref')
        if not internal:
            result.pop("input_path"); result["config"] = self._public_activation({"config":result["config"]})["config"]
        if db is not None:
            source=db.execute('SELECT id FROM recordings WHERE turn_id=? ORDER BY created_at,id LIMIT 1',(row['id'],)).fetchone()
            result['recording_id']=source['id'] if source else None
            from .input_groups import InputGroups
            group=InputGroups.describe(db,row['id'])
            if group:result['input_group']=group
            result['attribution_version']=db.execute('SELECT COALESCE(max(revision),1) FROM input_corrections WHERE turn_id=?',(row['id'],)).fetchone()[0]
            result["audio_chunks"]=[{**json.loads(r["envelope_json"]),"played_seconds":r["played_seconds"],"playback_complete":bool(r["playback_complete"])} for r in db.execute("SELECT * FROM turn_audio_chunks WHERE turn_id=? AND attempt=? ORDER BY sequence",(row["id"],row["attempt"]))]
            result["context"]=json.loads(result.pop("context_json"))
        return result

    def insert_turn(self, aid, client, command, text, raw=None, attribution=None,delivery=None,close_now=True):
        data=text.encode() if raw is None else raw
        if attribution is not None:
            selection=selection_values(attribution)
            data+=b'\x00speaker:'+json.dumps(selection,sort_keys=True).encode()
        if delivery:data+=b'\x00delivery:'+json.dumps(delivery,sort_keys=True).encode()
        if not close_now:data+=b'\x00reply:collect'
        digest = hashlib.sha256(data).hexdigest()
        with self.library.transaction() as db:
            previous = db.execute("SELECT id,request_hash,input_kind FROM conversation_turns WHERE client_id=? AND command_id=?",(client,command)).fetchone()
            if previous:
                if previous[1] != digest or previous[2] != ("text" if raw is None else "audio"): raise LibraryError(409,"Turn command ID was already used for a different utterance.")
                return previous[0], False
            active = self._active(db,aid,client)
            from .reply_sources import ReplySources
            settings=ReplySources(self).settings(db,active['conversation_id']) if ReplySources.supported(db) else {'mode':'immediate'}
            if raw is not None and settings['mode']!='immediate':raise LibraryError(422,'Use reviewed recording uploads in collected/paused mode so transcription remains independent of reply timing.')
            from .table_store import TableStore
            preview=TableStore(self.library).resolve(db,active['character_id'],attribution)
            pending = db.execute("SELECT count(*) FROM conversation_turns WHERE activation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')",(aid,)).fetchone()[0]
            if pending and settings['mode']=='immediate' and not (preview and preview['public']['role']=='out_of_character'): raise LibraryError(409,"Wait for the current turn, or suspend and resume to cancel it.")
            if pending>=self.settings.turn_queue_limit:raise LibraryError(429,'Input queue is full. Retain the complete input and retry after processing.')
            tid, now, path = identifier(), timestamp(), None
            if raw is not None:
                path = f"assets/input-audio/{tid}.audio"
            from .knowledge import KnowledgeStore
            config={**active['config'],'knowledge':KnowledgeStore(self.library).snapshot(db,active['character_id'])}
            if delivery:config['input_delivery']=delivery
            from .table_store import TableStore
            speaker=TableStore(self.library).resolve(db,active['character_id'],attribution,accepted=True,count=not delivery or delivery.get('audible',True))
            if speaker:config['speaker_context']=speaker['public']
            state='completed' if speaker and speaker['public']['role']=='out_of_character' or delivery and not delivery.get('audible',True) else 'queued'
            db.execute("INSERT INTO conversation_turns(id,client_id,command_id,request_hash,activation_id,character_id,conversation_id,config_json,state,input_kind,input_path,user_text,created_at,updated_at,attribution_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(tid,client,command,digest,aid,active["character_id"],active["conversation_id"],json.dumps(config),state,"text" if raw is None else "audio",path,text,now,now,json.dumps(speaker) if speaker else None))
            from .acquaintance import AcquaintanceStore
            AcquaintanceStore(self.library).accept(db,tid,delivery)
            if ReplySources.supported(db):
                ReplySources.controls(db,tid,close_now)
                ReplySources(self).check_acceptance(db,active['conversation_id'])
            if raw is not None:
                dest=self.settings.data_dir/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            db.execute("UPDATE conversations SET draft='',updated_at=? WHERE id=?",(now,active["conversation_id"]))
            self._event(db,active,"turn.queued",{"input_kind":"text" if raw is None else "audio"},tid)
            return tid, True

    def transition(self, tid, state, *, text=None, delta=None, audio=None, job_id=None, error=None, expected_attempt=None):
        with self.library.transaction() as db:
            row = dict(db.execute("SELECT * FROM conversation_turns WHERE id=?",(tid,)).fetchone())
            if expected_attempt is not None and row['attempt']!=expected_attempt:return False
            if row["state"] in TERMINAL: return False
            active = self._activation(db,row["activation_id"])
            # Input command ownership is immutable. A deliberate retry can be
            # controlled by another tab through its acknowledged activation.
            try: self._active(db,active["id"],active["client_id"])
            except LibraryError:
                db.execute("UPDATE conversation_turns SET state='obsolete',error='Activation is no longer current.',updated_at=? WHERE id=?",(timestamp(),tid)); return False
            assistant = row["assistant_text"] + (delta or "")
            from datetime import datetime
            context=json.loads(row['context_json']);timings=context.setdefault('timings',{});elapsed=max(0,(datetime.fromisoformat(timestamp())-datetime.fromisoformat(context.get('attempt_started_at',row['created_at']))).total_seconds())
            timings.setdefault(state+'_seconds',round(elapsed,4))
            if delta:timings.setdefault('first_text_seconds',round(elapsed,4))
            db.execute('UPDATE conversation_turns SET context_json=? WHERE id=?',(json.dumps(context),tid))
            db.execute("UPDATE conversation_turns SET state=?,user_text=?,assistant_text=?,audio_json=?,speech_job_id=COALESCE(?,speech_job_id),error=?,updated_at=? WHERE id=?",(state,row["user_text"] if text is None else text,assistant,json.dumps(audio) if audio else row["audio_json"],job_id,error,timestamp(),tid))
            if text is not None and row['input_kind']=='audio':db.execute('UPDATE conversation_turns SET original_transcript=COALESCE(original_transcript,?) WHERE id=?',(text,tid))
            if state=='completed':
                chunks=list(db.execute('SELECT * FROM turn_audio_chunks WHERE turn_id=? AND attempt=? ORDER BY sequence',(tid,row['attempt'])))
                if chunks:
                    from .speech_delivery import streams_complete
                    full=streams_complete(chunks) and all(c['playback_complete'] for c in chunks) and json.loads(chunks[-1]['envelope_json']).get('text_end',len(assistant))>=len(assistant)
                    db.execute('UPDATE conversation_turns SET playback_complete=? WHERE id=?',(int(full),tid))
                from .reply_sources import ReplySources
                if ReplySources.supported(db):ReplySources(self).reconcile(db,row['conversation_id'])
            payload = {"state":state}
            if delta is not None: payload["text"] = delta
            if audio: payload["audio"] = audio
            if error: payload["error"] = error
            self._event(db,active,"text.delta" if delta is not None else "audio.chunk" if audio else "turn."+state,payload,tid)
            return True

    def state(self, client, after=0):
        with self.library.db.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT active_id,generation FROM coordinator_state WHERE id=1").fetchone()
            last = db.execute("SELECT selection_sequence FROM coordinator_clients WHERE id=?",(client,)).fetchone()
            active = self._activation(db,row[0]) if row[0] else None
            if active and active["client_id"] != client: active = None
            if active:
                try: self._active(db,active["id"],client)
                except LibraryError: active=None
            events=[]; conv=None; turns=[]
            cursor=db.execute("SELECT COALESCE(max(sequence),0) FROM coordinator_events").fetchone()[0]
            if active:
                conv=self._conversation(db,active["conversation_id"])
                turns=[self._turn(r,db=db) for r in db.execute("SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id",(conv["id"],))]
                for r in db.execute("SELECT * FROM coordinator_events WHERE activation_id=? AND sequence>? ORDER BY sequence LIMIT 200",(active["id"],after)):
                    event=dict(r); event["payload"]=json.loads(event.pop("payload_json")); events.append(event)
            # Snapshot is authoritative at cursor; event batches are advisory and
            # explicitly say when truncated, so no delta-dependent state is lost.
            result={"activation":self._public_activation(active) if active else None,"generation":row[1],"selection_sequence":last[0] if last else 0,"conversation":conv,"turns":turns,"events":events,"cursor":cursor,"events_truncated":len(events)==200}
        return result

    def history(self, conversation_id):
        with self.library.db.connect() as db:
            self._conversation(db,conversation_id)
            ids=[r[0] for r in db.execute("SELECT id FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id",(conversation_id,))]
        return [self.turn(t) for t in ids]

    def playback(self, aid, tid, body):
        turn=self.turn(tid,internal=True)
        audio=turn["audio"]
        with self.library.transaction() as db:
            activation=self._activation(db,aid)
            if activation["client_id"] != str(body.client_id) or activation["conversation_id"] != turn["conversation_id"] or not audio or str(body.chunk_id) != audio["chunk_id"]:
                raise LibraryError(409,"Playback receipt does not belong to this conversation/audio chunk.")
            duration=audio["duration_seconds"]
            seconds=min(body.seconds,duration)
            complete=body.complete and seconds>=duration-.1
            db.execute("UPDATE conversation_turns SET played_seconds=max(played_seconds,?),playback_complete=max(playback_complete,?) WHERE id=?",(seconds,int(complete),tid))
        return {"saved":True}

    def recover(self):
        with self.library.transaction() as db:
            db.execute("UPDATE activations SET state='obsolete',error='Application restarted. Resume the conversation.' WHERE state='ready'")
            db.execute("UPDATE coordinator_state SET active_id=NULL WHERE id=1")
            db.execute("UPDATE conversation_turns SET state='failed',error='Application restarted before this turn finished. Retry the reply.',updated_at=? WHERE state NOT IN ('completed','failed','obsolete','interrupted')",(timestamp(),))
