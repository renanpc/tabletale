"""Explicit GM correction: append original evidence, invalidate; never auto-replay."""
import hashlib
import json

from .conversation_store import TERMINAL
from .library import LibraryError,identifier,timestamp
from .table_models import selection_values
from .table_store import TableStore


def queued_replacement(store,db,row,active):
    """Only unstarted current input can be replaced without replaying output."""
    from .reply_sources import ReplySources
    if not ReplySources.supported(db) or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='input_boundary_revisions'").fetchone() or row['activation_id']!=active['id'] or row['input_kind']=='reply_only':return False
    config=json.loads(row['config_json']);context=json.loads(row['context_json'])
    nondirected=(config.get('speaker_context') or {}).get('role')=='out_of_character' or config.get('input_delivery',{}).get('audible',True) is False
    if row['state']!='queued' and not(row['state']=='completed' and nondirected):return False
    if any(context.get(k,{}).get('needs_resolution') for k in ('input_correction','input_correction_dependency')):return False
    if row['assistant_text'] or row['audio_json'] or row['speech_job_id'] or row['played_seconds'] or row['playback_complete']:return False
    if db.execute('SELECT 1 FROM turn_attempts WHERE turn_id=?',(row['id'],)).fetchone() or db.execute('SELECT 1 FROM turn_audio_chunks WHERE turn_id=?',(row['id'],)).fetchone():return False
    if db.execute('SELECT 1 FROM reply_source_snapshots WHERE source_turn_id=? OR reply_turn_id=?',(row['id'],row['id'])).fetchone():return False
    # A formerly OOC source must not silently insert dialogue ahead of output
    # which already started. Queued later sources keep their positions instead.
    later=db.execute("SELECT 1 FROM conversation_turns WHERE conversation_id=? AND (created_at>? OR (created_at=? AND id>?)) AND (state IN ('generating','synthesizing') OR assistant_text!='' OR audio_json IS NOT NULL OR EXISTS(SELECT 1 FROM reply_source_snapshots s WHERE s.reply_turn_id=conversation_turns.id)) LIMIT 1",(row['conversation_id'],row['created_at'],row['created_at'],row['id'])).fetchone()
    return not later


def check_queued_budget(store,db,aid):
    pending=db.execute("SELECT count(*) FROM conversation_turns WHERE activation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')",(aid,)).fetchone()[0]
    if pending>store.settings.turn_queue_limit:raise LibraryError(429,'Corrected input would exceed the active queue. Wait for processing or pause/resolve pending input; no part of this correction was applied.')


def invalidate_later(store,db,row,rid,policy,now):
    rows=list(db.execute('SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id',(row['conversation_id'],)))
    position=next(i for i,r in enumerate(rows) if r['id']==row['id']);affected=[]
    for later in rows[position+1:]:
        later_config=json.loads(later['config_json']);ooc=(later_config.get('speaker_context') or {}).get('role')=='out_of_character'
        invalidate=not ooc and (policy=='invalidate_replies' or later['state'] not in TERMINAL or bool(later['audio_json']) and not later['playback_complete'])
        later_context=json.loads(later['context_json']);later_context['input_correction_dependency']={'source_turn_id':row['id'],'correction_id':rid,'needs_resolution':invalidate,'policy':policy}
        next_state='interrupted' if invalidate and later['state']!='obsolete' else later['state']
        db.execute('UPDATE conversation_turns SET context_json=?,state=?,error=?,updated_at=? WHERE id=?',(json.dumps(later_context),next_state,'Earlier input was corrected. Original reply retained for GM resolution.' if invalidate else later['error'],now,later['id']))
        affected.append(later['id'])
    return affected


