import base64
from concurrent.futures import ThreadPoolExecutor
import io
import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
from PIL import Image
import pytest

from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.database import Database, MIGRATIONS
from rpg_platform.library import LibraryError, SQLiteLibrary
from rpg_platform.templates import TEMPLATES


def application(path):
    return create_app(Settings(data_dir=path, frontend_dir=path / "frontend"),
                      transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"models": []})))


@pytest.fixture
def client(tmp_path):
    with TestClient(application(tmp_path)) as c:
        yield c


def campaign(client, name="Phandelver"):
    response = client.post("/api/campaigns", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def character(client, campaign_id, name="Gundren", template="gundren"):
    response = client.post(f"/api/campaigns/{campaign_id}/characters", json={"name": name, "template_id": template})
    assert response.status_code == 201, response.text
    return response.json()


def payload(c, **changes):
    fields = {key: c[key] for key in ("name", "description", "tags", "favorite", "draft_profile", "response_overrides")}
    return {**fields, "expected_version": c["version"], **changes}


def save(client, c, publish=False, **changes):
    response = client.request("POST" if publish else "PUT", f"/api/characters/{c['id']}" + ("/publish" if publish else ""), json=payload(c, **changes))
    assert response.status_code == 200, response.text
    return response.json()


def test_three_independent_characters_and_empty_start(client):
    assert client.get("/api/campaigns").json() == []
    camp = campaign(client)
    chars = [character(client, camp["id"], name, "blank") for name in ("Gundren", "Sildar", "Toblen")]
    assert len({c["id"] for c in chars}) == 3
    assert len({c["profile_revision_id"] for c in chars}) == 3
    changed = save(client, chars[0], True, draft_profile="Gundren seeks cargo escorts.")
    assert changed["revision"] == 2
    assert client.get(f"/api/characters/{chars[1]['id']}").json()["published_profile"] != changed["published_profile"]
    assert client.get("/api/readiness").json()["conversation_enabled"] is False


def test_draft_publish_restore_are_distinct_and_immutable(client):
    c = character(client, campaign(client)["id"])
    original = c["profile_revision_id"]
    draft = save(client, c, draft_profile="Changed intentions")
    assert draft["has_draft"] and draft["revision"] == 1
    assert draft["published_profile"] == c["published_profile"]
    published = save(client, draft, True)
    assert not published["has_draft"] and published["revision"] == 2
    restored = client.post(f"/api/characters/{c['id']}/revisions/{original}/restore", json={"expected_version": published["version"]}).json()
    assert restored["revision"] == 3 and restored["published_profile"] == c["published_profile"]
    history = client.get(f"/api/characters/{c['id']}/revisions").json()
    assert [r["revision"] for r in history] == [3, 2, 1]
    assert history[0]["restored_from"] == original and history[1]["text"] == "Changed intentions"


def test_stale_editor_cannot_overwrite_draft_or_revision(client):
    c = character(client, campaign(client)["id"])
    latest = save(client, c, draft_profile="Tab one")
    for route in (f"/api/characters/{c['id']}", f"/api/characters/{c['id']}/publish"):
        response = client.request("POST" if route.endswith("publish") else "PUT", route, json=payload(c, draft_profile="Stale tab two"))
        assert response.status_code == 409 and response.json()["current_version"] == latest["version"]
    assert client.get(f"/api/characters/{c['id']}").json()["draft_profile"] == "Tab one"
    assert len(client.get(f"/api/characters/{c['id']}/revisions").json()) == 1


def test_simultaneous_writers_have_exactly_one_winner(tmp_path):
    db = Database(tmp_path / "platform.sqlite3"); db.migrate()
    repo = SQLiteLibrary(db)
    camp = repo.create_campaign("Concurrent")
    c = repo.create(camp["id"], "One NPC", "blank")
    def write(text):
        try: return repo.save(c["id"], payload(c, draft_profile=text))["version"]
        except LibraryError as error: return error.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(write, ["writer one", "writer two"]))
    assert sorted(outcomes) == [2, 409]


