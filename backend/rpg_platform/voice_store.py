"""Versioned preset/assignment storage and immutable speech job snapshots."""
import json
import re
from .library import LibraryError, SQLiteLibrary, identifier, timestamp
from .voice_models import VoiceSettings, SpeechSnapshot
from .voice_catalog import VOICES,speech_engine,builtin_voice

def copy_preset(db, source_id, name):
    source = db.execute("SELECT * FROM voice_presets WHERE id=?", (source_id,)).fetchone()
    if not source: raise LibraryError(404, "Voice preset not found.")
    revision = db.execute("SELECT * FROM voice_revisions WHERE id=?", (source["active_revision_id"],)).fetchone()
    preset_id, revision_id, now = identifier(), identifier(), timestamp()
    db.execute("INSERT INTO voice_presets(id,campaign_id,name,active_revision_id,created_at,updated_at) VALUES (?,?,?,?,?,?)",
               (preset_id, source["campaign_id"], name, revision_id, now, now))
    db.execute("INSERT INTO voice_revisions(id,preset_id,revision,asset_id,settings_json,created_at,reason) VALUES (?,?,1,?,?,?,?)",
               (revision_id, preset_id, revision["asset_id"], revision["settings_json"], now, "Independent copy"))
    return preset_id

def pronunciations(text, settings):
    rules = {p.written.casefold(): p.spoken for p in settings.pronunciations}
    if not rules: return text
    pattern = r"(?<!\w)(?:" + "|".join(re.escape(p.written) for p in sorted(settings.pronunciations, key=lambda p: len(p.written), reverse=True)) + r")(?!\w)"
    return re.sub(pattern, lambda match: rules[match.group().casefold()], text, flags=re.IGNORECASE)

