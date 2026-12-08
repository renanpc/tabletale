"""Milestone 02: audio validation, isolation, immutable jobs and worker lifecycle."""
import asyncio
import hashlib
import io
import sqlite3
from uuid import uuid4

import httpx
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.database import Database, MIGRATIONS
from rpg_platform.library import LibraryError
from rpg_platform.speech import ProcessSpeechEngine, SpeechService
from rpg_platform.voice_models import PreviewRequest, VoiceSettings
from rpg_platform.voice_store import pronunciations


def wav(seconds=12, rate=16000, channels=1, kind="tone"):
    t = np.arange(round(seconds * rate)) / rate
    signal = .16 * np.sin(2 * np.pi * (190*t + .8*t*t))
    if kind == "silent": signal *= 0
    if kind == "clipped": signal = np.sign(signal)
    if kind == "nan": signal[:] = np.nan
    if channels > 1: signal = np.repeat(signal[:, None], channels, axis=1)
    output = io.BytesIO()
    sf.write(output, signal, rate, format="WAV", subtype="FLOAT" if kind == "nan" else "PCM_16")
    return output.getvalue()


class FakeEngine:
    state = "unavailable"
    detail = "Test engine; no GPU model."
    metadata = {}
    def __init__(self, root):
        self.root, self.snapshots = root, []
        self.active = self.maximum = self.stops = 0
        self.gate = None
        self.error = None

    async def prepare(self,language='en'): self.state = "ready"

    async def synthesize(self, snapshot, progress):
        self.snapshots.append(snapshot)
        self.active += 1; self.maximum = max(self.maximum, self.active)
        try:
            self.state = "ready"
            await progress("synthesizing")
            if self.gate: await self.gate.wait()
            if self.error: raise RuntimeError(self.error)
            path = self.root / "assets/generated-audio" / f"{snapshot.job_id}.wav"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(wav(1))
            return {"artifact": path.relative_to(self.root).as_posix(), "metadata": {"reference_sha256": snapshot.reference_sha256}}
        finally: self.active -= 1

    async def stop(self): self.state = "unavailable"; self.stops += 1


@pytest.fixture
def context(tmp_path):
    settings = Settings(data_dir=tmp_path, frontend_dir=tmp_path / "frontend")
    engine = FakeEngine(tmp_path)
    app = create_app(settings, speech_engine=engine, transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"models": []})))
    with TestClient(app) as client:
        camp = client.post("/api/campaigns", json={"name": "Voice tests"}).json()
        yield client, app, camp, engine


def upload(client, camp, **kwargs):
    raw = wav(**kwargs)
    result = client.post(f"/api/campaigns/{camp['id']}/voice-assets?filename=reference.wav", content=raw)
    assert result.status_code == 201, result.text
    return result.json(), raw


def npc(client, camp, asset, name="Gundren"):
    char = client.post(f"/api/campaigns/{camp['id']}/characters", json={"name": name, "template_id": "blank"}).json()
    preset = client.post(f"/api/campaigns/{camp['id']}/voice-presets", json={"name": name + " voice", "asset_id": asset["id"]}).json()
    char = client.put(f"/api/characters/{char['id']}/voice", json={"expected_version": char["version"], "preset_id": preset["id"]}).json()
    return char, preset


def save_body(preset, **overrides):
    return {"name": preset["name"], "asset_id": preset["asset_id"], "settings": preset["settings"], "expected_version": preset["version"], **overrides}


def preview_body(char, preset):
    return {"expected_character_version": char["version"], "voice_revision_id": preset["revision_id"]}