def test_duplicate_copies_draft_independently(client):
    c = save(client, character(client, campaign(client)["id"]), draft_profile="An unpublished plan", tags=["Ally", " ally ", "Merchant"], favorite=True)
    response = client.post(f"/api/characters/{c['id']}/duplicate", json={"name": "Gundren copy", "expected_version": c["version"]})
    copy = response.json()
    assert response.status_code == 201
    assert copy["id"] != c["id"] and copy["profile_revision_id"] != c["profile_revision_id"]
    assert copy["draft_profile"] == c["draft_profile"] and copy["tags"] == ["ally", "merchant"]
    edited = save(client, copy, True, draft_profile="A different person")
    assert edited["revision"] == 2
    source = client.get(f"/api/characters/{c['id']}").json()
    assert source["draft_profile"] == "An unpublished plan" and source["revision"] == 1


def test_filters_archive_and_restore(client):
    camp = campaign(client)
    c = save(client, character(client, camp["id"]), tags=["ally", "merchant"], favorite=True)
    other = character(client, camp["id"], "Another", "blank")
    base = f"/api/campaigns/{camp['id']}/characters"
    assert [r["id"] for r in client.get(base + "?favorites=true&tag=ally&query=GUN").json()] == [c["id"]]
    archived = client.put(f"/api/characters/{c['id']}/archive", json={"expected_version": c["version"], "archived": True}).json()
    assert [r["id"] for r in client.get(base).json()] == [other["id"]]
    assert client.get(base + "?archived=archived").json()[0]["id"] == c["id"]
    response = client.put(f"/api/characters/{c['id']}/archive", json={"expected_version": archived["version"], "archived": False})
    assert response.status_code == 200 and len(client.get(base).json()) == 2


def test_campaign_archive_retains_characters_and_blocks_edits(client):
    camp = campaign(client)
    c = character(client, camp["id"])
    body = {"name": camp["name"], "description": "", "archived": True, "expected_version": camp["version"]}
    archived = client.put(f"/api/campaigns/{camp['id']}", json=body).json()
    assert client.get(f"/api/campaigns/{camp['id']}/characters").json()[0]["id"] == c["id"]
    assert client.put(f"/api/characters/{c['id']}", json=payload(c, name="No")).status_code == 409
    assert client.post(f"/api/campaigns/{camp['id']}/characters", json={"name": "No"}).status_code == 409
    body.update(archived=False, expected_version=archived["version"])
    assert client.put(f"/api/campaigns/{camp['id']}", json=body).status_code == 200
    assert client.put(f"/api/campaigns/{camp['id']}", json=body).status_code == 409


def test_defaults_inherit_and_override_with_conflict_check(client):
    camp = campaign(client)
    c = character(client, camp["id"])
    current = client.get("/api/settings/response-defaults").json()
    changed = {"expected_version": current["version"], "preferences": {"max_words": 100, "max_sentences": 5, "temperature": .3}}
    assert client.put("/api/settings/response-defaults", json=changed).status_code == 200
    assert client.put("/api/settings/response-defaults", json=changed).status_code == 409
    inherited = client.get(f"/api/characters/{c['id']}").json()
    assert inherited["effective_preferences"]["max_words"] == 100
    overridden = save(client, inherited, response_overrides={"max_words": 20, "max_sentences": None})
    assert overridden["effective_preferences"] == {"max_words": 20, "max_sentences": 5, "temperature": .3, "language": "en"}
    cleared = save(client, overridden, response_overrides={"max_words": None})
    assert cleared["effective_preferences"]["max_words"] == 100


