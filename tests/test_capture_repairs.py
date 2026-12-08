import asyncio
import copy
import json

import pytest

from rpg_platform.database import MIGRATIONS
from rpg_platform.library import LibraryError
from rpg_platform.portability import Portability,digest,pack,unpack
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_input_corrections import second_cast
from test_recording_analysis import capture,install,members,submit,wav
from test_reply_sources import settings,answer


def setup(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);settings(ctx,active,'paused')
    original=ctx[5].transcribe_detailed
    async def fail(path,language='en'):raise RuntimeError('No usable source words recognized.')
    ctx[5].transcribe_detailed=fail;old=capture(ctx,active,session);ctx[5].transcribe_detailed=original
    assert old['state']=='failed' and not old.get('analysis')
    return session,selection,other,active,old


def repair(ctx,active,session,old,sequence=2):
    return capture(ctx,active,session,sequence=sequence,repair={'recording_id':old['id'],'reason':'FORBIDDEN_REPAIR_INTENT','confirm':True})


def body(ctx,active,new,selections):
    preview=checked(ctx[0].get(f"/api/activations/{active['id']}/recordings/{new['id']}/repair-source",params={'client_id':active['client_id']}))
    return {'client_id':active['client_id'],'command_id':uid(),'original_recording_id':preview['original_recording_id'],'expected_etag':preview['expected_etag'],'members':members(new,selections),'reason':'FORBIDDEN_WHOLE_REPLACEMENT_REASON','confirm':True}


def replace(ctx,active,payload):return ctx[0].post(f"/api/activations/{active['id']}/capture-replacements",json=payload)


def test_zero_word_original_is_retained_and_complete_repetition_is_accepted_once(ctx):
    session,a,b,active,old=setup(ctx);new=repair(ctx,active,session,old);assert new['repair_for']==old['id'] and new['source_recovery']['state']=='earlier_capture_unresolved'
    assert submit(ctx,active,members(new,[a,b]))[0].status_code==409
    with ctx[1].state.db.connect() as db:raw=(ctx[1].state.settings.data_dir/db.execute('SELECT input_path FROM recordings WHERE id=?',(old['id'],)).fetchone()[0]).read_bytes()
    payload=body(ctx,active,new,[a,b]);result=checked(replace(ctx,active,payload));assert result['created'] and result['turn']['state']=='queued'
    assert ctx[1].state.conversations.recording(old['id'])['state']=='cancelled' and not ctx[4].calls
    checked(answer(ctx,active)[0]);drain(ctx);assert ctx[4].calls[-1][2]=='What do you pay?\nWhere is the wagon going?' and 'FORBIDDEN_' not in json.dumps(ctx[4].calls)
    replay=checked(replace(ctx,active,payload));assert not replay['created'] and replay['turn']['id']==result['turn']['id']
    sources=checked(ctx[0].get(f"/api/activations/{active['id']}/turns/{result['turn']['id']}/source-analyses",params={'client_id':active['client_id']}));assert sources[-1]['whole_source_superseded'] and sources[-1]['recording_id']==old['id']
    assert ctx[0].get(f"/api/activations/{active['id']}/recordings/{old['id']}/source-audio",params={'client_id':active['client_id']}).content==raw
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM conversation_turns').fetchone()[0]==2 # reviewed input + explicit reply envelope
        assert db.execute('SELECT count(*) FROM capture_replacements').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM recording_analyses WHERE recording_id=?',(old['id'],)).fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM identity_events WHERE source_turn_id!=?',(result['turn']['id'],)).fetchone()[0]==0
        with pytest.raises(Exception,match='immutable'):db.execute("UPDATE capture_repair_intents SET reason='rewritten'")
    resumed=activate(ctx,client_id=uid())
    assert ctx[0].get(f"/api/activations/{resumed['id']}/recordings/{old['id']}/source-audio",params={'client_id':resumed['client_id']}).content==raw


