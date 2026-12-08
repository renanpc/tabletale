import json

from test_conversations import ctx,activate,uid
from test_table import table,checked
from test_acquaintance import send,personal
from test_input_corrections import second_cast,correction
from rpg_platform.portability import Portability,digest,unpack,pack
from rpg_platform.library import LibraryError
import pytest


def prepare(ctx):
    _,_,session,_,first=table(ctx);second=second_cast(ctx,session);active=activate(ctx)
    a=send(ctx,active,first,'My name is Rook.')
    b=send(ctx,active,second,'My name is Mira.')
    return active,first,second,a,b


def relationship(ctx,source,target,position=0,action='link',event=None):
    path=f"/api/characters/{ctx[2][0]['id']}/contact-relationships"
    selection={'source_contact_id':source,'target_contact_id':target,'position':position,'action':action,'link_event_id':event}
    preview=checked(ctx[0].post(path+'/preview',json=selection))
    body={**selection,'expected_etag':preview['expected_etag'],'command_id':uid(),'reason':'Explicit GM contact correction.','confirm':True}
    return path,preview,body


def private_contact(turn):return turn['attribution']['private']['contact_id']


def test_merge_split_preserves_originals_and_new_claims_stay_with_their_source(ctx):
    active,first,second,a,b=prepare(ctx);a_id,b_id=private_contact(a),private_contact(b)
    path,preview,body=relationship(ctx,a_id,b_id)
    assert {t['id'] for t in preview['affected_turns']}=={a['id'],b['id']}
    assert preview['original_evidence_preserved'] and not preview['voice_profiles_changed']
    assert len(preview['contacts'])==2 and all(c['after']['contact_ref']==b['reply_to'] for c in preview['contacts'])
    merged=checked(ctx[0].post(path,json=body))
    next_turn=send(ctx,active,first,'Call me Corvo.')
    assert next_turn['reply_to']==b['reply_to'] and private_contact(next_turn)==a_id
    assert all(c['public']['name_known_to_npc']['value']=='Corvo' for c in personal(ctx)['contacts'])
    split_path,split_preview,split_body=relationship(ctx,a_id,b_id,action='unlink',event=merged['event_id'])
    assert len(split_preview['affected_turns'])==3
    checked(ctx[0].post(split_path,json=split_body))
    by_id={c['contact']['id']:c for c in personal(ctx)['contacts']}
    assert by_id[a_id]['public']['known_aliases']==['Rook','Corvo']
    assert by_id[b_id]['public']['known_aliases']==['Mira']
    assert send(ctx,active,first,'Hello again.')['reply_to']==a['reply_to']
    assert send(ctx,active,second,'Hello again.')['reply_to']==b['reply_to']
    # Earlier stored snapshots and physical enrollments were never rewritten.
    assert ctx[1].state.conversations.turn(a['id'])['attribution']==a['attribution']
    assert ctx[1].state.conversations.turn(b['id'])['attribution']==b['attribution']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM speaker_profiles').fetchone()[0]==0


def test_stale_preview_and_lost_acknowledgement_are_safe(ctx):
    active,first,second,a,b=prepare(ctx);path,preview,body=relationship(ctx,private_contact(a),private_contact(b))
    send(ctx,active,first,'Another complete sentence.')
    assert ctx[0].post(path,json=body).status_code==409
    assert not personal(ctx)['relationships']
    path,preview,body=relationship(ctx,private_contact(a),private_contact(b))
    first_result=checked(ctx[0].post(path,json=body));assert checked(ctx[0].post(path,json=body))==first_result
    assert len(personal(ctx)['relationships'])==1
    assert ctx[0].post(path,json={**body,'reason':'Different intent'}).status_code==409
    assert ctx[0].post(path,json={**body,'command_id':uid(),'confirm':False}).status_code==422