def test_foreign_revision_rejected_and_empty_draft_allowed(client):
    camp = campaign(client); c = character(client, camp["id"]); other = character(client, camp["id"], "Other")
    route = f"/api/characters/{c['id']}/revisions/{other['profile_revision_id']}/restore"
    assert client.post(route, json={"expected_version": c["version"]}).status_code == 404
    empty = save(client, c, draft_profile="")
    assert empty["has_draft"]
    assert client.post(f"/api/characters/{c['id']}/publish", json=payload(empty)).status_code == 422


def test_template_updates_do_not_overwrite_saved_data(client, monkeypatch):
    c = character(client, campaign(client)["id"])
    saved = save(client, c, True, draft_profile="My own Gundren.")
    monkeypatch.setitem(TEMPLATES, "gundren", {**TEMPLATES["gundren"], "version": 2, "profile": "Future bundle"})
    current = client.get(f"/api/characters/{c['id']}").json()
    assert current["published_profile"] == saved["published_profile"]
    assert current["template_version"] == 1


def test_upgrade_from_foundation_and_restart_preserves_drafts(tmp_path):
    db = Database(tmp_path / "platform.sqlite3")
    db.migrate(MIGRATIONS[:2])
    with db.connect() as conn: conn.execute("INSERT INTO runtime_settings(key,value_json) VALUES ('legacy','true')")
    with TestClient(application(tmp_path)) as client:
        camp = campaign(client)
        c = save(client, character(client, camp["id"]), draft_profile="Remember this working draft.")
    with TestClient(application(tmp_path)) as client:
        read = client.get(f"/api/characters/{c['id']}").json()
        assert read["draft_profile"] == c["draft_profile"] and read["published_profile"] != c["draft_profile"]
        assert client.get("/api/campaigns").json()[0]["id"] == camp["id"]
        assert client.get("/api/health").json()["database"]["schema_version"] == len(MIGRATIONS)
    with db.connect() as conn:
        assert conn.execute("SELECT value_json FROM runtime_settings WHERE key='legacy'").fetchone()[0] == "true"
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE profile_revisions SET text='mutated' WHERE character_id=?", (c["id"],))


def test_portraits_validated_persisted_and_independent(client):
    camp = campaign(client); c = character(client, camp["id"])
    output = io.BytesIO(); Image.new("RGB", (800, 600), "green").save(output, "JPEG")
    response = client.put(f"/api/characters/{c['id']}/portrait", json={"expected_version": c["version"], "data_base64": base64.b64encode(output.getvalue()).decode()})
    assert response.status_code == 200, response.text
    c = response.json()
    image = client.get(c["portrait_url"])
    assert image.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(image.content)).size == (512, 384)
    copy = client.post(f"/api/characters/{c['id']}/duplicate", json={"name": "Copy", "expected_version": c["version"]}).json()
    removed = client.request("DELETE", f"/api/characters/{c['id']}/portrait", json={"expected_version": c["version"]})
    assert removed.json()["portrait_url"] is None
    assert client.get(copy["portrait_url"]).status_code == 200
    assert client.put(f"/api/characters/{copy['id']}/portrait", json={"expected_version": copy["version"], "data_base64": "NOT IMAGE"}).status_code == 422


@pytest.mark.parametrize("body", [{"name": "  "}, {"name": "x" * 121}, {"name": "Valid", "unexpected": 1}])
def test_campaign_input_validation(client, body):
    assert client.post("/api/campaigns", json=body).status_code == 422


def test_unknown_entities_and_templates(client):
    assert client.get(f"/api/characters/{uuid4()}").status_code == 404
    camp = campaign(client)
    assert client.post(f"/api/campaigns/{camp['id']}/characters", json={"name": "X", "template_id": "missing"}).status_code == 422
    assert client.get("/api/templates").json()[1]["sources"]


def test_library_reports_database_failure(tmp_path):
    from unittest.mock import patch
    with patch("rpg_platform.database.Database.migrate", side_effect=RuntimeError("broken")):
        with TestClient(application(tmp_path)) as client:
            assert client.get("/api/campaigns").status_code == 503

