"""Persistent library operations. All writes use CAS under BEGIN IMMEDIATE."""
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import io
import json
import sqlite3
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from .database import Database
from .library_models import ResponseDefaults
from .templates import TEMPLATES


class LibraryError(Exception):
    def __init__(self, status: int, detail: str, current_version: int | None = None):
        self.status, self.detail, self.current_version = status, detail, current_version
        super().__init__(detail)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def identifier():
    return str(uuid4())


class SQLiteLibrary:
    def __init__(self, db: Database):
        self.db = db

    @contextmanager
    def transaction(self):
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def _campaign(self, db, campaign_id):
        row = db.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not row:
            raise LibraryError(404, "Campaign not found.")
        return dict(row)

    def _row(self, db, character_id):
        row = db.execute("SELECT * FROM characters WHERE id=?", (character_id,)).fetchone()
        if not row:
            raise LibraryError(404, "Character not found.")
        return dict(row)

    def _check(self, row, expected):
        if row["version"] != expected:
            raise LibraryError(409, "This record changed in another tab. Your edits have not been saved. Reload the latest record before retrying.", row["version"])

    def _writable(self, db, row, expected):
        self._check(row, expected)
        if self._campaign(db, row["campaign_id"])["archived"]:
            raise LibraryError(409, "Restore this campaign before editing its characters.")

    def campaigns(self):
        with self.db.connect() as db:
            return [dict(r) for r in db.execute("SELECT c.*, (SELECT count(*) FROM characters ch WHERE ch.campaign_id=c.id AND ch.archived=0) AS character_count FROM campaigns c ORDER BY c.archived, c.name COLLATE NOCASE, c.id")]

    def create_campaign(self, name, description="", language=None):
        with self.transaction() as db:
            campaign_id = identifier()
            now = timestamp()
            language=language or self.defaults(db)['preferences']['language']
            db.execute("INSERT INTO campaigns(id,name,description,language,created_at,updated_at) VALUES (?,?,?,?,?,?)", (campaign_id, name, description, language, now, now))
            return self._campaign(db, campaign_id)

    def update_campaign(self, campaign_id, values):
        with self.transaction() as db:
            row = self._campaign(db, campaign_id)
            self._check(row, values["expected_version"])
            language=values.get('language') or row['language']
            db.execute("UPDATE campaigns SET name=?, description=?, archived=?, language=?, version=version+1, updated_at=? WHERE id=?",
                       (values["name"], values["description"], int(values["archived"]), language, timestamp(), campaign_id))
            if language!=row['language']:
                active=db.execute('SELECT a.* FROM activations a JOIN coordinator_state s ON s.active_id=a.id JOIN characters c ON c.id=a.character_id WHERE c.campaign_id=?',(campaign_id,)).fetchone()
                if active:
                    reason='Campaign language changed. Resume the conversation to use the campaign language.'
                    db.execute("UPDATE activations SET state='obsolete' WHERE id=?",(active['id'],))
                    db.execute("UPDATE conversation_turns SET state='obsolete',error=?,updated_at=? WHERE activation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')",(reason,timestamp(),active['id']))
                    db.execute('UPDATE coordinator_state SET active_id=NULL WHERE active_id=?',(active['id'],))
                    db.execute("INSERT INTO coordinator_events(activation_id,character_id,conversation_id,kind,payload_json,created_at) VALUES (?,?,?,'activation.obsolete',?,?)",(active['id'],active['character_id'],active['conversation_id'],json.dumps({'reason':reason}),timestamp()))
            return self._campaign(db, campaign_id)

    def defaults(self, db=None):
        if db is None:
            with self.db.connect() as connection:
                return self.defaults(connection)
        row = db.execute("SELECT value_json FROM runtime_settings WHERE key='response_defaults'").fetchone()
        value = json.loads(row[0]) if row else {"version": 1, "preferences": {}}
        return {**value, "preferences": ResponseDefaults.model_validate(value['preferences']).model_dump()}

    def save_defaults(self, values):
        with self.transaction() as db:
            current = self.defaults(db)
            self._check(current, values["expected_version"])
            result = {"version": current["version"] + 1, "preferences": values["preferences"]}
            db.execute("INSERT INTO runtime_settings(key,value_json) VALUES ('response_defaults',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP", (json.dumps(result),))
            return result

    def _detail(self, db, character_id):
        row = self._row(db, character_id)
        profile = dict(db.execute("SELECT * FROM profile_revisions WHERE id=? AND character_id=?", (row["active_profile_id"], character_id)).fetchone())
        defaults = self.defaults(db)["preferences"]
        overrides = json.loads(row.pop("response_overrides_json"))
        row["tags"] = json.loads(row.pop("tags_json"))
        row.update(favorite=bool(row["favorite"]), archived=bool(row["archived"]), published_profile=profile["text"],
                   revision=profile["revision"], profile_revision_id=row.pop("active_profile_id"),
                   response_overrides=overrides, effective_preferences={**defaults, **{k: v for k, v in overrides.items() if v is not None},'language':self._campaign(db,row['campaign_id'])['language']})
        row["has_draft"] = row["draft_profile"] != profile["text"]
        row["portrait_url"] = f"/api/portraits/{row['portrait_id']}" if row["portrait_id"] else None
        voice = db.execute("SELECT p.name,p.active_revision_id FROM voice_presets p WHERE p.id=?", (row["voice_preset_id"],)).fetchone() if row["voice_preset_id"] else None
        row["voice_revision_id"] = voice["active_revision_id"] if voice else None
        row["voice_name"] = voice["name"] if voice else None
        row['automatic_expression']=bool(row['automatic_expression'])
        return row

    def get(self, character_id):
        with self.db.connect() as db:
            return self._detail(db, character_id)

    def list_for_campaign(self, campaign_id, query="", tag="", favorites=False, archived="active"):
        with self.db.connect() as db:
            self._campaign(db, campaign_id)
            ids = [r[0] for r in db.execute("SELECT id FROM characters WHERE campaign_id=? ORDER BY favorite DESC,name COLLATE NOCASE,id", (campaign_id,))]
            result = [self._detail(db, item) for item in ids]
        q = query.casefold().strip()
        return [r for r in result if (archived == "all" or r["archived"] == (archived == "archived"))
                and (not favorites or r["favorite"]) and (not tag or tag.casefold() in r["tags"])
                and (not q or q in " ".join([r["name"], r["description"], *r["tags"]]).casefold())]

    def _insert(self, db, campaign_id, name, profile, *, description="", tags=None, overrides=None, portrait_id=None, template_id=None, template_version=None):
        character_id, revision_id = identifier(), identifier()
        now = timestamp()
        db.execute("INSERT INTO characters(id,campaign_id,name,description,tags_json,response_overrides_json,draft_profile,active_profile_id,portrait_id,template_id,template_version,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (character_id, campaign_id, name, description, json.dumps(tags or []), json.dumps(overrides or {}), profile, revision_id, portrait_id, template_id, template_version, now, now))
        db.execute("INSERT INTO profile_revisions(id,character_id,revision,text,created_at,reason) VALUES (?,?,1,?,?,?)",
                   (revision_id, character_id, profile, now, "Initial profile"))
        return character_id

    def create(self, campaign_id, name, template_id):
        template = TEMPLATES.get(template_id)
        if not template:
            raise LibraryError(422, "Unknown starter template.")
        with self.transaction() as db:
            if self._campaign(db, campaign_id)["archived"]:
                raise LibraryError(409, "Restore this campaign before adding characters.")
            character_id = self._insert(db, campaign_id, name, template["profile"], template_id=template_id, template_version=template["version"])
            return self._detail(db, character_id)

    def save(self, character_id, values, publish=False):
        text = values["draft_profile"]
        if publish and not text.strip():
            raise LibraryError(422, "A published profile cannot be empty.")
        with self.transaction() as db:
            row = self._row(db, character_id)
            self._writable(db, row, values["expected_version"])
            if row["archived"]:
                raise LibraryError(409, "Restore the character before editing.")
            db.execute("UPDATE characters SET name=?,description=?,tags_json=?,favorite=?,response_overrides_json=?,draft_profile=?,version=version+1,updated_at=? WHERE id=?",
                       (values["name"], values["description"], json.dumps(values["tags"]), int(values["favorite"]),
                        json.dumps(values["response_overrides"]), text, timestamp(), character_id))
            if publish:
                current = self._detail(db, character_id)
                if text != current["published_profile"]:
                    self._new_revision(db, character_id, text, "Published draft")
            return self._detail(db, character_id)

    def _new_revision(self, db, character_id, text, reason, restored_from=None):
        revision_id = identifier()
        number = db.execute("SELECT COALESCE(MAX(revision),0)+1 FROM profile_revisions WHERE character_id=?", (character_id,)).fetchone()[0]
        db.execute("INSERT INTO profile_revisions(id,character_id,revision,text,created_at,reason,restored_from) VALUES (?,?,?,?,?,?,?)",
                   (revision_id, character_id, number, text, timestamp(), reason, restored_from))
        db.execute("UPDATE characters SET active_profile_id=?,draft_profile=? WHERE id=?", (revision_id, text, character_id))

    def revisions(self, character_id):
        with self.db.connect() as db:
            self._row(db, character_id)
            return [dict(row) for row in db.execute("SELECT * FROM profile_revisions WHERE character_id=? ORDER BY revision DESC", (character_id,))]

    def restore_revision(self, character_id, revision_id, expected_version):
        with self.transaction() as db:
            row = self._row(db, character_id)
            self._writable(db, row, expected_version)
            if row["archived"]:
                raise LibraryError(409, "Restore the character before editing.")
            revision = db.execute("SELECT * FROM profile_revisions WHERE id=? AND character_id=?", (revision_id, character_id)).fetchone()
            if not revision:
                raise LibraryError(404, "Profile revision not found for this character.")
            self._new_revision(db, character_id, revision["text"], f"Restored revision {revision['revision']}", revision_id)
            db.execute("UPDATE characters SET version=version+1,updated_at=? WHERE id=?", (timestamp(), character_id))
            return self._detail(db, character_id)

    def duplicate(self, character_id, name, expected_version):
        with self.transaction() as db:
            source = self._detail(db, character_id)
            self._writable(db, source, expected_version)
            duplicate_id = self._insert(db, source["campaign_id"], name, source["published_profile"], description=source["description"],
                                        tags=source["tags"], overrides=source["response_overrides"], portrait_id=source["portrait_id"],
                                        template_id=source["template_id"], template_version=source["template_version"])
            # Copy the persisted working draft too, independently of publication.
            db.execute("UPDATE characters SET draft_profile=?,automatic_expression=? WHERE id=?", (source["draft_profile"],source['automatic_expression'],duplicate_id))
            if source.get("voice_preset_id"):
                from .voice_store import copy_preset
                independent_voice = copy_preset(db, source["voice_preset_id"], (name + " voice")[:120])
                db.execute("UPDATE characters SET voice_preset_id=? WHERE id=?", (independent_voice, duplicate_id))
            return self._detail(db, duplicate_id)

    def archive(self, character_id, archived, expected_version):
        with self.transaction() as db:
            row = self._row(db, character_id)
            self._writable(db, row, expected_version)
            db.execute("UPDATE characters SET archived=?,version=version+1,updated_at=? WHERE id=?", (int(archived), timestamp(), character_id))
            return self._detail(db, character_id)

    def portrait(self, character_id, expected_version, encoded=None):
        png = None
        if encoded is not None:
            try:
                raw = base64.b64decode(encoded, validate=True)
                if len(raw) > 2 * 1024 * 1024:
                    raise ValueError("Portrait is larger than 2 MB.")
                with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
                    if image.width * image.height > 16_000_000 or getattr(image, "n_frames", 1) != 1:
                        raise ValueError("Use a still image no larger than 16 megapixels.")
                    image.verify()
                with Image.open(io.BytesIO(raw)) as image:
                    converted = ImageOps.exif_transpose(image).convert("RGBA")
                    converted.thumbnail((512, 512))
                    output = io.BytesIO()
                    converted.save(output, format="PNG")
                    png = output.getvalue()
            except (ValueError, OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
                raise LibraryError(422, f"Invalid portrait: {exc}") from exc
        with self.transaction() as db:
            row = self._row(db, character_id)
            self._writable(db, row, expected_version)
            if row["archived"]:
                raise LibraryError(409, "Restore the character before editing.")
            portrait_id = None
            if png:
                portrait_id = identifier()
                # Small normalized portraits are transactionally stored as blobs.
                # General audio/large assets remain file based in later milestones.
                db.execute("INSERT INTO portraits(id,png,created_at) VALUES (?,?,?)", (portrait_id, png, timestamp()))
            db.execute("UPDATE characters SET portrait_id=?,version=version+1,updated_at=? WHERE id=?", (portrait_id, timestamp(), character_id))
            return self._detail(db, character_id)

    def portrait_bytes(self, portrait_id):
        with self.db.connect() as db:
            row = db.execute("SELECT png FROM portraits WHERE id=?", (portrait_id,)).fetchone()
            if not row:
                raise LibraryError(404, "Portrait not found.")
            return row[0]