def test_stale_or_incomplete_replacement_rolls_back_original_and_bindings(ctx):
    session,a,b,active,old=setup(ctx);new=repair(ctx,active,session,old);payload=body(ctx,active,new,[a,b])
    incomplete=copy.deepcopy(payload);incomplete['members']=incomplete['members'][:1];assert replace(ctx,active,incomplete).status_code==422
    assert ctx[1].state.conversations.recording(old['id'])['state']=='failed'
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE recordings SET error='Changed final operation result' WHERE id=?",(old['id'],))
    assert replace(ctx,active,payload).status_code==409
    assert ctx[1].state.conversations.recording(old['id'])['state']=='failed' and ctx[1].state.conversations.recording(new['id'])['state']=='review'
    with ctx[1].state.db.connect() as db:assert not db.execute('SELECT * FROM capture_replacements').fetchall()


def test_single_extra_repair_slot_does_not_allow_unbounded_capture_bypass(ctx):
    session,a,b,active,old=setup(ctx)
    for sequence in range(2,6):capture(ctx,active,session,sequence=sequence)
    new=repair(ctx,active,session,old,sequence=6);assert new['state']=='review'
    metadata={'table_session_id':session['id'],'sequence':7,'source':'manual','multi_speaker':True,'chain_id':uid(),'previous_sequence':None,'repair':{'recording_id':old['id'],'reason':'Another recovery','confirm':True}}
    response=ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=wav());assert response.status_code in {409,429}
    metadata.pop('repair');assert ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=wav()).status_code==429
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM capture_repair_intents').fetchone()[0]==1
    assert len(ctx[1].state.coordinator.recording_tasks)<=ctx[1].state.settings.turn_queue_limit


def test_selected_repair_remains_reachable_beyond_the_pending_window(ctx):
    session,a,b,active,old=setup(ctx)
    normal=ctx[5].transcribe_detailed
    async def fail(path,language='en'):raise RuntimeError('No usable words.')
    ctx[5].transcribe_detailed=fail
    for i in range(2,13):capture(ctx,active,session,sequence=i)
    ctx[5].transcribe_detailed=normal;new=repair(ctx,active,session,old,sequence=13)
    state=checked(ctx[0].get('/api/coordinator/state',params={'client_id':active['client_id'],'recording_id':new['id']}))
    assert len(state['recordings'])==11 and any(r['id']==new['id'] for r in state['recordings'])
    assert checked(ctx[0].get('/api/coordinator/state',params={'client_id':uid(),'recording_id':new['id']}))['recordings']==[]


def test_full_backlog_saves_recovery_durably_then_accepts_repetition_in_its_source_position(ctx):
    session,a,b,active,old=setup(ctx);waiting=[capture(ctx,active,session,sequence=i) for i in range(2,6)]
    new=repair(ctx,active,session,old,sequence=6);payload=body(ctx,active,new,[a,b]);result=checked(replace(ctx,active,payload))
    assert result['held'] and result['reservation_id'] and not result.get('turn')
    assert ctx[1].state.conversations.recording(old['id'])['state']=='cancelled' and ctx[1].state.conversations.recording(new['id'])['state']=='review'
    again=checked(replace(ctx,active,payload));assert again['reservation_id']==result['reservation_id'] and not again['created']
    for source in waiting:
        checked(submit(ctx,active,members(source,[a,b]))[0]);checked(answer(ctx,active)[0]);drain(ctx)
    # This explicit commit is the replacement's first accepted identity/name
    # event. It stays after every physically earlier received contribution.
    committed=checked(ctx[0].post(f"/api/activations/{active['id']}/capture-recoveries/{result['reservation_id']}/commit",json={'client_id':active['client_id']}))
    assert committed['turn']['state']=='queued' and committed['turn']['input_group']
    checked(answer(ctx,active)[0]);drain(ctx);assert len(ctx[4].calls)==5
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM capture_replacements').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM capture_recovery_reservations').fetchone()[0]==1


