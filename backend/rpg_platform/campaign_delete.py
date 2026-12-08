"""Previewed permanent campaign removal, preserving unrelated/shared assets."""
import base64
import hashlib
import json

from .library import LibraryError, timestamp
from .portability import PATH_KEYS, asset_path

GLOBAL_TABLES = {'schema_migrations', 'app_metadata', 'runtime_settings',
                 'coordinator_state', 'coordinator_clients',
                 'campaign_delete_guard', 'campaign_file_cleanup'}
ASSET_FOLDERS = {'input-audio', 'generated-audio', 'voice-originals',
                 'voice-references', 'speaker-enrollment', 'speaker-validation', 'portraits'}


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def all_rows(db):
    return {r[0]: [dict(row) for row in db.execute('SELECT rowid AS _delete_rowid,* FROM '+quoted(r[0]))]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            if r[0] not in GLOBAL_TABLES}


def scope(db, campaign_id):
    rows = all_rows(db)
    selected = {table: set() for table in rows}
    selected['campaigns'] = {r['_delete_rowid'] for r in rows['campaigns'] if r['id'] == campaign_id}
    relations = []
    for table in rows:
        groups = {}
        for fk in db.execute('PRAGMA foreign_key_list('+quoted(table)+')'):
            groups.setdefault(fk['id'], []).append(dict(fk))
        for keys in groups.values():
            keys.sort(key=lambda k:k['seq'])
            parent = keys[0]['table']
            if parent not in selected: continue
            pk = [c['name'] for c in sorted(db.execute('PRAGMA table_info('+quoted(parent)+')'), key=lambda c:c['pk']) if c['pk']]
            relations.append((table, parent, [k['from'] for k in keys], [k['to'] or pk[i] for i,k in enumerate(keys)]))
    changed = True
    while changed:
        changed = False
        for child,parent,cols,refs in relations:
            values = {tuple(r[k] for k in refs) for r in rows[parent] if r['_delete_rowid'] in selected[parent]}
            for row in rows[child]:
                key = tuple(row[k] for k in cols)
                if None not in key and key in values and row['_delete_rowid'] not in selected[child]:
                    selected[child].add(row['_delete_rowid']); changed = True
    # Import retry receipts must not return IDs of an already deleted campaign.
    selected['package_imports'] |= {r['_delete_rowid'] for r in rows['package_imports'] if json.loads(r['result_json']).get('campaign_id') == campaign_id}
    chars = {r['id'] for r in rows['characters'] if r['campaign_id'] == campaign_id}
    portraits = {r['portrait_id'] for r in rows['characters'] if r['id'] in chars}
    shared = {r['portrait_id'] for r in rows['characters'] if r['id'] not in chars}
    selected['portraits'] |= {r['_delete_rowid'] for r in rows['portraits'] if r['id'] in portraits-shared}
    chosen = {table:[r for r in values if r['_delete_rowid'] in selected[table]] for table,values in rows.items()}
    owners = {'campaign_id':{campaign_id}, 'character_id':chars, 'npc_id':chars}
    for column,table in [('player_id','campaign_players'),('expected_player_id','campaign_players'),
                         ('session_id','table_sessions'),('table_session_id','table_sessions'),
                         ('entry_id','knowledge_entries'),('preset_id','voice_presets'),
                         ('profile_id','speaker_profiles'),('conversation_id','conversations')]:
        owners[column] = {r['id'] for r in chosen[table]}
    for values in chosen.values():
        for row in values:
            if any(row.get(key) is not None and row[key] not in allowed for key,allowed in owners.items()):
                raise LibraryError(409, 'This campaign has a cross-campaign reference. No data was removed; resolve that reference before deleting.')
    retained = {table:[r for r in values if r['_delete_rowid'] not in selected[table]] for table,values in rows.items()}
    return chosen, retained


def paths_in(rows, root):
    paths = set()
    def visit(value):
        if isinstance(value, dict):
            for key,child in value.items():
                if key in PATH_KEYS and isinstance(child,str) and child:
                    path = asset_path(root,child)
                    if not any(path.is_relative_to(root/'assets'/folder) for folder in ASSET_FOLDERS):
                        raise LibraryError(422, 'Campaign asset is outside its storage folders. No data was deleted.')
                    paths.add(path.relative_to(root).as_posix())
                elif key.endswith('_json') and isinstance(child,str):
                    try:visit(json.loads(child))
                    except json.JSONDecodeError:pass
                elif isinstance(child,(dict,list)):visit(child)
        elif isinstance(value,list):
            for child in value:visit(child)
    for values in rows.values():
        for row in values:visit(row)
    # Interrupted recovery can leave a track before its analysis commits. Its
    # original recording UUID remains the file owner, including after a crash.
    from uuid import UUID
    for row in rows.get('recordings',[]):
        try:owner=str(UUID(row['id']))
        except ValueError:continue
        for path in (root/'assets/input-audio').glob(owner+'.*.separated.wav'):
            resolved=asset_path(root,path.relative_to(root).as_posix())
            paths.add(resolved.relative_to(root).as_posix())
    return paths


