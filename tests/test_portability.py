import io
import json
import os
import sqlite3
import time
import zipfile
import pytest
from test_conversations import ctx,activate,submit,drain,assign_voice,uid
from test_knowledge import entry
from rpg_platform.portability import Portability,unpack,pack,digest
from rpg_platform.library import LibraryError,SQLiteLibrary
from rpg_platform.database import Database

def service(ctx):return Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)

def test_full_campaign_package_roundtrip_with_audio_knowledge_and_collisions(ctx,tmp_path):
    client,app,chars,_,*_=ctx;assign_voice(ctx);entry(ctx);entry(ctx,title='GM secret',text='Hidden dragon.',visibility='gm',recipients=[])
    active=activate(ctx);turn=submit(ctx,active,'Remember the wagon.');drain(ctx)
    raw=service(ctx).export(chars[0]['campaign_id']);preview=service(ctx).preview(raw);assert preview['collisions']>0 and preview['asset_count']>=2
    assert preview['counts']['knowledge_revisions']==2
    result=service(ctx).apply_import(raw,digest(raw));imported=client.get(f"/api/campaigns/{result['campaign_id']}/characters").json();assert len(imported)==3
    gundren=next(c for c in imported if c['name']=='Gundren');assert gundren['voice_revision_id'] and gundren['id']!=chars[0]['id']
    conversations=client.get(f"/api/characters/{gundren['id']}/conversations").json();history=client.get(f"/api/conversations/{conversations[0]['id']}/turns").json()
    assert history[0]['user_text']=='Remember the wagon.' and history[0]['audio_chunks']
    assert history[0]['character_id']==gundren['id'] and history[0]['audio_chunks'][0]['character_id']==gundren['id']
    assert 'amber' in json.dumps(client.get(f"/api/characters/{gundren['id']}/knowledge-context").json())
    manifest,files=unpack(raw);assert str(app.state.settings.data_dir).encode() not in files['records.json']
    # Imported history can retry and replay through the normal runtime APIs.
    restored_active=client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':gundren['id'],'conversation_id':conversations[0]['id']}).json()
    replay=client.post(f"/api/activations/{restored_active['id']}/turns/{history[0]['id']}/replay",json={'client_id':restored_active['client_id']});assert replay.status_code==200,replay.text
    assert client.get(replay.json()['audio_url']).status_code==200
    with app.state.db.connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()

def test_character_package_excludes_other_secrets_and_preserves_own(ctx):
    client,_,chars,*_=ctx;entry(ctx);entry(ctx,title='Other secret',text='Sildar secret violet',recipients=[chars[1]['id']]);entry(ctx,title='GM only',text='Secret GM sapphire',visibility='gm',recipients=[])
    raw=service(ctx).export(chars[0]['campaign_id'],chars[0]['id']);manifest,files=unpack(raw);text=files['records.json'].decode()
    assert 'amber' in text and 'Sildar secret violet' not in text and 'Secret GM sapphire' not in text
    assert manifest['counts']['characters']==1;assert service(ctx).preview(raw)['kind']=='character'

def test_online_backup_restore_new_directory_and_originals_untouched(ctx,tmp_path):
    client,app,chars,*_=ctx;assign_voice(ctx);entry(ctx);active=activate(ctx);submit(ctx,active);drain(ctx)
    raw=service(ctx).backup();dest=tmp_path/'restored';result=Portability.restore(raw,dest);assert result['restored_to']==str(dest)
    db=Database(dest/'platform.sqlite3');db.health()
    with db.connect() as conn:assert conn.execute('SELECT count(*) FROM characters').fetchone()[0]==3
    assert list((dest/'assets/voice-references').glob('*.wav'))
    with pytest.raises(LibraryError,match='new directory'):Portability.restore(raw,dest)
    assert app.state.library.get(chars[0]['id'])['name']=='Gundren'

def test_packages_reject_unsafe_paths_hashes_schemas_and_invalid_relationships(ctx):
    raw=service(ctx).export(ctx[2][0]['campaign_id']);manifest,files=unpack(raw)
    bad=io.BytesIO()
    with zipfile.ZipFile(bad,'w') as archive:archive.writestr('../escape','bad');archive.writestr('manifest.json','{}')
    with pytest.raises(LibraryError,match='path'):service(ctx).preview(bad.getvalue())
    with pytest.raises(LibraryError,match='Invalid'):service(ctx).preview(b'broken')
    bad=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as source,zipfile.ZipFile(bad,'w') as dest:
        for name in source.namelist():dest.writestr(name,b'changed' if name=='records.json' else source.read(name))
    with pytest.raises(LibraryError,match='hash'):service(ctx).preview(bad.getvalue())
    records=json.loads(files['records.json']);records['characters'][0]['campaign_id']=uid();files['records.json']=json.dumps(records).encode()
    with pytest.raises(LibraryError,match='relationship'):service(ctx).preview(pack({'kind':'campaign','name':'Broken'},files))
    with pytest.raises(LibraryError,match='changed'):service(ctx).apply_import(raw,'0'*64)