def test_merge_does_not_transfer_to_absent_npc_and_listener_keeps_original_portrayal(ctx):
    active,first,second,a,b=prepare(ctx)
    path,_,body=relationship(ctx,private_contact(a),private_contact(b));checked(ctx[0].post(path,json=body))
    send(ctx,active,first,'Call me Corvo.',listening_npc_ids=[ctx[2][1]['id']])
    listener=personal(ctx,1)['contacts']
    assert len(listener)==1 and listener[0]['contact']['player_character_id']==a['attribution']['private']['player_character_id']
    assert listener[0]['public']['known_aliases']==['Corvo']
    assert not personal(ctx,2)['contacts']


def test_merge_and_split_obey_timeline_without_leaking_later_names_into_history(ctx):
    from rpg_platform.knowledge import KnowledgeStore
    active,first,second,a,b=prepare(ctx);knowledge=KnowledgeStore(ctx[1].state.library);campaign=ctx[2][0]['campaign_id']
    knowledge.set_scene(campaign,{'expected_version':1,'position':10,'label':'Recognition'})
    path,_,body=relationship(ctx,private_contact(a),private_contact(b),position=10);merged=checked(ctx[0].post(path,json=body))
    linked=send(ctx,active,first,'Hello.')
    assert linked['reply_to']==b['reply_to']
    history=ctx[4].calls[-1][1]
    assert history[0]['speaker_context']['contact_ref']==a['reply_to']
    knowledge.set_scene(campaign,{'expected_version':2,'position':5,'label':'Before recognition'})
    unlinked=send(ctx,active,first,'Do we know each other?')
    assert unlinked['reply_to']==a['reply_to'] and unlinked['attribution']['public']['known_aliases']==['Rook']


def test_split_transitive_group_keeps_incoming_subgroup_together(ctx):
    active,first,second,a,b=prepare(ctx)
    session={'id':first['table_session_id']};third=second_cast(ctx,session);c=send(ctx,active,third,'My name is Fox.')
    path,_,body=relationship(ctx,private_contact(a),private_contact(b));checked(ctx[0].post(path,json=body))
    path,_,body=relationship(ctx,private_contact(b),private_contact(c));bc=checked(ctx[0].post(path,json=body))
    assert len({v['public']['contact_ref'] for v in personal(ctx)['contacts']})==1
    path,preview,body=relationship(ctx,private_contact(b),private_contact(c),action='unlink',event=bc['event_id']);checked(ctx[0].post(path,json=body))
    contacts={v['contact']['id']:v for v in personal(ctx)['contacts']}
    assert contacts[private_contact(a)]['public']['contact_ref']==b['reply_to']
    assert contacts[private_contact(b)]['public']['contact_ref']==b['reply_to']
    assert contacts[private_contact(c)]['public']['contact_ref']==c['reply_to']


def test_contact_input_correction_after_merge_rebuilds_only_correct_source_claims(ctx):
    active,first,second,a,b=prepare(ctx)
    path,_,body=relationship(ctx,private_contact(a),private_contact(b));checked(ctx[0].post(path,json=body))
    corrected=send(ctx,active,first,'Call me Corvo.')
    response,_=correction(ctx[0],active,corrected,second,corrected_text='Call me Lark.');checked(response)
    by_id={v['contact']['id']:v for v in personal(ctx)['contacts']}
    assert all('Corvo' not in v['public']['known_aliases'] and 'Lark' in v['public']['known_aliases'] for v in by_id.values())
    link=personal(ctx)['relationships'][0]
    path,_,body=relationship(ctx,private_contact(a),private_contact(b),action='unlink',event=link['id']);checked(ctx[0].post(path,json=body))
    by_id={v['contact']['id']:v for v in personal(ctx)['contacts']}
    assert by_id[private_contact(a)]['public']['known_aliases']==['Rook']
    assert by_id[private_contact(b)]['public']['known_aliases']==['Mira','Lark']


