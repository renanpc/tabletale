from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.database import MIGRATIONS


def factory(tmp_path):
    return create_app(Settings(data_dir=tmp_path / "data", frontend_dir=tmp_path / "frontend"), transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"models": []})))


def test_boot_migrate_api_and_character_library(tmp_path):
    app = factory(tmp_path)
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["database"]["schema_version"] == len(MIGRATIONS)
        assert health.headers["X-Request-ID"]
        assert client.get("/api/foundation").json()["features"]["character_crud"] is True
        assert "TurnContext" in client.get("/api/contracts").json()["contracts"]
        assert client.post("/api/readiness/refresh").status_code == 202
        assert client.get("/api/readiness").json()["conversation_enabled"] is False
        assert client.get("/").status_code == 503
        assert client.get("/api/nonexistent").status_code == 404
    assert (tmp_path / "data/logs/platform.log").exists()
    assert "request_id=" in (tmp_path / "data/logs/platform.log").read_text()
    with TestClient(factory(tmp_path)) as client:
        assert client.get("/api/health").json()["database"]["schema_version"] == len(MIGRATIONS)


def test_failed_database_is_explicit_and_does_not_crash_health(tmp_path):
    with patch("rpg_platform.database.Database.migrate", side_effect=RuntimeError("broken")):
        with TestClient(factory(tmp_path)) as client:
            health = client.get("/api/health")
            assert health.status_code == 503
            assert health.json()["database"]["state"] == "failed"


def test_frontend_is_served_when_built(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>RPG Platform</h1>")
    with TestClient(factory(tmp_path)) as client:
        assert client.get("/").text == "<h1>RPG Platform</h1>"


def test_environment_relative_data_and_loopback_validation(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setenv("RPG_DATA_DIR", "portable-data")
    monkeypatch.setenv("RPG_PORT", "3010")
    settings = Settings.load(tmp_path)
    assert settings.data_dir == tmp_path / "portable-data"
    assert settings.port == 3010
    with pytest.raises(ValueError, match="loopback"):
        Settings(host="0.0.0.0")
    with pytest.raises(ValueError, match="this computer"):
        Settings(lm_studio_url="https://remote.example")