def test_reference_roundtrip_normalization_and_original_retrim(context):
    client, app, camp, _ = context
    asset, raw = upload(client, camp, seconds=40, rate=44100, channels=2)
    assert asset["original_sha256"] == hashlib.sha256(raw).hexdigest()
    assert asset["source"]["channels"] == 2
    assert asset["normalized"]["duration_seconds"] == 30
    assert client.get(asset["original_url"]).content == raw
    normalized = client.get(asset["normalized_url"]).content
    assert hashlib.sha256(normalized).hexdigest() == asset["normalized_sha256"]
    audio, rate = sf.read(io.BytesIO(normalized))
    assert rate == 24000 and audio.ndim == 1 and np.max(np.abs(audio)) < .91
    result = client.post(f"/api/voice-assets/{asset['id']}/trim", json={"start_seconds": 31, "end_seconds": 39})
    assert result.status_code == 201, result.text
    trimmed = result.json()
    assert trimmed["id"] != asset["id"] and trimmed["original_sha256"] == asset["original_sha256"]
    assert trimmed["normalized"]["duration_seconds"] == 8
    assert len(client.get(f"/api/campaigns/{camp['id']}/voice-assets").json()) == 2
    with pytest.raises(LibraryError, match="Invalid stored asset"):
        app.state.voice_assets.path("../outside.wav")


@pytest.mark.parametrize("kwargs,message", [
    ({"kind": "silent"}, "silent or too quiet"), ({"kind": "clipped"}, "clipped"),
    ({"seconds": 4}, "5.1 and 120"), ({"channels": 3}, "mono/stereo"),
    ({"rate": 4000}, "8 and 96"), ({"kind": "nan"}, "non-finite"),
])
def test_invalid_audio_actionable(context, kwargs, message):
    client, _, camp, _ = context
    response = client.post(f"/api/campaigns/{camp['id']}/voice-assets", content=wav(**kwargs))
    assert response.status_code == 422 and message in response.json()["detail"]


def test_invalid_container_window_size_and_missing_asset(context):
    client, app, camp, _ = context
    base = f"/api/campaigns/{camp['id']}/voice-assets"
    assert client.post(base, content=b"not audio").status_code == 422
    assert client.post(base, content=b"x"*(25*1024*1024+1)).status_code == 413
    assert client.post(base + "?start_seconds=10&end_seconds=20", content=wav()).status_code == 422
    asset, _ = upload(client, camp)
    row = app.state.voice_assets.get(asset["id"], public=False)
    app.state.voice_assets.path(row["normalized_path"]).unlink()
    assert client.get(asset["normalized_url"]).status_code == 410


def test_independent_copy_shared_confirmation_history_and_duplicate(context):
    client, app, camp, _ = context
    asset, _ = upload(client, camp)
    first, preset = npc(client, camp, asset)
    second, other = npc(client, camp, asset, "Sildar")
    second = client.put(f"/api/characters/{second['id']}/voice", json={"expected_version": second["version"], "preset_id": preset["id"]}).json()
    endpoint = f"/api/voice-presets/{preset['id']}"
    body = save_body(preset, settings={**preset["settings"], "temperature": .5})
    assert client.put(endpoint, json=body).status_code == 409
    updated = client.put(endpoint, json={**body, "confirm_shared": True}).json()
    assert updated["revision"] == 2 and len(updated["linked_characters"]) == 2
    assert client.put(endpoint, json={**body, "confirm_shared": True}).status_code == 409
    copy = client.post(endpoint + "/copy", json={"name": "Independent", "expected_version": updated["version"]}).json()
    assert copy["id"] != preset["id"] and copy["revision_id"] != updated["revision_id"]
    second = client.put(f"/api/characters/{second['id']}/voice", json={"expected_version": second["version"], "preset_id": copy["id"]}).json()
    replacement, _ = upload(client, camp, seconds=11)
    copy = client.put(f"/api/voice-presets/{copy['id']}", json=save_body(copy, asset_id=replacement["id"])).json()
    assert app.state.voice_store.get(preset["id"])["asset_id"] == asset["id"]
    assert app.state.voice_store.get(other["id"])["asset_id"] == asset["id"]
    assert client.get(f"/api/characters/{second['id']}").json()["voice_preset_id"] == copy["id"]
    restored = client.post(endpoint + f"/revisions/{preset['revision_id']}/restore", json={"expected_version": updated["version"], "confirm_shared": True}).json()
    assert restored["revision"] == 3 and restored["settings"]["temperature"] == preset["settings"]["temperature"]
    assert len(client.get(endpoint + "/revisions").json()) == 3
    with app.state.library.db.connect() as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE voice_revisions SET reason='changed' WHERE id=?", (preset["revision_id"],))
    duplicate = client.post(f"/api/characters/{first['id']}/duplicate", json={"expected_version": first["version"], "name": "Twin"}).json()
    assert duplicate["voice_preset_id"] != first["voice_preset_id"]
    assert duplicate["voice_revision_id"] != restored["revision_id"]