class VoiceStore:
    def __init__(self, library: SQLiteLibrary, assets):
        self.library, self.assets = library, assets

    def _preset(self, db, preset_id):
        row = db.execute("SELECT * FROM voice_presets WHERE id=?", (preset_id,)).fetchone()
        if not row: raise LibraryError(404, "Voice preset not found.")
        return dict(row)

    def _detail(self, db, preset_id):
        row = self._preset(db, preset_id)
        revision = dict(db.execute("SELECT * FROM voice_revisions WHERE id=?", (row["active_revision_id"],)).fetchone())
        row.update(revision_id=revision["id"], revision=revision["revision"], asset_id=revision["asset_id"], settings=json.loads(revision["settings_json"]))
        row["linked_characters"] = [dict(r) for r in db.execute("SELECT id,name,archived FROM characters WHERE voice_preset_id=? ORDER BY name", (preset_id,))]
        return row

    def get(self, preset_id):
        with self.library.db.connect() as db: return self._detail(db, preset_id)

    def list(self, campaign_id):
        with self.library.db.connect() as db:
            self.library._campaign(db, campaign_id)
            return [self._detail(db, row[0]) for row in db.execute("SELECT id FROM voice_presets WHERE campaign_id=? ORDER BY name,id", (campaign_id,))]

    def _validate_asset(self, db, campaign_id, asset_id):
        row = db.execute("SELECT * FROM voice_assets WHERE id=? AND campaign_id=?", (asset_id, campaign_id)).fetchone()
        if not row: raise LibraryError(422, "Choose a reference belonging to this campaign.")
        return dict(row)

    def _simple(self,db,character_id,body):
        char=self.library._detail(db,character_id)
        self.library._writable(db,char,body.expected_character_version)
        if char['archived']:raise LibraryError(409,'Restore this NPC before configuring its voice.')
        if char['voice_revision_id']!=(str(body.expected_voice_revision_id) if body.expected_voice_revision_id else None):raise LibraryError(409,'The assigned voice changed. Reload the NPC before saving or previewing.')
        old=self._detail(db,char['voice_preset_id']) if char['voice_preset_id'] else None
        values=dict(old['settings']) if old else {}
        engine=body.engine or ('kokoro' if body.source=='builtin' else 'chatterbox')
        if (engine=='kokoro')!=(body.source=='builtin'):raise LibraryError(422,'Choose a recording for the selected voice model.')
        values.update(engine=engine,volume=body.volume,playback_speed=body.playback_speed)
        if engine=='kokoro':values['builtin_voice']=body.builtin_voice
        language=char['effective_preferences']['language']
        if not old and language=='pt-BR':values['preview_text']='Preciso de escoltas para levar esta carroça em segurança até Phandalin.'
        if body.source=='builtin' and body.builtin_voice not in {v[0] for v in VOICES[language]}:raise LibraryError(422,'Choose a voice compatible with this campaign language.')
        asset_id=str(body.asset_id) if body.asset_id else old['asset_id'] if old else None
        if body.source=='recording' and not asset_id:raise LibraryError(422,'Choose a clean voice recording first.')
        asset=self._validate_asset(db,char['campaign_id'],asset_id) if asset_id else None
        if not old or old['asset_id']!=asset_id:
            values.pop('reference_text',None);values.pop('reference_text_sha256',None)
        if body.reference_text is not None:
            values.update(reference_text=body.reference_text.strip() or None,reference_text_sha256=asset['normalized_sha256'] if asset and body.reference_text.strip() else None)
        settings=VoiceSettings.model_validate(values)
        self._validate_reference(settings,asset)
        return char,old,asset_id,settings

    @staticmethod
    def _validate_reference(settings,asset):
        if settings.engine=='qwen3' and (not asset or not settings.reference_text or not settings.reference_text.strip() or settings.reference_text_sha256!=asset['normalized_sha256']):
            raise LibraryError(422,'Check the words in the selected sample before using Qwen3-TTS.')

    def simple_save(self,character_id,body):
        with self.library.transaction() as db:
            char,old,asset_id,settings=self._simple(db,character_id,body)
            values=settings.model_dump(mode='json')
            flag=body.automatic_expression
            if flag is not None and flag!=char['automatic_expression']:
                db.execute('UPDATE characters SET automatic_expression=?,version=version+1,updated_at=? WHERE id=?',(flag,timestamp(),character_id))
            if old and old['asset_id']==asset_id and old['settings']==values:return self.library._detail(db,character_id)
            shared=bool(old and db.execute('SELECT count(*) FROM characters WHERE voice_preset_id=?',(old['id'],)).fetchone()[0]>1)
            if old and not shared:
                self._revision(db,old['id'],asset_id,values,'Saved NPC voice')
            else:
                preset_id,revision_id,now=identifier(),identifier(),timestamp()
                db.execute('INSERT INTO voice_presets(id,campaign_id,name,active_revision_id,created_at,updated_at) VALUES (?,?,?,?,?,?)',(preset_id,char['campaign_id'],char['name']+' voice',revision_id,now,now))
                db.execute('INSERT INTO voice_revisions(id,preset_id,revision,asset_id,settings_json,created_at,reason) VALUES (?,?,1,?,?,?,?)',(revision_id,preset_id,asset_id,json.dumps(values),now,'Saved NPC voice'))
                db.execute('UPDATE characters SET voice_preset_id=?,version=version+1,updated_at=? WHERE id=?',(preset_id,now,character_id))
            return self.library._detail(db,character_id)

    def draft_snapshot(self,character_id,body):
        with self.library.db.connect() as db:
            char,_,asset_id,settings=self._simple(db,character_id,body)
            return self._snapshot(db,char,None,None,asset_id,settings,body.text)

    def _snapshot(self,db,char,preset_id,revision_id,asset_id,settings,text=None):
        language=char['effective_preferences']['language']
        asset=self._validate_asset(db,char['campaign_id'],asset_id) if asset_id else None
        self._validate_reference(settings,asset)
        if asset is None and speech_engine(settings.model_dump(mode='json'),language)!='kokoro':raise LibraryError(422,'Choose a reference recording for this voice.')
        text=text or ('Preciso de escoltas para levar esta carroça em segurança até Phandalin.' if language=='pt-BR' else 'There is good work ahead. Can you hear me clearly?')
        if not text.strip():raise LibraryError(422,'Enter a preview sentence.')
        spoken=pronunciations(text,settings)
        if len(spoken)>800:raise LibraryError(422,'Pronunciation replacements make this preview too long. Shorten it.')
        return SpeechSnapshot(job_id=identifier(),character_id=char['id'],preset_id=preset_id,voice_revision_id=revision_id,asset_id=asset_id,reference_sha256=asset['normalized_sha256'] if asset else None,reference_path=str(self.assets.path(asset['normalized_path'])) if asset else None,text=text.strip(),spoken_text=spoken.strip(),settings=settings,language=language)

    def _writable(self, db, preset, expected, confirm_shared=False):
        self.library._check(preset, expected)
        if self.library._campaign(db, preset["campaign_id"])["archived"]: raise LibraryError(409, "Restore the campaign before editing its voices.")
        linked = db.execute("SELECT count(*) FROM characters WHERE voice_preset_id=?", (preset["id"],)).fetchone()[0]
        if linked > 1 and not confirm_shared: raise LibraryError(409, f"This preset is shared by {linked} characters. Explicitly confirm the shared change, or make an independent copy.")

    def create(self, campaign_id, name, asset_id, settings):
        with self.library.transaction() as db:
            if self.library._campaign(db, campaign_id)["archived"]: raise LibraryError(409, "Restore the campaign before creating a voice.")
            asset=self._validate_asset(db, campaign_id, asset_id)
            self._validate_reference(VoiceSettings.model_validate(settings),asset)
            preset_id, revision_id, now = identifier(), identifier(), timestamp()
            db.execute("INSERT INTO voice_presets(id,campaign_id,name,active_revision_id,created_at,updated_at) VALUES (?,?,?,?,?,?)", (preset_id, campaign_id, name, revision_id, now, now))
            db.execute("INSERT INTO voice_revisions(id,preset_id,revision,asset_id,settings_json,created_at,reason) VALUES (?,?,1,?,?,?,?)",
                       (revision_id, preset_id, asset_id, json.dumps(settings), now, "Initial voice"))
            return self._detail(db, preset_id)

    def _revision(self, db, preset_id, asset_id, settings, reason):
        revision_id = identifier()
        number = db.execute("SELECT max(revision)+1 FROM voice_revisions WHERE preset_id=?", (preset_id,)).fetchone()[0]
        db.execute("INSERT INTO voice_revisions(id,preset_id,revision,asset_id,settings_json,created_at,reason) VALUES (?,?,?,?,?,?,?)",
                   (revision_id, preset_id, number, asset_id, json.dumps(settings), timestamp(), reason))
        db.execute("UPDATE voice_presets SET active_revision_id=?,version=version+1,updated_at=? WHERE id=?", (revision_id, timestamp(), preset_id))

    def save(self, preset_id, values):
        with self.library.transaction() as db:
            preset = self._preset(db, preset_id)
            self._writable(db, preset, values["expected_version"], values["confirm_shared"])
            asset=self._validate_asset(db, preset["campaign_id"], values["asset_id"])
            self._validate_reference(VoiceSettings.model_validate(values['settings']),asset)
            self._revision(db, preset_id, values["asset_id"], values["settings"], "Edited voice")
            db.execute("UPDATE voice_presets SET name=? WHERE id=?", (values["name"], preset_id))
            return self._detail(db, preset_id)

    def copy(self, preset_id, name, expected):
        with self.library.transaction() as db:
            preset = self._preset(db, preset_id)
            self._writable(db, preset, expected, True)
            return self._detail(db, copy_preset(db, preset_id, name))

    def revisions(self, preset_id):
        with self.library.db.connect() as db:
            self._preset(db, preset_id)
            rows = []
            for r in db.execute("SELECT * FROM voice_revisions WHERE preset_id=? ORDER BY revision DESC", (preset_id,)):
                row = dict(r); row["settings"] = json.loads(row.pop("settings_json")); rows.append(row)
            return rows

    def restore(self, preset_id, revision_id, expected, confirm):
        with self.library.transaction() as db:
            preset = self._preset(db, preset_id); self._writable(db, preset, expected, confirm)
            r = db.execute("SELECT * FROM voice_revisions WHERE id=? AND preset_id=?", (revision_id, preset_id)).fetchone()
            if not r: raise LibraryError(404, "Voice revision not found for this preset.")
            self._revision(db, preset_id, r["asset_id"], json.loads(r["settings_json"]), f"Restored voice revision {r['revision']}")
            return self._detail(db, preset_id)

    def assign(self, character_id, preset_id, expected):
        with self.library.transaction() as db:
            char = self.library._row(db, character_id); self.library._writable(db, char, expected)
            if char["archived"]: raise LibraryError(409, "Restore the character before assigning a voice.")
            if preset_id and self._preset(db, preset_id)["campaign_id"] != char["campaign_id"]: raise LibraryError(422, "Choose a voice in this campaign.")
            db.execute("UPDATE characters SET voice_preset_id=?,version=version+1,updated_at=? WHERE id=?", (preset_id, timestamp(), character_id))
            return self.library._detail(db, character_id)

    def snapshot(self, character_id, expected, revision_id, text=None):
        with self.library.db.connect() as db:
            char = self.library._row(db, character_id); self.library._writable(db, char, expected)
            if char["archived"]: raise LibraryError(409, "Restore the character before testing its voice.")
            if not char["voice_preset_id"]: raise LibraryError(422, "Assign a voice to this character first.")
            preset = self._detail(db, char["voice_preset_id"])
            if preset["revision_id"] != revision_id: raise LibraryError(409, "The assigned voice changed. Reload voices before testing.")
            settings = VoiceSettings.model_validate(preset["settings"])
            text = text if text is not None else settings.preview_text
            return self._snapshot(db,self.library._detail(db,character_id),preset['id'],revision_id,preset['asset_id'],settings,text)

    def insert_job(self, snapshot):
        with self.library.transaction() as db:
            db.execute("INSERT INTO speech_jobs(id,character_id,voice_revision_id,state,snapshot_json,created_at,updated_at) VALUES (?,?,?,'queued',?,?,?)",
                       (str(snapshot.job_id), str(snapshot.character_id), str(snapshot.voice_revision_id) if snapshot.voice_revision_id else None, snapshot.model_dump_json(), timestamp(), timestamp()))

    def job(self, job_id, internal=False):
        with self.library.db.connect() as db:
            r = db.execute("SELECT * FROM speech_jobs WHERE id=?", (job_id,)).fetchone()
            if not r: raise LibraryError(404, "Speech preview not found.")
            row = dict(r); snapshot = json.loads(row.pop("snapshot_json"))
            row["snapshot"] = snapshot if internal else {k: v for k, v in snapshot.items() if k != "reference_path"}
            row["metadata"] = json.loads(row.pop("metadata_json"))
            path = row.pop("artifact_path")
            row["audio_url"] = f"/api/speech/jobs/{job_id}/audio" if path and row["state"] == "completed" else None
            if internal: row["artifact_path"] = path
            return row

    def stream_piece(self,snapshot,piece):
        """Publish an immutable derived audio job through the existing asset API."""
        import hashlib,math
        from uuid import uuid5
        index=piece.get('index')
        if type(index) is not int or not 0<=index<160 or type(piece.get('final')) is not bool:raise ValueError('Invalid speech piece sequence.')
        child=uuid5(snapshot.job_id,'piece:'+str(index))
        if piece.get('job_id')!=str(snapshot.job_id) or piece.get('piece_id')!=str(child):raise ValueError('Speech piece belongs to another job.')
        relative='assets/generated-audio/'+str(child)+'.wav'
        if piece.get('artifact')!=relative:raise ValueError('Invalid speech piece artifact.')
        path=self.assets.path(relative)
        import soundfile as sf
        info=sf.info(path);duration=info.frames/info.samplerate
        if info.channels!=1 or info.samplerate!=24000 or not math.isfinite(duration) or not 0<duration<=90:raise ValueError('Invalid speech piece audio.')
        final=piece['final']
        derived=snapshot.model_copy(update={'job_id':child,'text':snapshot.text if final else '', 'spoken_text':snapshot.spoken_text if final else ''})
        metadata={**piece.get('metadata',{}),'stream_parent_id':str(snapshot.job_id),'stream_piece':index,'stream_final':final,'duration_seconds':duration,'sample_rate':info.samplerate,'artifact_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        with self.library.transaction() as db:
            parent=db.execute('SELECT state FROM speech_jobs WHERE id=?',(str(snapshot.job_id),)).fetchone()
            if not parent or parent['state'] in {'cancelled','failed','completed'}:
                if not db.execute('SELECT 1 FROM speech_jobs WHERE id=?',(str(child),)).fetchone():path.unlink(missing_ok=True)
                return None
            now=timestamp()
            db.execute("INSERT INTO speech_jobs(id,character_id,voice_revision_id,state,snapshot_json,artifact_path,metadata_json,created_at,updated_at,priority) VALUES (?,?,?,'completed',?,?,?,?,?,0)",
                (str(child),str(snapshot.character_id),str(snapshot.voice_revision_id) if snapshot.voice_revision_id else None,derived.model_dump_json(),relative,json.dumps(metadata),now,now))
        return self.job(str(child))

    def update_job(self, job_id, state, *, error=None, artifact=None, metadata=None):
        with self.library.transaction() as db:
            # Cancellation cannot be overwritten by late progress/completion.
            db.execute("UPDATE speech_jobs SET state=?,error=?,artifact_path=?,metadata_json=?,updated_at=? WHERE id=? AND state NOT IN ('cancelled','failed','completed')",
                       (state, error, artifact, json.dumps(metadata or {}), timestamp(), job_id))

    def cancel(self, job_id):
        with self.library.transaction() as db:
            db.execute("UPDATE speech_jobs SET state='cancelled',updated_at=? WHERE id=? AND state NOT IN ('completed','failed','cancelled')", (timestamp(), job_id))
        return self.job(job_id)

    def recover_jobs(self):
        with self.library.transaction() as db:
            db.execute("UPDATE speech_jobs SET state='failed',error='Application restarted before this preview finished. Test voice again.',updated_at=? WHERE state IN ('queued','preparing','synthesizing')", (timestamp(),))

