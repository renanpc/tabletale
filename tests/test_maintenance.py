from dataclasses import replace
import json
from pathlib import Path
from unittest.mock import patch
import httpx
import pytest
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.database import Database,MIGRATIONS
from rpg_platform.maintenance import settings_values,save_settings,settings_etag
from rpg_platform.library import LibraryError
from rpg_platform.portability import Portability,unpack
from test_conversations import ctx,activate,submit,drain

def test_runtime_settings_validation_conflict_and_restart_loading(tmp_path):
    settings=Settings(data_dir=tmp_path/'data',settings_path=tmp_path/'settings.toml');values=settings_values(settings);values.update(port=3109,lm_studio_model='my/local-model',retention_days=45)
    result=save_settings(settings,values,'new');loaded=Settings.load(tmp_path)
    assert loaded.port==3109 and loaded.lm_studio_model=='my/local-model' and loaded.retention_days==45
    assert settings.port==3002 and result['restart_required']
    with pytest.raises(LibraryError,match='changed'):save_settings(settings,values,'new')
    with pytest.raises(LibraryError,match='this computer'):save_settings(settings,{**values,'lm_studio_url':'https://remote.example'},result['etag'])
    assert Settings.load(tmp_path).lm_studio_url.startswith('http://127.0.0.1')
    with pytest.raises(LibraryError):save_settings(settings,{**values,'retention_days':0},result['etag'])

def test_pre_update_backup_and_failure_recovery_preserve_database_and_assets(tmp_path):
    root=tmp_path/'legacy';database=Database(root/'platform.sqlite3');database.migrate(MIGRATIONS[:6])
    source=root/'assets/voice-originals/source.wav';source.parent.mkdir(parents=True);source.write_bytes(b'original evidence')
    with database.connect() as db:db.execute("INSERT INTO runtime_settings VALUES ('legacy','42',CURRENT_TIMESTAMP)")
    with patch.object(Database,'migrate',side_effect=RuntimeError('Simulated migration failure')):
        with TestClient(create_app(Settings(data_dir=root),transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'models':[]})))) as client:assert client.get('/api/health').status_code==503
    backups=list((root/'backups').glob(f'pre-schema-6-to-{len(MIGRATIONS)}-*.rpgbackup'));assert len(backups)==1
    restored=tmp_path/'recovered';Portability.restore(backups[0].read_bytes(),restored)
    assert (restored/'assets/voice-originals/source.wav').read_bytes()==b'original evidence'
    with Database(restored/'platform.sqlite3').connect() as db:assert db.execute("SELECT value_json FROM runtime_settings WHERE key='legacy'").fetchone()[0]=='42'
    assert database.health()['schema_version']==6

def test_diagnostics_timings_no_transcript_in_logs_and_shutdown_ownership(ctx):
    client,app,*_=ctx;active=activate(ctx);turn=submit(ctx,active,'PRIVATE TRANSCRIPT MARKER');drain(ctx)
    with patch('rpg_platform.maintenance.gpu_info',return_value={'available':False,'rows':[]}):
        result=client.get('/api/diagnostics');assert result.status_code==200,result.text
    value=result.json();assert value['disk']['database_bytes']>0 and value['playback']['turns']==1
    assert value['recent_turn_timings'][0]['timings']['first_text_seconds']>=0
    assert 'PRIVATE TRANSCRIPT MARKER' not in '\n'.join(value['recent_log'])
    assert client.post('/api/admin/shutdown').status_code==403

def test_import_atomic_receipt_survives_missing_sidecar(ctx):
    client,app,chars,*_=ctx;export=client.post(f"/api/campaigns/{chars[0]['campaign_id']}/export").json();preview=client.post('/api/imports/preview',content=client.get(export['download_url']).content).json()
    path=f"/api/imports/{preview['id']}/apply";body={'expected_sha256':preview['sha256']};first=client.post(path,json=body).json()
    (app.state.settings.data_dir/'imports'/(preview['id']+'.result.json')).unlink()
    assert client.post(path,json=body).json()==first and len(client.get('/api/campaigns').json())==2
