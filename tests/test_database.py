import sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest
from rpg_platform.database import Database, Migration, MIGRATIONS


def test_fresh_migrations_restart_and_foreign_keys(tmp_path):
    db = Database(tmp_path / "platform.sqlite3")
    assert db.migrate() == len(MIGRATIONS)
    with db.connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        conn.execute("INSERT INTO runtime_settings(key,value_json) VALUES ('test','42')")
    restarted = Database(db.path)
    assert restarted.migrate() == len(MIGRATIONS)
    assert restarted.health()["journal_mode"] == "delete"
    with restarted.connect() as conn:
        assert conn.execute("SELECT value_json FROM runtime_settings WHERE key='test'").fetchone()[0] == "42"
        assert conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == len(MIGRATIONS)


def test_failed_upgrade_rolls_back_schema_and_version(tmp_path):
    db = Database(tmp_path / "db.sqlite3")
    db.migrate()
    bad = Migration(len(MIGRATIONS) + 1, "broken", ("CREATE TABLE should_rollback (id TEXT)", "INVALID SQL"))
    with pytest.raises(sqlite3.OperationalError):
        db.migrate((*MIGRATIONS, bad))
    assert db.health()["schema_version"] == len(MIGRATIONS)
    with db.connect() as conn:
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name='should_rollback'").fetchall()


def test_edited_migration_and_downgrade_are_rejected(tmp_path):
    db = Database(tmp_path / "db.sqlite3")
    db.migrate()
    with pytest.raises(RuntimeError, match="changed"):
        db.migrate((Migration(1, "modified", ("SELECT 1",)), *MIGRATIONS[1:]))
    with pytest.raises(RuntimeError, match="newer"):
        db.migrate(MIGRATIONS[:1])


def test_simultaneous_initialization_is_serialized(tmp_path):
    path = tmp_path / "db.sqlite3"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: Database(path).migrate(), range(2))) == [len(MIGRATIONS)] * 2
    assert Database(path).health()["schema_version"] == len(MIGRATIONS)