def test_assignments_conflicts_cross_campaign_and_archived(context):
    client, _, camp, _ = context
    asset, _ = upload(client, camp)
    char, preset = npc(client, camp, asset)
    assert client.put(f"/api/characters/{char['id']}/voice", json={"expected_version": 1, "preset_id": None}).status_code == 409
    other = client.post("/api/campaigns", json={"name": "Other"}).json()
    foreign, _ = upload(client, other)
    assert client.post(f"/api/campaigns/{camp['id']}/voice-presets", json={"name": "Wrong", "asset_id": foreign["id"]}).status_code == 422
    foreign_char, _ = npc(client, other, foreign)
    assert client.put(f"/api/characters/{foreign_char['id']}/voice", json={"expected_version": foreign_char["version"], "preset_id": preset["id"]}).status_code == 422
    archived = client.put(f"/api/characters/{char['id']}/archive", json={"expected_version": char["version"], "archived": True}).json()
    assert client.put(f"/api/characters/{char['id']}/voice", json={"expected_version": archived["version"], "preset_id": None}).status_code == 409
    assert client.post(f"/api/characters/{char['id']}/voice-preview", json=preview_body(archived, preset)).status_code == 409


def test_supported_settings_and_literal_pronunciation_rules():
    settings = VoiceSettings(pronunciations=[{"written": "Phandalin", "spoken": "Fan-duh-lin"}, {"written": "Fan-duh-lin", "spoken": "elsewhere"}, {"written": "Élan", "spoken": "Ay-lan"}])
    assert pronunciations("PHANDALIN, Phandaliner, Élan.", settings) == "Fan-duh-lin, Phandaliner, Ay-lan."
    with pytest.raises(ValidationError): VoiceSettings(cfg_weight=.5)
    with pytest.raises(ValidationError): VoiceSettings(top_k=0)
    with pytest.raises(ValidationError): VoiceSettings(pronunciations=[{"written": "A", "spoken": "B"}, {"written": "a", "spoken": "C"}])
    with pytest.raises(ValidationError): settings.volume = .2


def test_snapshot_survives_preset_edit_and_job_recovery(context):
    client, app, camp, _ = context
    asset, _ = upload(client, camp)
    char, preset = npc(client, camp, asset)
    snapshot = app.state.voice_store.snapshot(char["id"], char["version"], preset["revision_id"])
    app.state.voice_store.insert_job(snapshot)
    client.put(f"/api/voice-presets/{preset['id']}", json=save_body(preset, settings={**preset["settings"], "temperature": .4}))
    assert snapshot.settings.temperature == .8
    job = client.get(f"/api/speech/jobs/{snapshot.job_id}").json()
    assert job["snapshot"]["voice_revision_id"] == preset["revision_id"] and "reference_path" not in job["snapshot"]
    assert client.post(f"/api/characters/{char['id']}/voice-preview", json=preview_body(char, preset)).status_code == 409
    app.state.voice_store.recover_jobs()
    assert app.state.voice_store.job(str(snapshot.job_id))["state"] == "failed"
    app.state.voice_store.update_job(str(snapshot.job_id), "completed")
    assert app.state.voice_store.job(str(snapshot.job_id))["state"] == "failed"


def test_fake_preview_artifact_and_no_idle_load(context):
    client, app, camp, engine = context
    asset, _ = upload(client, camp)
    char, preset = npc(client, camp, asset)
    assert client.get("/api/speech/status").json()["state"] == "unavailable"
    assert engine.snapshots == []
    result = client.post(f"/api/characters/{char['id']}/voice-preview", json=preview_body(char, preset))
    assert result.status_code == 202
    job_id = result.json()["id"]
    # Wait using the application's event loop, not a busy wall-clock poll.
    client.portal.call(app.state.speech.queue.join)
    job = client.get(f"/api/speech/jobs/{job_id}").json()
    assert job["state"] == "completed" and job["audio_url"]
    assert client.get(job["audio_url"]).headers["content-type"] == "audio/wav"
    assert client.post("/api/speech/release").json()["state"] == "unavailable"
    assert not client.get("/api/readiness").json()["conversation_enabled"]