def test_several_failed_originals_can_be_repaired_without_reserved_draft_deadlock(ctx):
    session,a,b,active,first=setup(ctx);normal=ctx[5].transcribe_detailed
    async def fail(path,language='en'):raise RuntimeError('No usable words.')
    ctx[5].transcribe_detailed=fail;second=capture(ctx,active,session,sequence=2);ctx[5].transcribe_detailed=normal
    repeat_first=repair(ctx,active,session,first,sequence=3);saved_first=checked(replace(ctx,active,body(ctx,active,repeat_first,[a,b])));assert saved_first['held']
    assert checked(ctx[0].get('/api/coordinator/state',params={'client_id':active['client_id']}))['pending_capture_count']==0
    repeat_second=repair(ctx,active,session,second,sequence=4);saved_second=checked(replace(ctx,active,body(ctx,active,repeat_second,[a,b])));assert saved_second['held']
    for saved in (saved_first,saved_second):
        committed=checked(ctx[0].post(f"/api/activations/{active['id']}/capture-recoveries/{saved['reservation_id']}/commit",json={'client_id':active['client_id']}));assert committed['turn']
        checked(answer(ctx,active)[0]);drain(ctx)
    assert len(ctx[4].calls)==2


def test_fresh_recording_can_supersede_a_saved_attempt_for_the_same_original(ctx):
    session,a,b,active,old=setup(ctx);earlier=capture(ctx,active,session,sequence=2)
    first=repair(ctx,active,session,old,sequence=3);saved=checked(replace(ctx,active,body(ctx,active,first,[a,b])));assert saved['held']
    second=repair(ctx,active,session,old,sequence=4);proposal=body(ctx,active,second,[a,b])
    preview=checked(ctx[0].get(f"/api/activations/{active['id']}/recordings/{second['id']}/repair-source",params={'client_id':active['client_id']}));assert preview['reservation_id']==saved['reservation_id']
    proposal['supersedes_reservation_id']=preview['reservation_id'];new_saved=checked(replace(ctx,active,proposal));assert new_saved['held']
    assert ctx[1].state.conversations.recording(first['id'])['state']=='cancelled'
    checked(submit(ctx,active,members(earlier,[a,b]))[0]);checked(answer(ctx,active)[0]);drain(ctx)
    commit=f"/api/activations/{active['id']}/capture-recoveries/{new_saved['reservation_id']}/commit";assert checked(ctx[0].post(commit,json={'client_id':active['client_id']}))['turn']
    store=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=store.export(ctx[2][0]['campaign_id']);assert store.preview(raw)['counts']['capture_recovery_reservations']==2


def test_unrelated_missing_predecessor_cannot_be_waived_by_whole_replacement(ctx):
    session,a,b,active,old=setup(ctx);new=capture(ctx,active,session,sequence=3,previous_sequence=2,repair={'recording_id':old['id'],'reason':'Repeat missing words','confirm':True});payload=body(ctx,active,new,[a,b])
    result=checked(replace(ctx,active,payload));assert result['held'] and not result.get('turn')
    assert ctx[1].state.conversations.recording(new['id'])['source_recovery']['missing_sequences']==[2]
    again=checked(ctx[0].post(f"/api/activations/{active['id']}/capture-recoveries/{result['reservation_id']}/commit",json={'client_id':active['client_id']}));assert again['held'] and not ctx[4].calls


def test_saved_recovery_survives_resume_and_commit_retries_without_earlier_name_events(ctx):
    session,a,b,active,old=setup(ctx);earlier=capture(ctx,active,session,sequence=2);new=repair(ctx,active,session,old,sequence=3);payload=body(ctx,active,new,[a,b]);result=checked(replace(ctx,active,payload));assert result['held']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM identity_events').fetchone()[0]==0
    resumed=activate(ctx,client_id=active['client_id'],sequence=2)
    known=checked(replace(ctx,active,payload));assert known['reservation_id']==result['reservation_id'] and not known['created']
    checked(submit(ctx,resumed,members(earlier,[a,b]))[0]);checked(answer(ctx,resumed)[0]);drain(ctx)
    path=f"/api/activations/{resumed['id']}/capture-recoveries/{result['reservation_id']}/commit";accepted=checked(ctx[0].post(path,json={'client_id':active['client_id']}));assert accepted['created']
    repeated=checked(ctx[0].post(path,json={'client_id':active['client_id']}));assert not repeated['created'] and repeated['turn']['id']==accepted['turn']['id']


