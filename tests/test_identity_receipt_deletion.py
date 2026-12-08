import json
import sqlite3
import io
import zipfile

import pytest

from rpg_platform.identity_receipt_deletion import minimize_deleted_sources
from rpg_platform.portability import Portability,digest,unpack,TABLES_V13
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_acquaintance import send,personal
from test_conversation_delete import suspend
from test_input_corrections import second_cast
from test_contact_relationships import relationship,private_contact


@pytest.mark.parametrize('policy',['keep','retcon'])
def test_deleted_receipts_keep_only_name_clause_and_hashes_and_scrub_command_dialogue(ctx,policy):
    _,_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx)
    first=send(ctx,active,selection,'UNRELATED_DIALOGUE_CANARY. My name is Mira. MORE_DIALOGUE_CANARY.')
    second=send(ctx,active,other,'ANOTHER_UNRELATED_CANARY.')
    path,_,body=relationship(ctx,private_contact(first),private_contact(second));checked(ctx[0].post(path,json=body))
    suspend(ctx,active);endpoint=f"/api/conversations/{active['conversation_id']}";impact=checked(ctx[0].get(endpoint+'/identity-impact'))
    checked(ctx[0].request('DELETE',endpoint,json={'expected_version':1,'identity_policy':policy,'expected_identity_etag':impact['expected_etag']}))
    with ctx[1].state.db.connect() as db:
        events=[dict(r) for r in db.execute('SELECT * FROM identity_events')]
        receipts=[json.loads(r['receipt_json']) for r in events]
        assert [r['accepted_text'] for r in receipts if r.get('accepted_text')]==['My name is Mira.']
        assert 'CANARY' not in json.dumps(events)
        assert 'CANARY' not in db.execute('SELECT result_json FROM identity_commands').fetchone()[0]
        audits=[dict(r) for r in db.execute('SELECT * FROM identity_receipt_redactions')]
        assert len(audits)==3 and all(r['policy']==policy and len(r['original_receipt_sha256'])==64 for r in audits)
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        event=events[0]
        with pytest.raises(sqlite3.IntegrityError,match='append-only'):
            db.execute("UPDATE identity_events SET receipt_json='{}' WHERE id=?",(event['id'],))
        with pytest.raises(sqlite3.IntegrityError,match='append-only'):
            db.execute("UPDATE identity_events SET kind='suggestion' WHERE id=?",(event['id'],))
    minimize_deleted_sources(ctx[1].state.library)
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id']);assert b'CANARY' not in unpack(raw)[1]['records.json'].replace(b'PRIVATE_HUMAN_CANARY',b'').replace(b'PRIVATE_PC_CANARY',b'').replace(b'PRIVATE_SHEET_CANARY',b'')
    imported=packages.apply_import(raw,digest(raw))
    assert imported['campaign_id']!=ctx[2][0]['campaign_id']


def test_character_export_minimizes_other_npcs_source_without_modifying_live_dialogue(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    text='PRIVATE_OTHER_NPC_DIALOGUE. My name is Mira. PRIVATE_MORE_DIALOGUE.'
    turn=send(ctx,active,selection,text,listening_npc_ids=[ctx[2][1]['id']])
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][1]['id']);records=unpack(raw)[1]['records.json']
    assert b'PRIVATE_OTHER_NPC_DIALOGUE' not in records and b'PRIVATE_MORE_DIALOGUE' not in records
    imported=packages.apply_import(raw,digest(raw))
    assert ctx[1].state.conversations.turn(turn['id'])['user_text']==text
    with ctx[1].state.db.connect() as db:
        from rpg_platform.acquaintance import AcquaintanceStore
        npc=imported['character_ids'][0];contact=dict(db.execute('SELECT * FROM npc_contacts WHERE npc_id=?',(npc,)).fetchone())
        assert AcquaintanceStore(ctx[1].state.library).project(db,contact)['name_known_to_npc']['value']=='Mira'
    assert personal(ctx,1)['contacts'][0]['public']['name_known_to_npc']['value']=='Mira'


def test_schema13_archived_receipts_are_minimized_during_import_before_restart(ctx):
    *_,selection=table(ctx);active=activate(ctx)
    turn=send(ctx,active,selection,'OLD_UNRELATED_DIALOGUE. My name is Mira.')
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    manifest,files=unpack(packages.export(ctx[2][0]['campaign_id']));rows=json.loads(files['records.json'])
    rows={key:value for key,value in rows.items() if key in TABLES_V13}
    from legacy_model_packages import without_model_configuration
    without_model_configuration(rows)
    for row in rows['table_sessions']:row.pop('campaign_workspace',None)
    rows['conversation_turns']=[]
    claim=next(r for r in rows['identity_events'] if r['kind']=='self_introduction')
    rows['identity_events'].append({**claim,'id':uid(),'kind':'source_deleted','evidence_json':json.dumps({'policy':'keep'}),'receipt_json':'{}','event_key':uid()})
    [r.pop('language',None) for r in rows['campaigns']]
    files['records.json']=json.dumps(rows).encode();manifest['schema_version']=13
    manifest['files']['records.json']={'sha256':digest(files['records.json']),'bytes':len(files['records.json'])}
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w') as archive:
        archive.writestr('manifest.json',json.dumps(manifest))
        for path,content in files.items():archive.writestr(path,content)
    raw=output.getvalue();result=packages.apply_import(raw,digest(raw))
    with ctx[1].state.db.connect() as db:
        from rpg_platform.acquaintance import AcquaintanceStore
        npc=next(r[0] for r in db.execute('SELECT id FROM characters WHERE campaign_id=? AND name=?',(result['campaign_id'],ctx[2][0]['name'])))
        events=[dict(r) for r in db.execute('SELECT * FROM identity_events WHERE npc_id=?',(npc,))]
        assert 'OLD_UNRELATED_DIALOGUE' not in json.dumps(events)
        assert db.execute('SELECT count(*) FROM identity_receipt_redactions r JOIN identity_events e ON e.id=r.event_id WHERE e.npc_id=?',(npc,)).fetchone()[0]==2
        contact=dict(db.execute('SELECT * FROM npc_contacts WHERE npc_id=?',(npc,)).fetchone())
        assert AcquaintanceStore(ctx[1].state.library).project(db,contact)['name_known_to_npc']['value']=='Mira'
    assert ctx[1].state.conversations.turn(turn['id'])['user_text'].startswith('OLD_UNRELATED_DIALOGUE')