def test_corrupt_backup_database_reports_recovery_and_cleans_only_staging(tmp_path):
    raw=pack({'kind':'backup','name':'Invalid backup'},{'platform.sqlite3':b'not a SQLite database'})
    destination=tmp_path/'new-library';protected=tmp_path/'keep.txt';protected.write_text('Retain this')
    with pytest.raises(LibraryError,match='invalid or incompatible'):Portability.restore(raw,destination)
    assert not destination.exists() and protected.read_text()=='Retain this'
    assert not list(tmp_path.glob('rpg-restore-*'))

def test_import_preview_endpoint_and_idempotent_apply(ctx):
    client,_,chars,*_=ctx;export=client.post(f"/api/campaigns/{chars[0]['campaign_id']}/export").json();raw=client.get(export['download_url']).content
    preview=client.post('/api/imports/preview',content=raw);assert preview.status_code==200,preview.text;value=preview.json()
    applied=client.post(f"/api/imports/{value['id']}/apply",json={'expected_sha256':value['sha256']});assert applied.status_code==200,applied.text
    assert client.post(f"/api/imports/{value['id']}/apply",json={'expected_sha256':value['sha256']}).json()==applied.json()
    assert len(client.get('/api/campaigns').json())==2

def test_safe_retention_preview_change_detection_and_active_work_guard(ctx):
    client,app,chars,*_=ctx;root=app.state.settings.data_dir;folder=root/'assets/generated-audio';folder.mkdir(exist_ok=True,parents=True)
    expired=folder/'old.wav';expired.write_bytes(b'old derivative');os.utime(expired,(time.time()-40*86400,)*2)
    protected=root/'assets/voice-references/source.wav';protected.parent.mkdir(exist_ok=True,parents=True);protected.write_bytes(b'source')
    preview=client.get('/api/retention/preview?days=30').json();assert preview['reclaimable_bytes']==len(b'old derivative')
    active=activate(ctx);assert client.post('/api/retention/cleanup',json={'token':preview['token'],'days':30}).status_code==409
    assert client.post(f"/api/activations/{active['id']}/deactivate",json={'client_id':active['client_id']}).status_code==200
    expired.write_bytes(b'changed derivative');os.utime(expired,(time.time()-40*86400,)*2)
    assert client.post('/api/retention/cleanup',json={'token':preview['token'],'days':30}).status_code==409
    preview=client.get('/api/retention/preview?days=30').json()
    result=client.post('/api/retention/cleanup',json={'token':preview['token'],'days':30});assert result.status_code==200,result.text
    assert not expired.exists() and protected.exists()

def test_online_backup_during_generation_and_concurrent_knowledge_writes(ctx,tmp_path):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from rpg_platform.knowledge import KnowledgeStore
    client,app,chars,_,language,*_=ctx;item=entry(ctx);store=KnowledgeStore(app.state.library)
    async def gate():language.gate=asyncio.Event();language.started=asyncio.Event()
    client.portal.call(gate);active=activate(ctx);turn=submit(ctx,active,'Evidence retained while a reply is running.');client.portal.call(language.started.wait)
    begun,done=Event(),Event();writes=[]
    def writer():
        current=item
        while not done.is_set():
            values={k:current[k] for k in ('title','text','kind','classification','visibility','recipients','status','position','provenance')};values.update(expected_version=current['version'],change_note='Concurrent GM correction')
            current=store.update(current['id'],values);writes.append(current['revision']);begun.set();time.sleep(.01)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(writer);assert begun.wait(3)
        try:raw=service(ctx).backup()
        finally:done.set();future.result(timeout=5)
    assert writes
    dest=tmp_path/'online-restore';Portability.restore(raw,dest)
    with Database(dest/'platform.sqlite3').connect() as db:
        row=db.execute('SELECT user_text,state FROM conversation_turns WHERE id=?',(turn['id'],)).fetchone();assert row['user_text']=='Evidence retained while a reply is running.' and row['state']=='generating'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute('SELECT count(*) FROM knowledge_entries e JOIN knowledge_revisions r ON r.id=e.active_revision_id').fetchone()[0]==1
    client.portal.call(language.gate.set);drain(ctx);assert app.state.conversations.turn(turn['id'])['state']=='completed'
