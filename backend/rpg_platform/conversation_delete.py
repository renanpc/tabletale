"""Remove a stopped conversation and only its unshared recording/speech files."""
from .library import LibraryError
from .portability import asset_path


def identity_impact(db,conversation_id):
    from .acquaintance import NAME_KINDS
    import json,hashlib
    rows=[dict(r) for r in db.execute('SELECT DISTINCT e.*,c.name AS npc_name FROM identity_events e JOIN conversation_turns t ON t.id=e.source_turn_id JOIN characters c ON c.id=e.npc_id WHERE t.conversation_id=? ORDER BY e.id',(conversation_id,))]
    claims=[{'event_id':r['id'],'npc_id':r['npc_id'],'npc_name':r['npc_name'],'contact_id':r['contact_id'],'name':json.loads(r['evidence_json']).get('name')} for r in rows if r['kind'] in NAME_KINDS]
    npcs={r['npc_id'] for r in rows};related=[dict(r) for r in db.execute('SELECT * FROM identity_events ORDER BY id') if r['npc_id'] in npcs]
    inputs=[dict(r) for r in db.execute('SELECT id,user_text,attribution_json FROM conversation_turns WHERE conversation_id=? ORDER BY id',(conversation_id,))]
    snapshot={'source_events':rows,'related_events':related,'inputs':inputs}
    return {'name_claims':claims,'requires_policy':bool(claims),'event_count':len(rows),'expected_etag':hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()}