def test_queue_serialization_cancellation_backpressure_and_failure(context):
    client, app, camp, _ = context
    asset, _ = upload(client, camp)
    char, preset = npc(client, camp, asset)

    async def scenario():
        engine = FakeEngine(app.state.settings.data_dir)
        engine.gate = asyncio.Event()
        service = SpeechService(app.state.voice_store, Settings(data_dir=app.state.settings.data_dir, speech_queue_limit=1), engine)
        await service.start()
        request = PreviewRequest(**preview_body(char, preset))
        try:
            first = await service.submit(char["id"], request)
            for _ in range(100):
                if engine.active: break
                await asyncio.sleep(.005)
            second = await service.submit(char["id"], request)
            with pytest.raises(LibraryError) as full: await service.submit(char["id"], request)
            assert full.value.status == 429
            with pytest.raises(LibraryError): await service.release()
            await service.cancel(second["id"])
            assert service.queue.qsize() == 0
            third = await service.submit(char["id"], request)
            await service.cancel(first["id"])
            assert len(engine.snapshots) == 1 and engine.active == 1
            engine.gate.set()
            await asyncio.wait_for(service.queue.join(), 5)
            assert engine.maximum == 1 and len(engine.snapshots) == 2
            assert service.store.job(first["id"])["state"] == "cancelled"
            assert service.store.job(second["id"])["state"] == "cancelled"
            assert service.store.job(third["id"])["state"] == "completed"
            assert not (engine.root / "assets/generated-audio" / f"{first['id']}.wav").exists()
            engine.error = "Cached weights missing. Prepare the local runtime."
            failed = await service.submit(char["id"], request)
            await asyncio.wait_for(service.queue.join(), 5)
            assert "Cached weights missing" in service.store.job(failed["id"])["error"]
            await service.release()
        finally: await service.close()
    asyncio.run(scenario())


def test_missing_runtime_and_invalid_configuration(tmp_path):
    engine = ProcessSpeechEngine(Settings(data_dir=tmp_path, speech_python=tmp_path / "missing.exe"))
    with pytest.raises(RuntimeError, match="setup-speech"):
        asyncio.run(engine.prepare())
    assert engine.state == "failed"
    with pytest.raises(ValueError): Settings(speech_cache_entries=999)


def test_pending_jobs_recovered_on_restart(context):
    client, app, camp, _ = context
    asset, _ = upload(client, camp)
    char, preset = npc(client, camp, asset)
    snapshot = app.state.voice_store.snapshot(char["id"], char["version"], preset["revision_id"])
    app.state.voice_store.insert_job(snapshot)
    # Recovery is also run by the application's startup lifespan.
    app.state.voice_store.recover_jobs()
    job = app.state.voice_store.job(str(snapshot.job_id))
    assert job["state"] == "failed" and "restarted" in job["error"]


def test_upgrade_from_populated_library_preserves_all_profile_data(tmp_path):
    from rpg_platform.library import SQLiteLibrary
    db = Database(tmp_path / "platform.sqlite3")
    db.migrate(MIGRATIONS[:3])
    # Populate schema 3 using the unchanged public write shapes. Character detail
    # in the new repository also reads voices, so inspect legacy rows directly.
    ids = [str(uuid4()) for _ in range(3)]
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES (?,'Legacy','then','then')", (ids[0],))
        conn.execute("INSERT INTO characters(id,campaign_id,name,draft_profile,active_profile_id,created_at,updated_at) VALUES (?,?,'Gundren','Draft intentions',?,'then','then')", (ids[1],ids[0],ids[2]))
        conn.execute("INSERT INTO profile_revisions(id,character_id,revision,text,created_at,reason) VALUES (?,?,1,'Published intentions','then','Initial')", (ids[2],ids[1]))
        conn.execute("COMMIT")
    assert db.migrate() == len(MIGRATIONS)
    row = SQLiteLibrary(db).get(ids[1])
    assert row["draft_profile"] == "Draft intentions" and row["published_profile"] == "Published intentions"
    assert row["voice_preset_id"] is None and row["version"] == 1
    with db.connect() as conn: assert list(conn.execute("PRAGMA foreign_key_check")) == []