@pytest.mark.parametrize('introduction,name',[('My name is Mira.','Mira'),('Meu nome é João.','João')])
def test_reserved_introduction_is_not_known_before_commit_or_in_earlier_headers(ctx,introduction,name):
    session,a,b,active,old=setup(ctx);earlier=capture(ctx,active,session,sequence=2);new=repair(ctx,active,session,old,sequence=3)
    payload=body(ctx,active,new,[a,b]);payload['members'][0]['text']=introduction # explicit GM transcript correction
    held=checked(replace(ctx,active,payload));assert held['held']
    with ctx[1].state.db.connect() as db:assert db.execute("SELECT count(*) FROM identity_events WHERE kind='self_introduction'").fetchone()[0]==0
    first=checked(submit(ctx,active,members(earlier,[a,b]))[0]);checked(answer(ctx,active)[0]);drain(ctx)
    assert name not in json.dumps(ctx[4].calls,ensure_ascii=False)
    accepted=checked(ctx[0].post(f"/api/activations/{active['id']}/capture-recoveries/{held['reservation_id']}/commit",json={'client_id':active['client_id']}))['turn']
    assert any((m['public'].get('name_known_to_npc') or {}).get('value')==name for m in accepted['input_group']['members'])
    earlier_view=ctx[1].state.conversations.turn(first['id']);assert all(not m['public'].get('name_known_to_npc') for m in earlier_view['input_group']['members'])


def test_stale_saved_casting_requires_an_explicit_reservation_revision(ctx):
    session,a,b,active,old=setup(ctx);earlier=capture(ctx,active,session,sequence=2);new=repair(ctx,active,session,old,sequence=3);payload=body(ctx,active,new,[a,b]);reserved=checked(replace(ctx,active,payload))
    checked(submit(ctx,active,members(earlier,[a,b]))[0]);checked(answer(ctx,active)[0]);drain(ctx)
    roster=checked(ctx[0].get(f"/api/campaigns/{ctx[2][0]['campaign_id']}/table-roster"));cast=next(c for c in roster['castings'] if c['id']==a['casting_id'])
    checked(ctx[0].put(f"/api/table-sessions/{session['id']}/castings/{cast['id']}",json={'expected_version':cast['version'],'player_character_id':cast['player_character_id'],'role':'player_character'}))
    commit=f"/api/activations/{active['id']}/capture-recoveries/{reserved['reservation_id']}/commit";assert ctx[0].post(commit,json={'client_id':active['client_id']}).status_code==409
    newer={**a,'expected_casting_version':2};revised=body(ctx,active,new,[newer,b]);revised['supersedes_reservation_id']=reserved['reservation_id'];accepted=checked(replace(ctx,active,revised));assert accepted['turn']['input_group']
    assert ctx[0].post(commit,json={'client_id':active['client_id']}).status_code==409
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM capture_recovery_reservations').fetchone()[0]==2


def test_wrong_conversation_or_nested_repair_is_rejected_before_source_file_write(ctx):
    session,a,b,active,old=setup(ctx);new=repair(ctx,active,session,old)
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{new['id']}/discard",json={'client_id':active['client_id']}))
    metadata={'table_session_id':session['id'],'sequence':3,'source':'manual','multi_speaker':True,'repair':{'recording_id':new['id'],'reason':'Nested attempt','confirm':True}}
    before=list((ctx[1].state.settings.data_dir/'assets/input-audio').iterdir());response=ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=wav());assert response.status_code==409
    assert list((ctx[1].state.settings.data_dir/'assets/input-audio').iterdir())==before
    foreign=activate(ctx,1,client_id=active['client_id'],sequence=2);assert ctx[0].get(f"/api/activations/{foreign['id']}/recordings/{new['id']}/repair-source",params={'client_id':active['client_id']}).status_code==409


