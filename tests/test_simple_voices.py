import json
import sqlite3
import pytest
from test_conversations import ctx,assign_voice,activate,submit,drain,uid
from test_languages import change_language
from test_table import checked
from rpg_platform.database import Database,MIGRATIONS
from rpg_platform.library import SQLiteLibrary
from rpg_platform.portability import Portability,digest


def form(char,**values):
    return {'expected_character_version':char['version'],'expected_voice_revision_id':char['voice_revision_id'],'source':'builtin','builtin_voice':'pm_santa',**values}


def test_preview_is_unassigned_and_reference_free_save_is_atomic_and_portable(ctx):
    client,app,chars,*_=ctx;char=change_language(client,chars[0],'pt-BR').json()
    choices=checked(client.get(f"/api/characters/{char['id']}/voice-settings"))
    assert choices['language']=='pt-BR' and choices['asset'] is None and choices['source']=='builtin'
    body=form(char,builtin_voice='pm_alex')
    job=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json=body))
    client.portal.call(app.state.speech.queue.join)
    assert checked(client.get(f"/api/speech/jobs/{job['id']}"))['state']=='completed'
    assert client.get(f"/api/characters/{char['id']}").json()['voice_revision_id'] is None
    with app.state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM voice_presets').fetchone()[0]==0
        assert db.execute('SELECT voice_revision_id FROM speech_jobs').fetchone()[0] is None
    char=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=body));chars[0]=char
    snap=app.state.voice_store.snapshot(char['id'],char['version'],char['voice_revision_id'])
    assert snap.reference_path is None and snap.asset_id is None and snap.settings.builtin_voice=='pm_alex'
    active=activate(ctx);submit(ctx,active);drain(ctx)
    assert ctx[-1].calls[-1].settings.builtin_voice=='pm_alex'
    package=Portability(app.state.library,app.state.settings.data_dir);raw=package.export(char['campaign_id'],include_audio=True)
    result=package.apply_import(raw,digest(raw));imported=client.get(f"/api/campaigns/{result['campaign_id']}/characters").json()
    copy=next(c for c in imported if c['name']==char['name'])
    copied=app.state.voice_store.snapshot(copy['id'],copy['version'],copy['voice_revision_id'])
    assert copied.reference_path is None and copied.settings.builtin_voice=='pm_alex'


def test_simple_save_forks_shared_voice_and_preserves_its_reference(ctx):
    client,app,chars,*_=ctx;assign_voice(ctx);char=change_language(client,chars[0],'pt-BR').json()
    other=checked(client.put(f"/api/characters/{chars[1]['id']}/voice",json={'expected_version':chars[1]['version'],'preset_id':char['voice_preset_id']}))
    before=app.state.voice_store.get(char['voice_preset_id'])
    saved=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=form(char)))
    assert saved['voice_preset_id']!=char['voice_preset_id']
    assert client.get(f"/api/characters/{other['id']}").json()['voice_revision_id']==before['revision_id']
    own=app.state.voice_store.get(saved['voice_preset_id']);assert own['asset_id']==before['asset_id']
    recorded=checked(client.put(f"/api/characters/{saved['id']}/voice-settings",json=form(saved,source='recording',asset_id=own['asset_id'])))
    assert app.state.voice_store.snapshot(recorded['id'],recorded['version'],recorded['voice_revision_id']).settings.engine=='chatterbox'


def test_simple_voice_validates_campaign_asset_language_and_concurrent_revision(ctx):
    client,app,chars,*_=ctx;char=change_language(client,chars[0],'pt-BR').json()
    url=f"/api/characters/{char['id']}/voice-settings"
    assert client.put(url,json=form(char,source='recording')).status_code==422
    assert client.put(url,json=form(char,builtin_voice='am_michael')).status_code==422
    saved=checked(client.put(url,json=form(char)))
    assert client.put(url,json=form(char,builtin_voice='pf_dora')).status_code==409
    assert client.post(f"/api/characters/{char['id']}/voice-draft-preview",json=form(char)).status_code==409
    # Changing campaign language updates compatible voice options, never an NPC override.
    saved=change_language(client,saved,'en').json();setup=checked(client.get(url))
    assert setup['language']=='en' and setup['builtin_voice']=='am_michael'
    assert all(v['id'].startswith(('am_','af_')) for v in setup['voices'])
    assert app.state.voice_store.snapshot(saved['id'],saved['version'],saved['voice_revision_id']).language=='en'


def test_schema23_upgrade_preserves_old_voice_rows_and_selects_existing_campaign_language(tmp_path):
    database=Database(tmp_path/'legacy.sqlite3');database.migrate(MIGRATIONS[:23]);repo=SQLiteLibrary(database)
    with repo.transaction() as db:
        db.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES ('campaign','Old campaign','2026-01-01','2026-01-01')")
        repo._insert(db,'campaign','Existing NPC','Existing personality',overrides={'language':'pt-BR'})
        before={r['name']:[tuple(row) for row in db.execute('SELECT * FROM "'+r['name']+'"')] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
    database.migrate()
    with database.connect() as db:
        assert db.execute('SELECT language FROM campaigns').fetchone()[0]=='pt-BR'
        for table,rows in before.items():
            if table=='schema_migrations':continue
            current=[tuple(r) for r in db.execute('SELECT * FROM "'+table+'"')]
            if table=='campaigns':current=[r[:-1] for r in current]
            if table=='characters':
                assert all(r[-1]==1 for r in current)
                current=[r[:-1] for r in current]
            assert current==rows,table
        assert not list(db.execute('PRAGMA foreign_key_check')) and db.execute('PRAGMA foreign_keys').fetchone()[0]==1
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE profile_revisions SET text='Changed'")
