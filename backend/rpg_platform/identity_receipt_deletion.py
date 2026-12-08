"""Explicit deletion keeps only name-clause evidence, never unrelated dialogue."""
import hashlib
import json

from .library import timestamp


def minimized_receipt(event):
    receipt=json.loads(event['receipt_json'])
    if not receipt.get('accepted_text') or receipt.get('minimal_deleted_source'):return None
    text=receipt['accepted_text'];claim=json.loads(event['evidence_json']);claim=claim.get('original_evidence',claim)
    quote=''
    start,end=claim.get('statement_start'),claim.get('statement_end')
    if isinstance(start,int) and isinstance(end,int) and 0<=start<end<=len(text):
        quote=text[start:end]
        if end<len(text) and text[end] in '.!?':quote+=text[end]
    elif claim.get('quote'):quote=claim['quote']
    allowed=('source_created_at','conversation_id','attribution_revision','listener_npc_id','source_member_id','source_order')
    minimized={k:receipt[k] for k in allowed if k in receipt}
    minimized.update(source_kind='deleted_source_receipt',minimal_deleted_source=True,original_text_sha256=hashlib.sha256(text.encode()).hexdigest())
    if quote:minimized['accepted_text']=quote
    return json.dumps(minimized,ensure_ascii=False)


def minimize_receipt(db,event,policy):
    encoded=minimized_receipt(event)
    if encoded is None:return
    original=event['receipt_json'];receipt=json.loads(original)
    db.execute('INSERT INTO identity_receipt_redactions VALUES (?,?,?,?,?,?,?)',(event['id'],event['source_turn_id'],receipt.get('conversation_id'),policy,hashlib.sha256(original.encode()).hexdigest(),encoded,timestamp()))
    # The migration trigger permits only this exact, audited receipt change.
    db.execute('UPDATE identity_events SET receipt_json=? WHERE id=?',(encoded,event['id']))


def redact_command_receipts(db,turn_ids):
    for row in list(db.execute('SELECT * FROM identity_commands')):
        result=json.loads(row['result_json']);changed=False
        for item in result.get('impact',{}).get('affected_turns',[]):
            if item.get('id') not in turn_ids or item.get('source_deleted'):continue
            text=item.pop('text','');item.update(source_deleted=True,original_text_sha256=hashlib.sha256(text.encode()).hexdigest());changed=True
        if changed:db.execute('UPDATE identity_commands SET result_json=? WHERE id=?',(json.dumps(result,ensure_ascii=False),row['id']))


def minimize_deleted_sources(library):
    """Repair older archived receipts without changing any live conversation."""
    with library.transaction() as db:
        minimize_missing_in_db(db)


def minimize_missing_in_db(db):
    events=list(db.execute("SELECT * FROM identity_events e WHERE source_turn_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM conversation_turns t WHERE t.id=e.source_turn_id)"))
    missing={e['source_turn_id'] for e in events}
    for event in events:
        keep=db.execute("SELECT 1 FROM identity_events WHERE source_turn_id=? AND npc_id=? AND kind='source_deleted' AND source_revision=? AND json_extract(evidence_json,'$.policy')='keep'",(event['source_turn_id'],event['npc_id'],event['source_revision'])).fetchone()
        minimize_receipt(db,event,'keep' if keep else 'retcon')
    for row in db.execute('SELECT result_json FROM identity_commands'):
        for item in json.loads(row[0]).get('impact',{}).get('affected_turns',[]):
            tid=item.get('id')
            if tid and not db.execute('SELECT 1 FROM conversation_turns WHERE id=?',(tid,)).fetchone():missing.add(tid)
    redact_command_receipts(db,missing)