def test_future_cycle_and_cross_npc_merge_are_rejected(ctx):
    active,first,second,a,b=prepare(ctx);third=second_cast(ctx,{'id':first['table_session_id']});c=send(ctx,active,third,'My name is Fox.')
    path,_,body=relationship(ctx,private_contact(a),private_contact(b));checked(ctx[0].post(path,json=body))
    path,_,body=relationship(ctx,private_contact(b),private_contact(c),position=10);checked(ctx[0].post(path,json=body))
    rejected=ctx[0].post(path+'/preview',json={'action':'link','source_contact_id':private_contact(c),'target_contact_id':private_contact(a),'position':5})
    assert rejected.status_code==409 and 'circular' in rejected.text
    other=activate(ctx,1);d=send(ctx,other,first,'Hello.')
    assert ctx[0].post(path+'/preview',json={'action':'link','source_contact_id':private_contact(a),'target_contact_id':private_contact(d),'position':0}).status_code==404


def test_portable_contact_links_remap_and_split_without_losing_source_claims(ctx):
    active,first,second,a,b=prepare(ctx);path,_,body=relationship(ctx,private_contact(a),private_contact(b));checked(ctx[0].post(path,json=body))
    send(ctx,active,first,'Call me Corvo.')
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id']);result=packages.apply_import(raw,digest(raw));npc=result['character_ids'][0]
    copied=checked(ctx[0].get(f'/api/characters/{npc}/personal-acquaintance'));link=copied['relationships'][0]
    assert link['contact_id'] not in {private_contact(a),private_contact(b)}
    assert link['evidence']['target_contact_id'] not in {private_contact(a),private_contact(b)}
    assert len({c['public']['contact_ref'] for c in copied['contacts']})==1
    path=f'/api/characters/{npc}/contact-relationships';selection={'action':'unlink','source_contact_id':link['contact_id'],'target_contact_id':link['evidence']['target_contact_id'],'position':0,'link_event_id':link['id']}
    impact=checked(ctx[0].post(path+'/preview',json=selection));checked(ctx[0].post(path,json={**selection,'expected_etag':impact['expected_etag'],'command_id':uid(),'reason':'Split imported contacts.','confirm':True}))
    copied=checked(ctx[0].get(f'/api/characters/{npc}/personal-acquaintance'))
    assert sorted(sorted(c['public']['known_aliases']) for c in copied['contacts'])==[['Corvo','Rook'],['Mira']]


def test_split_masks_superseded_address_even_when_name_is_valid_for_other_contact(ctx):
    active,first,second,a,b=prepare(ctx);path,_,body=relationship(ctx,private_contact(a),private_contact(b));link=checked(ctx[0].post(path,json=body))
    merged_turn=send(ctx,active,first,'Hello.')
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE conversation_turns SET assistant_text='Aye, Mira, I have work for you.' WHERE id=?",(merged_turn['id'],))
    path,_,body=relationship(ctx,private_contact(a),private_contact(b),action='unlink',event=link['event_id']);checked(ctx[0].post(path,json=body))
    send(ctx,active,first,'What work have you?')
    history=ctx[4].calls[-1][1];entry=next(t for t in history if t['id']==merged_turn['id'])
    assert 'Mira' not in entry['assistant_text'] and entry['speaker_context']['contact_ref']==a['reply_to']
    assert entry['reply_status']=='identity_projection_revised_heard_reply_needs_gm_resolution'


def test_import_rejects_cross_npc_link_target_even_though_all_contacts_exist(ctx):
    active,first,second,a,b=prepare(ctx);path,_,body=relationship(ctx,private_contact(a),private_contact(b));checked(ctx[0].post(path,json=body))
    other=activate(ctx,1);foreign=send(ctx,other,first,'My name is Sable.')
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);manifest,files=unpack(packages.export(ctx[2][0]['campaign_id']));rows=json.loads(files['records.json'])
    link=next(r for r in rows['identity_events'] if r['kind']=='contact_link');evidence=json.loads(link['evidence_json']);evidence['target_contact_id']=private_contact(foreign);link['evidence_json']=json.dumps(evidence);files['records.json']=json.dumps(rows).encode()
    with pytest.raises(LibraryError,match='relationship'):packages.validate_import(pack({'kind':'campaign','name':'Invalid link'},files))
