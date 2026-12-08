import asyncio
import json

from rpg_platform.library import identifier, timestamp
from test_conversations import ctx, activate, assign_voice, submit, drain, uid


def remove(ctx, index=0, version=1):
    return ctx[0].request('DELETE', f"/api/conversations/{ctx[3][index]['id']}", json={'expected_version': version})


def suspend(ctx, active):
    response = ctx[0].post(f"/api/activations/{active['id']}/deactivate", json={'client_id': active['client_id']})
    assert response.status_code == 200


def test_delete_removes_history_attempts_recordings_jobs_and_audio_only_for_selected_chat(ctx):
    client, app, chars, conversations, *_ = ctx
    assign_voice(ctx)
    active = activate(ctx)
    turn = client.post(
        f"/api/activations/{active['id']}/audio-turns?client_id={active['client_id']}&command_id={uid()}",
        content=b'complete utterance',
    ).json()
    drain(ctx)
    assert client.post(f"/api/activations/{active['id']}/interrupt", json={'client_id': active['client_id'], 'command_id': uid()}).status_code == 200
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry", json={
        'client_id': active['client_id'], 'command_id': uid(), 'expected_attempt': 1,
    }).status_code == 202
    drain(ctx)
    capture = client.post(f"/api/activations/{active['id']}/recordings?client_id={active['client_id']}&command_id={uid()}", content=b'unsent recording').json()

    async def finish_recordings():
        await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
    client.portal.call(finish_recordings)
    with app.state.library.transaction() as db:
        db.execute('INSERT INTO conversation_summaries VALUES (?,?,?,?,?)', (identifier(), conversations[0]['id'], json.dumps([turn['id']]), 'Old recap', timestamp()))
        files = [r[0] for r in db.execute('SELECT artifact_path FROM speech_jobs WHERE artifact_path IS NOT NULL')]
        files += [r[0] for r in db.execute('SELECT input_path FROM conversation_turns WHERE input_path IS NOT NULL UNION SELECT input_path FROM recordings')]
        assert db.execute('SELECT count(*) FROM turn_attempts').fetchone()[0] > 0
    assert files and all((app.state.settings.data_dir / p).is_file() for p in files)
    kept = activate(ctx, 1)
    submit(ctx, kept, 'Keep this other conversation.'); drain(ctx)
    character_before = client.get(f"/api/characters/{chars[0]['id']}").json()
    other_history = client.get(f"/api/conversations/{conversations[1]['id']}/turns").json()
    result = remove(ctx)
    assert result.status_code == 200, result.text
    assert result.json() == {'deleted': True, 'deleted_files': len(set(files)), 'cleanup_pending': 0}
    assert all(not (app.state.settings.data_dir / p).exists() for p in files)
    assert client.get(f"/api/characters/{chars[0]['id']}/conversations").json() == []
    assert client.get(f"/api/conversations/{conversations[0]['id']}/turns").status_code == 404
    assert client.get(f"/api/turns/{turn['id']}/attempts").status_code == 404
    assert client.get(f"/api/conversations/{conversations[1]['id']}/turns").json() == other_history
    assert client.get(f"/api/characters/{chars[0]['id']}").json() == character_before
    assert app.state.conversations.is_current(kept['id'])
    with app.state.db.connect() as db:
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        for table in ('turn_audio_chunks', 'turn_attempts', 'turn_retries', 'conversation_summaries', 'recordings', 'interruption_commands', 'speech_jobs'):
            assert db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM coordinator_events WHERE conversation_id=?', (conversations[0]['id'],)).fetchone()[0] == 0
    assert remove(ctx).status_code == 404


def test_delete_requires_valid_version_and_inactive_conversation_and_supports_archived_chats(ctx):
    client, app, _, conversations, *_ = ctx
    active = activate(ctx)
    assert remove(ctx).status_code == 409
    suspend(ctx, active)
    assert remove(ctx, version=2).status_code == 409
    archived = client.put(f"/api/conversations/{conversations[0]['id']}", json={'title': 'Old test', 'archived': True, 'expected_version': 1})
    assert archived.status_code == 200
    assert client.request('DELETE', f"/api/conversations/{conversations[0]['id']}", json={}).status_code == 422
    assert remove(ctx, version=2).status_code == 200
    assert not app.state.coordinator.task.done()


def test_delete_waits_for_obsolete_local_transcription_before_removing_input(ctx):
    client, app, _, conversations, _, transcriber, _ = ctx
    async def gate():
        transcriber.gate = asyncio.Event(); transcriber.started = asyncio.Event()
    client.portal.call(gate)
    active = activate(ctx)
    client.post(f"/api/activations/{active['id']}/audio-turns?client_id={active['client_id']}&command_id={uid()}", content=b'pending audio')
    client.portal.call(transcriber.started.wait)
    suspend(ctx, active)
    blocked = remove(ctx)
    assert blocked.status_code == 409 and 'still processing' in blocked.json()['detail']
    client.portal.call(transcriber.gate.set); drain(ctx)
    assert remove(ctx).status_code == 200
    active = activate(ctx, 1); submit(ctx, active); drain(ctx)
    assert not app.state.coordinator.task.done()


def test_delete_preserves_campaign_knowledge_evidence(ctx):
    client, _, chars, conversations, *_ = ctx
    active = activate(ctx); turn = submit(ctx, active); drain(ctx)
    evidence = client.post(f"/api/campaigns/{chars[0]['campaign_id']}/knowledge/suggest", json={'turn_id': turn['id']})
    assert evidence.status_code == 201
    suspend(ctx, active)
    result = remove(ctx)
    assert result.status_code == 409 and 'campaign knowledge' in result.json()['detail']
    assert client.get(f"/api/conversations/{conversations[0]['id']}/turns").json()[0]['id'] == turn['id']


def test_delete_keeps_shared_imported_audio_and_rolls_back_unsafe_paths(ctx):
    client, app, _, _, *_ = ctx
    active = activate(ctx)
    turn = client.post(f"/api/activations/{active['id']}/audio-turns?client_id={active['client_id']}&command_id={uid()}", content=b'shared imported audio').json()
    drain(ctx)
    other = activate(ctx, 1); kept = submit(ctx, other); drain(ctx)
    with app.state.library.transaction() as db:
        path = db.execute('SELECT input_path FROM conversation_turns WHERE id=?', (turn['id'],)).fetchone()[0]
        db.execute('UPDATE conversation_turns SET input_path=? WHERE id=?', (path, kept['id']))
    assert remove(ctx).status_code == 200
    assert (app.state.settings.data_dir / path).is_file()
    suspend(ctx, other)
    with app.state.library.transaction() as db:
        db.execute("UPDATE conversation_turns SET input_path='assets/voice-references/keep.wav' WHERE id=?", (kept['id'],))
    result = remove(ctx, 1)
    assert result.status_code == 422
    assert app.state.conversations.turn(kept['id'])['user_text']
