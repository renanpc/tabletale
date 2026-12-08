"""Explicit per-NPC contact links; physical voices and original inputs stay intact."""
import hashlib
import json

from .library import LibraryError,identifier,timestamp


def events(db,npc_id):
    result=[]
    for row in db.execute("SELECT * FROM identity_events WHERE npc_id=? AND kind IN ('contact_link','contact_unlink') ORDER BY position,created_at,id",(npc_id,)):
        value=dict(row);value['evidence']=json.loads(value['evidence_json']);result.append(value)
    return result


def edges_at(rows,position):
    visible=[e for e in rows if e['position']<=position]
    removed={e['supersedes_id'] for e in visible if e['kind']=='contact_unlink'}
    edges={}
    for event in sorted(visible,key=lambda e:(e['position'],e['created_at'],e['id'])):
        if event['kind']=='contact_link' and event['id'] not in removed:
            edges[event['contact_id']]=event['evidence']['target_contact_id']
    # Validate the whole graph, including dormant future transitions during preview.
    for node in edges:root(edges,node)
    return edges


def root(edges,node):
    visited=set()
    while node in edges:
        if node in visited:raise LibraryError(409,'This contact change would create a circular identity link.')
        visited.add(node);node=edges[node]
    return node


def component(store,db,contact,position,rows=None):
    edges=edges_at(events(db,contact['npc_id']) if rows is None else rows,position)
    canonical=root(edges,contact['id']);members={canonical}
    members.update(node for node in edges if root(edges,node)==canonical)
    return store.contact(db,canonical,contact['npc_id']),members


def preview(store,db,npc_id,values):
    source=store.contact(db,values['source_contact_id'],npc_id);target=store.contact(db,values['target_contact_id'],npc_id)
    if source['id']==target['id']:raise LibraryError(422,'Choose two different contacts.')
    position=values['position'];rows=events(db,npc_id);before=edges_at(rows,position)
    if values['action']=='link':
        source_root=root(before,source['id']);target_root=root(before,target['id'])
        if source_root==target_root:raise LibraryError(409,'These contacts are already linked.')
        proposal={'id':'pending-contact-link','contact_id':source_root,'kind':'contact_link','position':position,'created_at':timestamp(),'supersedes_id':None,'evidence':{'target_contact_id':target_root}}
    else:
        original=next((e for e in rows if e['id']==values['link_event_id'] and e['kind']=='contact_link'),None)
        if not original or original['contact_id']!=source['id'] or original['evidence']['target_contact_id']!=target['id']:raise LibraryError(422,'Choose the original link and its source/target contacts to split.')
        if position<original['position']:raise LibraryError(422,'A split cannot precede the link it withdraws.')
        if any(e['kind']=='contact_unlink' and e['supersedes_id']==original['id'] for e in rows):raise LibraryError(409,'This link has already been split.')
        source_root=source['id'];target_root=target['id']
        proposal={'id':'pending-contact-unlink','contact_id':source_root,'kind':'contact_unlink','position':position,'created_at':timestamp(),'supersedes_id':original['id'],'evidence':{'target_contact_id':target_root}}
    proposed=rows+[proposal]
    for point in {position,*[e['position'] for e in rows if e['position']>=position]}:edges_at(proposed,point)
    all_contacts=[dict(r) for r in db.execute('SELECT * FROM npc_contacts WHERE npc_id=? ORDER BY created_at,id',(npc_id,))]
    after=edges_at(proposed,position);affected={c['id'] for c in all_contacts if root(before,c['id'])!=root(after,c['id'])}
    # Both sides' names can change even if the target reference stays canonical.
    groups={root(before,source['id']),root(before,target['id']),root(after,source['id']),root(after,target['id'])}
    affected.update(c['id'] for c in all_contacts if root(before,c['id']) in groups or root(after,c['id']) in groups)
    contacts=[]
    for contact in all_contacts:
        if contact['id'] in affected:contacts.append({'contact_id':contact['id'],'before':store.project(db,contact,position,relationship_events=rows),'after':store.project(db,contact,position,relationship_events=proposed)})
    turns=[]
    for row in db.execute('SELECT id,user_text,attribution_json,config_json,state,attempt FROM conversation_turns WHERE character_id=? ORDER BY created_at,id',(npc_id,)):
        actor=json.loads(row['attribution_json']) if row['attribution_json'] else None
        actors=[actor] if actor else []
        actors+=[json.loads(r[0]) for r in db.execute('SELECT m.attribution_json FROM input_group_members m JOIN input_groups g ON g.id=m.group_id WHERE g.turn_id=? AND m.revision=g.revision AND m.attribution_json IS NOT NULL',(row['id'],))]
        originals=[c for a in actors if (c:=store.actor_contact(db,npc_id,a))]
        changed=list(dict.fromkeys(c['id'] for c in originals if c['id'] in affected))
        if changed:
            turns.append({'id':row['id'],'text':row['user_text'],'state':row['state'],'attempt':row['attempt'],'original_contact_id':changed[0],'original_contact_ids':changed,'scene_position':json.loads(row['config_json']).get('knowledge',{}).get('scene_position',0)})
    # Include evidence/source revisions and scene version in the CAS token. A new
    # introduction, correction, receipt or link invalidates a stale impact preview.
    snapshot={'request':values,'scene':store.scene(db,source['campaign_id']),
              'contacts':all_contacts,'events':[dict(r) for r in db.execute('SELECT * FROM identity_events WHERE npc_id=? ORDER BY id',(npc_id,))],
              'turns':[dict(r) for r in db.execute('SELECT * FROM conversation_turns WHERE character_id=? ORDER BY id',(npc_id,))]}
    token=hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()
    return {'expected_etag':token,'action':values['action'],'position':position,'source_contact_id':source_root,'target_contact_id':target_root,'link_event_id':values['link_event_id'],'contacts':contacts,'affected_turns':turns,'original_evidence_preserved':True,'voice_profiles_changed':False}


def apply(store,npc_id,body):
    npc=store.library.get(npc_id)
    def operation(db,values):
        selection={k:values[k] for k in ('action','source_contact_id','target_contact_id','position','link_event_id')}
        impact=preview(store,db,npc_id,selection)
        if impact['expected_etag']!=values['expected_etag']:raise LibraryError(409,'Contact evidence changed after preview. Preview the affected contacts again.')
        contact=store.contact(db,impact['source_contact_id'],npc_id);scene=store.scene(db,npc['campaign_id'])
        kind='contact_link' if values['action']=='link' else 'contact_unlink'
        event=store.emit(db,contact,kind,values['position'],scene['version'],{'target_contact_id':impact['target_contact_id'],'reason':values['reason'],'preview_etag':values['expected_etag'],'affected_turn_ids':[t['id'] for t in impact['affected_turns']]},key=values['command_id']+':'+kind,supersedes=values['link_event_id'] if values['action']=='unlink' else None)
        return {'event_id':event,'contact_id':contact['id'],'public':store.project(db,contact),'impact':impact}
    return store.command(npc['campaign_id'],body,operation)
