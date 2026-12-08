import copy
import json

import pytest

from rpg_platform.library import LibraryError
from rpg_platform.database import MIGRATIONS
from rpg_platform.portability import Portability, digest, pack, unpack
from test_conversations import ctx, activate, drain, uid
from test_table import checked
from test_boundary_revisions import setup
from test_recording_analysis import capture, members, submit
from test_reply_sources import answer


def repeat(ctx, active, selection, other, old, turn, *, chosen=None, sequence=2):
    recording=capture(ctx,active,{'id':selection['table_session_id']},sequence=sequence)
    body={'client_id':active['client_id'],'command_id':uid(),'original_turn_id':turn['id'],
          'expected_attempt':turn['attempt'],'expected_group_revision':turn['input_group']['revision'],
          'superseded_contribution_ids':chosen or [old[0]['id']], 'members':members(recording,[other,other]),
          'reason':'PRIVATE recovered overlapping speech','confirm_retcon':True}
    return recording,body


def send(ctx,active,body):return ctx[0].post(f"/api/activations/{active['id']}/overlap-replacements",json=body)


def test_linked_repeat_is_atomic_ordered_and_does_not_duplicate_introduction(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=True)
    recording,body=repeat(ctx,active,selection,other,old,turn)
    result=checked(send(ctx,active,body));assert result['created'] and result['turn']['state']=='queued'
    original=ctx[1].state.conversations.turn(turn['id']);contributions=[s for m in original['input_group']['members'] for s in m['source']['contributions']]
    assert original['input_group']['revision']==2 and contributions[0]['audible'] is False
    assert contributions[0]['source']==old[0]['source'] and contributions[1]['text']==old[1]['text']
    assert not ctx[4].calls
    checked(answer(ctx,active)[0]);drain(ctx)
    payload=json.dumps(ctx[4].calls[-1],ensure_ascii=False)
    assert payload.count('My name is Mira.')>=1 and 'PRIVATE recovered' not in payload
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM overlap_replacements').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM recording_group_sources').fetchone()[0]==2
        assert db.execute('SELECT count(*) FROM input_corrections').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM identity_events WHERE source_turn_id=? AND source_revision=2 AND kind=?',(turn['id'],'self_introduction')).fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM identity_events WHERE source_turn_id=? AND source_revision=1 AND kind=?',(result['turn']['id'],'self_introduction')).fetchone()[0]==1
        assert sorted(r[0] for r in db.execute('SELECT accepted_count FROM npc_contacts'))==[1,1]
        with pytest.raises(Exception,match='immutable'):db.execute("UPDATE overlap_replacements SET reason='changed'")
    audit=checked(ctx[0].get(f"/api/conversations/{turn['conversation_id']}/overlap-replacements"));assert audit[0]['mapping']['original'][0]['source']['word_ids']==old[0]['source']['word_ids']
    assert audit[0]['replacement_turn_id']==result['turn']['id']


def test_link_lost_ack_old_activation_and_later_exclusion_guard(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=True);recording,body=repeat(ctx,active,selection,other,old,turn)
    result=checked(send(ctx,active,body));resumed=activate(ctx,client_id=active['client_id'],sequence=2)
    again=checked(send(ctx,active,body));assert not again['created'] and again['turn']['id']==result['turn']['id']
    changed=copy.deepcopy(body);changed['reason']='Changed original command';assert send(ctx,active,changed).status_code==409
    original=ctx[1].state.conversations.turn(turn['id']);contributions=[s for m in original['input_group']['members'] for s in m['source']['contributions']];contributions[0]['audible']=True
    correction={'client_id':active['client_id'],'command_id':uid(),'members':contributions,'expected_attempt':original['attempt'],'expected_group_revision':original['input_group']['revision'],'reason':'Try to make both audible','confirm_retcon':True}
    assert ctx[0].post(f"/api/activations/{resumed['id']}/input-groups/{turn['id']}/correct",json=correction).status_code==409