def summary(chosen, retained, root):
    encoded=json.dumps(chosen,sort_keys=True,default=lambda b:base64.b64encode(b).decode()).encode()
    files=paths_in(chosen,root)-paths_in(retained,root)
    return {'expected_etag':hashlib.sha256(encoded).hexdigest(),
            'counts':{table:len(values) for table,values in chosen.items() if values},
            'files':len(files)}, files


def preview(library, root, campaign_id):
    with library.db.connect() as db:
        campaign=library._campaign(db,campaign_id)
        chosen,retained=scope(db,campaign_id)
        result,_=summary(chosen,retained,root.resolve())
        return {**result,'campaign_id':campaign_id,'name':campaign['name'],'expected_version':campaign['version']}


def cleanup_files(library, root):
    root=root.resolve();deleted=pending=0
    with library.transaction() as db:
        retained=paths_in(all_rows(db),root)
        for row in db.execute('SELECT path FROM campaign_file_cleanup').fetchall():
            relative=row['path'];path=asset_path(root,relative)
            if not any(path.is_relative_to(root/'assets'/folder) for folder in ASSET_FOLDERS):
                raise LibraryError(422,'Invalid campaign cleanup path.')
            if relative in retained:
                db.execute('DELETE FROM campaign_file_cleanup WHERE path=?',(relative,));continue
            try:
                existed=path.is_file();path.unlink(missing_ok=True);deleted+=int(existed)
                db.execute('DELETE FROM campaign_file_cleanup WHERE path=?',(relative,))
            except OSError:pending+=1
    return {'deleted_files':deleted,'cleanup_pending':pending}


def delete(library, root, campaign_id, body):
    root=root.resolve()
    with library.transaction() as db:
        campaign=library._campaign(db,campaign_id);library._check(campaign,body.expected_version)
        if body.confirm_name!=campaign['name']:raise LibraryError(422,'Type the campaign name exactly to confirm permanent deletion.')
        chosen,retained=scope(db,campaign_id);impact,files=summary(chosen,retained,root)
        if impact['expected_etag']!=body.expected_etag:raise LibraryError(409,'Campaign contents changed. Reload the deletion preview before confirming again.')
        if any(r['state'] not in {'completed','failed','obsolete','interrupted'} for r in chosen['conversation_turns']) or any(r['state'] in {'queued','preparing','synthesizing'} for r in chosen['speech_jobs']):
            raise LibraryError(409,'This campaign is still processing. Pause the conversation and wait for its workers, then retry.')
        db.execute('PRAGMA defer_foreign_keys=ON')
        active=db.execute('SELECT active_id FROM coordinator_state WHERE id=1').fetchone()
        if active and active[0] in {r['id'] for r in chosen['activations']}:
            db.execute('UPDATE coordinator_state SET active_id=NULL,generation=generation+1 WHERE id=1')
        db.execute('INSERT INTO campaign_delete_guard VALUES (?)',(campaign_id,))
        db.executemany('INSERT OR IGNORE INTO campaign_file_cleanup VALUES (?,?)',[(path,timestamp()) for path in files])
        # Delete immutable revisions while their owners still exist for the
        # campaign-scoped guard. Deferred FKs cover the cyclic active revisions.
        first=['profile_revisions','voice_revisions','knowledge_revisions']
        order=first+[t for t in chosen if t not in first and t!='campaigns']+['campaigns']
        for table in order:
            db.executemany('DELETE FROM '+quoted(table)+' WHERE rowid=?',[(r['_delete_rowid'],) for r in chosen[table]])
        db.execute('DELETE FROM campaign_delete_guard WHERE campaign_id=?',(campaign_id,))
    return {'deleted':True,'campaign_id':campaign_id,
            'character_ids':[r['id'] for r in chosen['characters']],
            'conversation_ids':[r['id'] for r in chosen['conversations']],
            'storage_ids':sorted({r['id'] for values in chosen.values() for r in values if isinstance(r.get('id'),str)}),
            **cleanup_files(library,root)}