def test_whole_recovery_packages_import_reexport_restore_and_delete(ctx,tmp_path):
    session,a,b,active,old=setup(ctx);new=repair(ctx,active,session,old);checked(replace(ctx,active,body(ctx,active,new,[a,b])))
    service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=service.export(ctx[2][0]['campaign_id']);assert service.preview(raw)['counts']['capture_replacements']==1
    imported=service.apply_import(raw,digest(raw));assert service.preview(service.export(imported['campaign_id']))['counts']['capture_replacements']==1
    manifest,files=unpack(raw);rows=json.loads(files['records.json']);rows['capture_replacements'][0]['original_snapshot_json']='{}';files['records.json']=json.dumps(rows).encode()
    with pytest.raises(LibraryError):service.preview(pack({'kind':'campaign','name':'Broken whole source'},files))
    npc=checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/characters"))[0];conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0];impact=checked(ctx[0].get(f"/api/conversations/{conv['id']}/identity-impact"))
    checked(ctx[0].request('DELETE',f"/api/conversations/{conv['id']}",json={'expected_version':conv['version'],'identity_policy':'retcon','expected_identity_etag':impact['expected_etag']}));assert Portability.restore(service.backup(),tmp_path/'restored')['schema_version']==len(MIGRATIONS)


def test_held_recovery_can_commit_after_import_and_original_recorder_handoff(ctx):
    session,a,b,active,old=setup(ctx);earlier=capture(ctx,active,session,sequence=2);new=repair(ctx,active,session,old,sequence=3);assert checked(replace(ctx,active,body(ctx,active,new,[a,b])))['held']
    service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=service.export(ctx[2][0]['campaign_id']);imported=service.apply_import(raw,digest(raw));assert service.preview(service.export(imported['campaign_id']))['counts']['capture_recovery_reservations']==1
    npc=next(c for c in checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/characters")) if c['name']=='Gundren');conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0]
    current=checked(ctx[0].post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}))
    previews=checked(ctx[0].get(f"/api/activations/{current['id']}/pending-recorder-sessions",params={'client_id':current['client_id']}));batch=previews[0]
    resumed=checked(ctx[0].post(f"/api/activations/{current['id']}/take-over-recorder",json={'client_id':current['client_id'],'command_id':uid(),'recorder_client_id':batch['recorder_client_id'],'expected_etag':batch['expected_etag'],'reason':'Resume imported source review','confirm':True}))['activation']
    with ctx[1].state.db.connect() as db:
        row=db.execute('SELECT * FROM capture_recovery_reservations WHERE conversation_id=?',(conv['id'],)).fetchone();proposed=json.loads(row['proposed_group_json']);rid=row['id']
        previous=db.execute("SELECT id FROM recordings WHERE conversation_id=? AND state='review' AND id!=? ORDER BY created_at,id",(conv['id'],row['recording_id'])).fetchone()[0]
    source=ctx[1].state.conversations.recording(previous);selections=[m['attribution'] for m in proposed['members']];assert selections[0]['casting_id'] in source['speaker']['capture']['casting_versions']
    checked(submit(ctx,resumed,members(source,selections))[0]);checked(answer(ctx,resumed)[0]);drain(ctx)
    result=checked(ctx[0].post(f"/api/activations/{resumed['id']}/capture-recoveries/{rid}/commit",json={'client_id':resumed['client_id']}));assert result['created'] and result['turn']['input_group']
    assert service.preview(service.export(imported['campaign_id']))['counts']['capture_replacements']==1