def test_invalid_or_stale_repetition_rolls_back_original_revision_and_identity(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=True);recording,body=repeat(ctx,active,selection,other,old,turn)
    for bad in [dict(body,expected_group_revision=8),dict(body,superseded_contribution_ids=[uid()]),dict(body,members=members(source,[other,other])),dict(body,members=body['members'][:1])]:
        response=send(ctx,active,bad);assert response.status_code in {409,422},response.text
        assert ctx[1].state.conversations.turn(turn['id'])['input_group']['revision']==1
        with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM input_corrections').fetchone()[0]==0
    for i in range(3):checked(ctx[0].post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':uid(),'text':f'Pending question {i}'}))
    assert send(ctx,active,body).status_code==429
    assert ctx[1].state.conversations.turn(turn['id'])['input_group']['revision']==1
    assert ctx[1].state.conversations.recording(recording['id'])['state']=='review'


def test_generated_original_is_kept_and_replacement_waits_for_explicit_answer(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=False);reply=turn['assistant_text'];calls=len(ctx[4].calls)
    recording,body=repeat(ctx,active,selection,other,old,turn);result=checked(send(ctx,active,body));drain(ctx)
    assert result['turn']['state']=='interrupted' and result['turn']['context']['input_correction']['mode']=='retained_reply'
    assert ctx[1].state.conversations.turn(turn['id'])['assistant_text']==reply and len(ctx[4].calls)==calls
    checked(answer(ctx,active)[0]);drain(ctx);assert len(ctx[4].calls)==calls+1


def test_original_inaudible_span_can_be_linked_without_becoming_new_dialogue(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=True)
    corrected=copy.deepcopy(old);corrected[0]['audible']=False
    turn=checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups/{turn['id']}/correct",json={'client_id':active['client_id'],'command_id':uid(),'members':corrected,'expected_attempt':1,'expected_group_revision':1,'reason':'Unintelligible overlap','confirm_retcon':True}))['turn']
    recording,body=repeat(ctx,active,selection,other,old,turn)
    result=checked(send(ctx,active,body));assert result['created']
    assert ctx[1].state.conversations.turn(turn['id'])['input_group']['revision']==3


def test_replacement_package_restore_reexport_delete_and_corruption(ctx,tmp_path):
    active,selection,other,source,old,turn=setup(ctx,paused=True);recording,body=repeat(ctx,active,selection,other,old,turn);checked(send(ctx,active,body))
    service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=service.export(ctx[2][0]['campaign_id']);assert service.preview(raw)['counts']['overlap_replacements']==1
    imported=service.apply_import(raw,digest(raw));again=service.export(imported['campaign_id']);assert service.preview(again)['counts']['overlap_replacements']==1
    manifest,files=unpack(raw);rows=json.loads(files['records.json']);rows['overlap_replacements'][0]['mapping_json']='{"original":[],"replacement":[]}'
    files['records.json']=json.dumps(rows).encode()
    with pytest.raises(LibraryError):service.preview(pack({'kind':'campaign','name':'Broken replacement'},files))
    npc=checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/characters"))[0];conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0];impact=checked(ctx[0].get(f"/api/conversations/{conv['id']}/identity-impact"))
    checked(ctx[0].request('DELETE',f"/api/conversations/{conv['id']}",json={'expected_version':conv['version'],'identity_policy':'retcon','expected_identity_etag':impact['expected_etag']}))
    restored=Portability.restore(service.backup(),tmp_path/'restored');assert restored['schema_version']==len(MIGRATIONS)


def test_unlinked_deliberate_repeat_remains_independent_input(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=True);recording,body=repeat(ctx,active,selection,other,old,turn)
    new=checked(submit(ctx,active,body['members'])[0]);assert new['id']!=turn['id']
    assert ctx[1].state.conversations.turn(turn['id'])['input_group']['revision']==1
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM overlap_replacements').fetchone()[0]==0


def test_second_link_for_already_superseded_words_rejects_without_accepting_capture(ctx):
    active,selection,other,source,old,turn=setup(ctx,paused=True);recording,body=repeat(ctx,active,selection,other,old,turn);checked(send(ctx,active,body))
    changed=ctx[1].state.conversations.turn(turn['id']);third,new_body=repeat(ctx,active,selection,other,old,changed,sequence=3)
    assert send(ctx,active,new_body).status_code==409
    assert ctx[1].state.conversations.recording(third['id'])['state']=='review'
    assert ctx[1].state.conversations.turn(turn['id'])['input_group']['revision']==2


def test_link_preserves_voice_receipts_and_explicit_retry_starts_new_attempt(ctx):
    active,selection,other,source,old,turn=setup(ctx,voice=True);clip=turn['audio_chunks'][0]
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':clip['duration_seconds'],'complete':True}))
    recording,body=repeat(ctx,active,selection,other,old,turn);result=checked(send(ctx,active,body));assert result['turn']['state']=='interrupted'
    original=ctx[1].state.conversations.turn(turn['id']);assert original['audio_chunks'][0]['playback_complete'] and original['assistant_text']==turn['assistant_text']
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{result['turn']['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    assert ctx[1].state.conversations.turn(result['turn']['id'])['attempt']==2
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT playback_complete FROM turn_audio_chunks WHERE id=?',(clip['chunk_id'],)).fetchone()[0]==1