def delete_conversation(store, conversation_id, expected_version,identity_policy=None,expected_identity_etag=None):
    paths = set()
    with store.library.transaction() as db:
        conversation = store._conversation(db, conversation_id)
        store.library._check(conversation, expected_version)
        if db.execute(
            "SELECT 1 FROM coordinator_state s JOIN activations a ON a.id=s.active_id WHERE a.conversation_id=?",
            (conversation_id,),
        ).fetchone():
            raise LibraryError(409, "Suspend this conversation in its active browser tab before deleting it.")
        if db.execute(
            "SELECT 1 FROM conversation_turns WHERE conversation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')",
            (conversation_id,),
        ).fetchone():
            raise LibraryError(409, "Wait for this conversation to finish processing before deleting it.")
        if db.execute(
            "SELECT 1 FROM knowledge_revisions k JOIN conversation_turns t ON t.id=k.source_turn_id WHERE t.conversation_id=?",
            (conversation_id,),
        ).fetchone():
            raise LibraryError(409, "This conversation is evidence for campaign knowledge. Archive it instead to preserve those sources.")

        impact=identity_impact(db,conversation_id)
        if impact['requires_policy'] and identity_policy not in {'keep','retcon'}:raise LibraryError(409,'This conversation is evidence for NPC name claims. Choose to keep archived receipts or withdraw those claims explicitly.')
        if impact['requires_policy'] and expected_identity_etag!=impact['expected_etag']:raise LibraryError(409,'NPC acquaintance evidence changed or was not previewed. Review the deletion impact again.')
        from .acquaintance import AcquaintanceStore,NAME_KINDS
        acquaintance=AcquaintanceStore(store.library)
        evidence=list(db.execute('SELECT e.* FROM identity_events e JOIN conversation_turns t ON t.id=e.source_turn_id WHERE t.conversation_id=?',(conversation_id,)))
        handled=set()
        for event in evidence:
            if event['kind'] not in NAME_KINDS|{'encounter','suggestion'}:continue
            contact=acquaintance.contact(db,event['contact_id']) if event['contact_id'] else {'id':None,'campaign_id':event['campaign_id'],'npc_id':event['npc_id']}
            if identity_policy=='retcon':
                acquaintance.emit(db,contact,'retcon',event['position'],event['scene_version'],{'reason':'GM withdrew acquaintance evidence when deleting its source conversation.'},key=event['id']+':source-deleted-retcon',supersedes=event['id'])
            elif event['source_revision']==acquaintance.source_revision(db,event['source_turn_id']) and (event['contact_id'],event['source_turn_id'],event['source_revision']) not in handled:
                acquaintance.emit(db,contact,'source_deleted',event['position'],event['scene_version'],{'policy':'keep','reason':'GM retained archived acquaintance receipts while deleting the source conversation.'},source=event['source_turn_id'],revision=event['source_revision'],key=event['id']+':source-deleted-keep')
                handled.add((event['contact_id'],event['source_turn_id'],event['source_revision']))
        from .identity_receipt_deletion import minimize_receipt,redact_command_receipts
        for event in evidence:minimize_receipt(db,event,identity_policy or 'keep')
        source_turns={r[0] for r in db.execute('SELECT id FROM conversation_turns WHERE conversation_id=?',(conversation_id,))}
        redact_command_receipts(db,source_turns)

        turns = "SELECT id FROM conversation_turns WHERE conversation_id=?"
        activations = "SELECT id FROM activations WHERE conversation_id=?"
        jobs = list(db.execute(
            "SELECT id,artifact_path FROM speech_jobs WHERE json_extract(snapshot_json,'$.context.conversation_id')=? "
            f"OR id IN (SELECT speech_job_id FROM conversation_turns WHERE conversation_id=?) "
            f"OR id IN (SELECT speech_job_id FROM turn_audio_chunks WHERE turn_id IN ({turns}))",
            (conversation_id, conversation_id, conversation_id),
        ))
        for row in jobs:
            if row['artifact_path']:
                paths.add(row['artifact_path'])
        for row in db.execute(
            "SELECT input_path FROM conversation_turns WHERE conversation_id=? "
            "UNION SELECT input_path FROM recordings WHERE conversation_id=? "
            f"UNION SELECT json_extract(snapshot_json,'$.input_path') FROM turn_attempts WHERE turn_id IN ({turns})",
            (conversation_id, conversation_id, conversation_id),
        ):
            if row[0]:
                paths.add(row[0])
        paths.update(r[0] for r in db.execute('SELECT normalized_path FROM recording_analyses WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?) AND normalized_path IS NOT NULL',(conversation_id,)))
        for row in db.execute('SELECT id FROM recordings WHERE conversation_id=?',(conversation_id,)):
            for path in (store.settings.data_dir/'assets/input-audio').glob(row[0]+'.*.separated.wav'):paths.add(path.relative_to(store.settings.data_dir).as_posix())
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='recording_voice_tracks'").fetchone():
            paths.update(r[0] for r in db.execute('SELECT normalized_path FROM recording_voice_tracks WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,)))
            db.execute('DELETE FROM recording_voice_tracks WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))

        db.execute('DELETE FROM recording_speakers WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='capture_replacements'").fetchone():
            db.execute('DELETE FROM capture_replacements WHERE conversation_id=?',(conversation_id,))
            db.execute('DELETE FROM capture_recovery_reservations WHERE conversation_id=?',(conversation_id,))
            db.execute('DELETE FROM capture_repair_intents WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recorder_handoffs'").fetchone():db.execute('DELETE FROM recorder_handoffs WHERE conversation_id=?',(conversation_id,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='overlap_replacements'").fetchone():db.execute('DELETE FROM overlap_replacements WHERE conversation_id=?',(conversation_id,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='input_boundary_revisions'").fetchone():db.execute('DELETE FROM input_boundary_revisions WHERE group_id IN (SELECT id FROM input_groups WHERE conversation_id=?)',(conversation_id,))
        db.execute('DELETE FROM input_corrections WHERE turn_id IN (SELECT id FROM conversation_turns WHERE conversation_id=?)',(conversation_id,))
        from .source_frames import SourceFrames
        if SourceFrames.supported(db):
            for table in ('recording_frame_acceptances','frame_review_events','recording_frame_sources'):
                db.execute('DELETE FROM '+table+' WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))
            db.execute('DELETE FROM microphone_streams WHERE conversation_id=?',(conversation_id,))
        from .reply_sources import ReplySources
        if ReplySources.supported(db):
            for table,column in (('reply_delivery_events','reply_turn_id'),('reply_source_snapshots','reply_turn_id'),('input_resolution_events','source_turn_id'),('turn_reply_controls','turn_id')):
                db.execute('DELETE FROM '+table+' WHERE '+column+' IN (SELECT id FROM conversation_turns WHERE conversation_id=?)',(conversation_id,))
            db.execute('DELETE FROM conversation_reply_settings WHERE conversation_id=?',(conversation_id,))
        from .capture_chains import CaptureChains
        if CaptureChains.supported(db):
            db.execute('DELETE FROM source_recovery_events WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))
            db.execute('DELETE FROM capture_chain_links WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))
            db.execute('DELETE FROM capture_chains WHERE conversation_id=?',(conversation_id,))
        for table in ('recording_group_sources','recording_analyses'):
            db.execute('DELETE FROM '+table+' WHERE recording_id IN (SELECT id FROM recordings WHERE conversation_id=?)',(conversation_id,))
        db.execute('DELETE FROM input_group_members WHERE group_id IN (SELECT id FROM input_groups WHERE conversation_id=?)',(conversation_id,))
        db.execute('DELETE FROM input_groups WHERE conversation_id=?',(conversation_id,))
        db.execute("DELETE FROM recordings WHERE conversation_id=?", (conversation_id,))
        for table in ('turn_retries', 'turn_audio_chunks', 'turn_attempts'):
            db.execute(f"DELETE FROM {table} WHERE turn_id IN ({turns})", (conversation_id,))
        db.execute("DELETE FROM conversation_summaries WHERE conversation_id=?", (conversation_id,))
        db.execute("DELETE FROM coordinator_events WHERE conversation_id=?", (conversation_id,))
        db.execute(f"DELETE FROM interruption_commands WHERE activation_id IN ({activations})", (conversation_id,))
        db.execute("DELETE FROM conversation_turns WHERE conversation_id=?", (conversation_id,))
        db.execute("DELETE FROM activations WHERE conversation_id=?", (conversation_id,))
        db.executemany("DELETE FROM speech_jobs WHERE id=?", [(row['id'],) for row in jobs])
        db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))

        # Imported libraries may share files between otherwise independent chats.
        retained = {row[0] for row in db.execute(
            "SELECT input_path FROM conversation_turns UNION SELECT input_path FROM recordings "
            "UNION SELECT artifact_path FROM speech_jobs "
            "UNION SELECT json_extract(snapshot_json,'$.input_path') FROM turn_attempts UNION SELECT normalized_path FROM recording_analyses"
        ) if row[0]}
        retained_paths = {asset_path(store.settings.data_dir, value) for value in retained}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='recording_voice_tracks'").fetchone():retained_paths.update(asset_path(store.settings.data_dir,r[0]) for r in db.execute('SELECT normalized_path FROM recording_voice_tracks'))
        targets = set()
        root = store.settings.data_dir.resolve()
        for value in paths:
            path = asset_path(root, value)
            if not any(path.is_relative_to(root / 'assets' / folder) for folder in ('input-audio', 'generated-audio')):
                raise LibraryError(422, "Conversation audio is outside its storage folders; no history was deleted.")
            if path not in retained_paths:
                targets.add(path)

    # Commit the history removal first; a locked file must not resurrect the chat.
    deleted_files = cleanup_pending = 0
    for path in targets:
        try:
            if path.is_file():
                path.unlink()
                deleted_files += 1
        except OSError:
            cleanup_pending += 1
    return {'deleted': True, 'deleted_files': deleted_files, 'cleanup_pending': cleanup_pending}