def correct_input(store, aid, tid, body):
    values=body.model_dump(mode='json');client=values['client_id']
    digest=hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()
    with store.library.transaction() as db:
        scope=store._activation(db,aid)
        row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
        if not row:raise LibraryError(404,'Turn not found.')
        if db.execute('SELECT 1 FROM input_groups WHERE turn_id=?',(tid,)).fetchone():raise LibraryError(409,'This input contains ordered contributions. Correct individual group members rather than assigning the entire group to one speaker.')
        if scope['client_id']!=client or scope['conversation_id']!=row['conversation_id']:raise LibraryError(409,'Correction belongs to another conversation or browser session.')
        known=db.execute('SELECT * FROM input_corrections WHERE client_id=? AND command_id=?',(client,values['command_id'])).fetchone()
        if known:
            if known['turn_id']!=tid or known['request_hash']!=digest:raise LibraryError(409,'Correction command already belongs to different input.')
            return known['id'],False
        active=store._active(db,aid,client)
        before=store._turn(row,True,db)
        replace=queued_replacement(store,db,row,active)
        if before['attempt']!=body.expected_attempt or before['attribution_version']!=body.expected_attribution_version:raise LibraryError(409,'Turn or attribution changed. Reload before correcting it.')
        text=body.corrected_text.strip() if body.corrected_text is not None else before['user_text']
        if not text.strip() or not body.reason.strip():raise LibraryError(422,'Enter complete corrected input and the reason for this change.')
        selection=selection_values(body.attribution) if body.attribution is not None else (before['attribution'] or {}).get('selection')
        if text==before['user_text'] and selection==(before['attribution'] or {}).get('selection'):raise LibraryError(422,'Choose a different speaker/role or correct the transcript.')
        if body.attribution is None:speaker=before['attribution']
        else:
            roster=TableStore(store.library);roster.resolve(db,row['character_id'],selection)
            old_contact=(before['attribution'] or {}).get('private',{}).get('contact_id')
            old_ref=(before['attribution'] or {}).get('public',{}).get('contact_ref')
            if old_contact:db.execute('UPDATE npc_contacts SET accepted_count=max(0,accepted_count-1) WHERE npc_id=? AND id=?',(row['character_id'],old_contact))
            elif old_ref:db.execute('UPDATE npc_contacts SET accepted_count=max(0,accepted_count-1) WHERE npc_id=? AND public_ref=?',(row['character_id'],old_ref))
            speaker=roster.resolve(db,row['character_id'],selection,accepted=True)
        rid,now=identifier(),timestamp()
        if speaker:speaker={**speaker,'method':'gm_correction','evidence':{'correction_id':rid,'previous_attribution_version':before['attribution_version']}}
        config={**before['config']}
        if speaker:config['speaker_context']=speaker['public']
        revision=before['attribution_version']+1
        context={**before['context'],'input_correction':{'id':rid,'revision':revision,'needs_resolution':not replace,'mode':'queued_replace' if replace else 'retained_reply'}}
        directed=not(speaker and speaker['public']['role']=='out_of_character') and config.get('input_delivery',{}).get('audible',True)
        state=('queued' if replace else 'interrupted') if directed else 'completed'
        db.execute('UPDATE conversation_turns SET user_text=?,attribution_json=?,config_json=?,context_json=?,state=?,error=?,updated_at=? WHERE id=?',
                   (text,json.dumps(speaker) if speaker else None,json.dumps(config),json.dumps(context),state,None if replace else 'GM corrected this input. Original reply/audio is retained as evidence; resolve or retry explicitly.',now,tid))
        from .acquaintance import AcquaintanceStore
        AcquaintanceStore(store.library).correct_source(db,tid,revision)
        corrected=db.execute('SELECT attribution_json FROM conversation_turns WHERE id=?',(tid,)).fetchone()[0]
        speaker=json.loads(corrected) if corrected else None
        affected=[] if replace else invalidate_later(store,db,row,rid,body.later_turns,now)
        if replace:check_queued_budget(store,db,aid)
        after={'attribution':speaker,'user_text':text,'state':state,'attribution_version':before['attribution_version']+1,'correction_mode':'queued_replace' if replace else 'retained_reply'}
        db.execute('INSERT INTO input_corrections(id,turn_id,client_id,command_id,request_hash,revision,expected_attempt,before_json,after_json,reason,later_turns,affected_turn_ids_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (rid,tid,client,values['command_id'],digest,after['attribution_version'],before['attempt'],json.dumps(before),json.dumps(after),body.reason.strip(),body.later_turns,json.dumps(affected),now))
        from .reply_sources import ReplySources
        if ReplySources.supported(db):ReplySources(store).check_acceptance(db,row['conversation_id'])
        store._event(db,active,'input.corrected',{'correction_id':rid,'attribution_version':after['attribution_version'],'affected_turn_ids':affected},tid)
        return rid,True
