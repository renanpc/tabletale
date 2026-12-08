import asyncio
import sqlite3
from pathlib import Path
import pytest

from test_conversations import ctx, activate, assign_voice, submit, drain, uid
from test_conversation_delete import suspend
from test_knowledge import entry
from test_speakers import speakers, enroll
from test_table import checked


def preview(ctx):
    return checked(ctx[0].get(f"/api/campaigns/{ctx[2][0]['campaign_id']}/deletion-preview"))


def remove(ctx, impact=None, **changes):
    impact=impact or preview(ctx)
    body={k:impact[k] for k in ('expected_version','expected_etag')}
    body.update({'confirm_name':impact['name'],**changes})
    return ctx[0].request('DELETE',f"/api/campaigns/{ctx[2][0]['campaign_id']}",json=body)


def test_delete_all_campaign_contents_and_shared_files_but_keep_other_campaign(speakers):
    ctx,s,player,session=speakers;client,app,chars,*_=ctx
    enroll(speakers,player);voice=assign_voice(ctx);entry(ctx)
    active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    checked(client.post(f"/api/campaigns/{chars[0]['campaign_id']}/knowledge/suggest",json={'turn_id':turn['id']}))
    other=checked(client.post('/api/campaigns',json={'name':'Keep me'}))
    kept=checked(client.post(f"/api/campaigns/{other['id']}/characters",json={'name':'Other NPC'}))
    with app.state.library.transaction() as db:
        asset=dict(db.execute('SELECT * FROM voice_assets WHERE id=?',(voice['asset_id'],)).fetchone())
        clone={**asset,'id':uid(),'campaign_id':other['id']}
        db.execute('INSERT INTO voice_assets('+','.join(clone)+') VALUES ('+','.join('?' for _ in clone)+')',list(clone.values()))
    impact=preview(ctx)
    assert impact['counts']['speaker_enrollments']==3 and impact['counts']['knowledge_revisions']>=2
    result=checked(remove(ctx,impact));assert result['deleted'] and result['cleanup_pending']==0
    assert client.get(f"/api/characters/{chars[0]['id']}").status_code==404
    assert client.get(f"/api/characters/{kept['id']}").status_code==200
    with app.state.library.db.connect() as db:
        assert db.execute('SELECT active_id FROM coordinator_state').fetchone()[0] is None
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        for table in ('campaign_players','speaker_enrollments','speaker_profiles','knowledge_entries','conversation_turns','speech_jobs','activations','coordinator_events','campaign_delete_guard','campaign_file_cleanup'):
            assert db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]==0,table
    assert (app.state.settings.data_dir/asset['normalized_path']).exists()
    assert not list((app.state.settings.data_dir/'assets/generated-audio').glob('*.wav'))
    assert not list((app.state.settings.data_dir/'assets/speaker-enrollment').glob('*'))
    assert not app.state.coordinator.task.done()


def test_name_version_and_contents_must_match_preview_and_archive_does_not_block_deletion(ctx):
    impact=preview(ctx)
    assert remove(ctx,impact,confirm_name='wrong').status_code==422
    assert remove(ctx,impact,expected_version=2).status_code==409
    checked(ctx[0].post(f"/api/campaigns/{ctx[2][0]['campaign_id']}/characters",json={'name':'New NPC'}))
    assert remove(ctx,impact).status_code==409
    campaign=next(c for c in ctx[0].get('/api/campaigns').json() if c['id']==ctx[2][0]['campaign_id'])
    checked(ctx[0].put(f"/api/campaigns/{campaign['id']}",json={'expected_version':campaign['version'],'name':campaign['name'],'archived':True}))
    assert remove(ctx).status_code==200
    assert ctx[0].get('/api/campaigns').json()==[]
    assert ctx[0].get(f"/api/campaigns/{campaign['id']}/deletion-preview").status_code==404


def test_processing_audio_blocks_deletion_without_removing_source(ctx):
    client,app,_,_,_,transcriber,_=ctx
    async def gate():transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
    client.portal.call(gate);active=activate(ctx)
    checked(client.post(f"/api/activations/{active['id']}/audio-turns?client_id={active['client_id']}&command_id={uid()}",content=b'pending audio'))
    client.portal.call(transcriber.started.wait);suspend(ctx,active)
    assert remove(ctx).status_code==409
    assert client.get('/api/campaigns').json()
    client.portal.call(transcriber.gate.set);drain(ctx)
    assert remove(ctx).status_code==200


def test_revision_immutability_is_preserved_outside_scoped_delete(ctx):
    assign_voice(ctx);entry(ctx)
    for table in ('profile_revisions','voice_revisions','knowledge_revisions'):
        with pytest.raises(sqlite3.IntegrityError,match='immutable'):
            with ctx[1].state.library.transaction() as db:db.execute('DELETE FROM '+table)
    assert remove(ctx).status_code==200


def test_locked_deleted_files_are_queued_and_can_be_retried(ctx,monkeypatch):
    assign_voice(ctx);root=ctx[1].state.settings.data_dir;original=Path.unlink
    def locked(path,*args,**kwargs):
        if path.is_relative_to(root/'assets/voice-references'):raise PermissionError('Locked test file')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'unlink',locked)
    result=checked(remove(ctx));assert result['cleanup_pending']>0
    monkeypatch.setattr(Path,'unlink',original)
    result=checked(ctx[0].post('/api/campaign-deletions/cleanup'));assert result['cleanup_pending']==0
    assert not list((root/'assets/voice-references').glob('*'))
