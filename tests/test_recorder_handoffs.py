import asyncio
import copy
import json

import pytest

from rpg_platform.library import LibraryError
from rpg_platform.database import MIGRATIONS
from rpg_platform.portability import Portability,digest,pack,unpack
from test_conversations import ctx,activate,drain,uid,assign_voice
from test_table import table,checked
from test_recording_analysis import install,capture,members,submit,wav,detailed
from test_input_corrections import second_cast


def pending(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);old=activate(ctx);install(ctx,[selection,other]);source=capture(ctx,old,session)
    current=activate(ctx,client_id=uid())
    return session,selection,other,old,source,current


def preview(ctx,active):return checked(ctx[0].get(f"/api/activations/{active['id']}/pending-recorder-sessions",params={'client_id':active['client_id']}))
def command(ctx,current):
    batch=preview(ctx,current)[0]
    return {'client_id':current['client_id'],'command_id':uid(),'recorder_client_id':batch['recorder_client_id'],'expected_etag':batch['expected_etag'],'reason':'FORBIDDEN_HANDOFF_REASON: recover this room microphone','confirm':True}
def take(ctx,current,body):return ctx[0].post(f"/api/activations/{current['id']}/take-over-recorder",json=body)


def test_original_session_handoff_preserves_sources_and_accepts_once(ctx):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current)
    tables=('recordings','recording_speakers','recording_analyses','capture_chains','capture_chain_links','microphone_streams','recording_frame_sources')
    with ctx[1].state.db.connect() as db:before={t:[tuple(r) for r in db.execute('SELECT * FROM '+t)] for t in tables}
    result=checked(take(ctx,current,body));active=result['activation'];assert result['created'] and result['currently_active'] and active['client_id']==old['client_id'] and active['id']!=old['id']
    assert result['source_recording_ids']==[source['id']] and not ctx[4].calls
    with ctx[1].state.db.connect() as db:
        assert all([tuple(r) for r in db.execute('SELECT * FROM '+t)]==values for t,values in before.items())
        assert db.execute('SELECT count(*) FROM identity_events').fetchone()[0]==0
        with pytest.raises(Exception,match='immutable'):db.execute("UPDATE recorder_handoffs SET reason='rewritten'")
    assert submit(ctx,old,members(source,[selection,other]))[0].status_code==409
    turn=checked(submit(ctx,active,members(source,[selection,other]))[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='What do you pay?\nWhere is the wagon going?' and 'FORBIDDEN_HANDOFF' not in json.dumps(ctx[4].calls)
    retry=checked(take(ctx,current,body));assert not retry['created'] and retry['activation']['id']==active['id']
    assert len(checked(ctx[0].get(f"/api/conversations/{turn['conversation_id']}/turns")))==1


def test_known_handoff_after_another_selection_does_not_reactivate_old_session(ctx):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current);first=checked(take(ctx,current,body));newer=activate(ctx,1,client_id=uid())
    again=checked(take(ctx,current,body));assert not again['currently_active'] and again['activation']['id']==first['activation']['id']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT active_id FROM coordinator_state').fetchone()[0]==newer['id']
    changed=copy.deepcopy(body);changed['reason']='Changed original command';assert take(ctx,current,changed).status_code==409
    assert take(ctx,newer,dict(body,client_id=newer['client_id'])).status_code==409


def test_distinct_initiating_clients_may_reuse_command_uuid_without_activation_collision(ctx):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current);first=checked(take(ctx,current,body))
    another=activate(ctx,client_id=uid());second_body=command(ctx,another);second_body['command_id']=body['command_id'];second=checked(take(ctx,another,second_body))
    assert first['activation']['id']!=second['activation']['id'] and second['activation']['client_id']==old['client_id']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM recorder_handoffs').fetchone()[0]==2


def test_stale_preview_and_own_pending_sources_do_not_partly_transfer(ctx):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current)
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE recordings SET review_text='Changed final ASR' WHERE id=?",(source['id'],))
    assert take(ctx,current,body).status_code==409
    body=command(ctx,current);own=capture(ctx,current,session);assert take(ctx,current,body).status_code==409
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM recorder_handoffs').fetchone()[0]==0
        assert db.execute('SELECT active_id FROM coordinator_state').fetchone()[0]==current['id']
    checked(ctx[0].post(f"/api/activations/{current['id']}/recordings/{own['id']}/discard",json={'client_id':current['client_id']}));assert checked(take(ctx,current,body))['created']


def test_handoff_waits_for_actual_original_worker_then_failed_source_can_retry(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);old=activate(ctx);install(ctx,[selection,other])
    gate=asyncio.Event();started=asyncio.Event()
    async def blocked(path,language='en'):
        started.set();await gate.wait();return detailed()
    ctx[5].transcribe_detailed=blocked
    metadata={'table_session_id':session['id'],'sequence':1,'source':'manual','multi_speaker':True,'chain_id':uid(),'previous_sequence':None}
    source=checked(ctx[0].post(f"/api/activations/{old['id']}/recordings",params={'client_id':old['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=wav()))
    async def wait_started():await asyncio.wait_for(started.wait(),3)
    ctx[0].portal.call(wait_started);current=activate(ctx,client_id=uid());body=command(ctx,current)
    assert source['id'] in ctx[1].state.coordinator.recording_tasks and take(ctx,current,body).status_code==409
    ctx[0].portal.call(gate.set)
    async def finish():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(finish);assert ctx[1].state.conversations.recording(source['id'])['state']=='failed'
    body=command(ctx,current);active=checked(take(ctx,current,body))['activation']
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{source['id']}/retry",json={'client_id':active['client_id']}));ctx[0].portal.call(finish)
    assert ctx[1].state.conversations.recording(source['id'])['state']=='review'


def test_failed_new_activation_rolls_back_handoff_and_original_controller(ctx,monkeypatch):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current);store=ctx[1].state.conversations;original=store.activate
    def fail(request,**kwargs):
        original(request,**kwargs);raise LibraryError(409,'Injected switch failure')
    monkeypatch.setattr(store,'activate',fail)
    assert take(ctx,current,body).status_code==409
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT active_id FROM coordinator_state').fetchone()[0]==current['id']
        assert db.execute('SELECT count(*) FROM recorder_handoffs').fetchone()[0]==0


def test_handoff_packages_preserve_scope_after_source_acceptance_restore_and_delete(ctx,tmp_path):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current);active=checked(take(ctx,current,body))['activation'];checked(submit(ctx,active,members(source,[selection,other]))[0]);drain(ctx)
    service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=service.export(ctx[2][0]['campaign_id']);assert service.preview(raw)['counts']['recorder_handoffs']==1
    imported=service.apply_import(raw,digest(raw));assert service.preview(service.export(imported['campaign_id']))['counts']['recorder_handoffs']==1
    manifest,files=unpack(raw);rows=json.loads(files['records.json']);rows['recorder_handoffs'][0]['recorder_client_id']=uid();files['records.json']=json.dumps(rows).encode()
    with pytest.raises(LibraryError):service.preview(pack({'kind':'campaign','name':'Broken handoff'},files))
    npc=checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/characters"))[0];conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0];impact=checked(ctx[0].get(f"/api/conversations/{conv['id']}/identity-impact"))
    checked(ctx[0].request('DELETE',f"/api/conversations/{conv['id']}",json={'expected_version':conv['version'],'identity_policy':'retcon','expected_identity_etag':impact['expected_etag']}));assert Portability.restore(service.backup(),tmp_path/'restored')['schema_version']==len(MIGRATIONS)


def test_handoff_preserves_missing_chain_and_new_capture_cannot_overtake_it(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);old=activate(ctx);install(ctx,[selection,other])
    first=capture(ctx,old,session);later=capture(ctx,old,session,sequence=3,previous_sequence=2);assert later['source_recovery']['state']=='missing_predecessor'
    current=activate(ctx,client_id=uid());active=checked(take(ctx,current,command(ctx,current)))['activation']
    checked(submit(ctx,active,members(first,[selection,other]))[0]);drain(ctx)
    held=ctx[1].state.conversations.recording(later['id']);assert held['source_recovery']['missing_sequences']==[2]
    assert submit(ctx,active,members(held,[selection,other]))[0].status_code==409
    newer=capture(ctx,active,session,sequence=4)
    assert newer['source_recovery']['state']=='earlier_capture_unresolved' and submit(ctx,active,members(newer,[selection,other]))[0].status_code==409


def test_other_conversation_sources_are_not_listed_or_transferred(ctx):
    session,selection,other,old,source,current=pending(ctx);body=command(ctx,current);foreign=activate(ctx,1,client_id=current['client_id'],sequence=2)
    assert preview(ctx,foreign)==[] and take(ctx,foreign,body).status_code==409


def test_handoff_keeps_published_profile_and_assigned_voice_without_opening_dialogue(ctx):
    assign_voice(ctx);session,selection,other,old,source,current=pending(ctx);result=checked(take(ctx,current,command(ctx,current)))
    before=copy.deepcopy(old['config']);after=copy.deepcopy(result['activation']['config'])
    # A fresh activation gets a fresh prospective speech job, while the actual
    # voice revision/reference/settings and published profile remain identical.
    before['voice'].pop('job_id');after['voice'].pop('job_id');assert before==after and after['voice']
    assert not ctx[4].calls and checked(ctx[0].get(f"/api/conversations/{old['conversation_id']}/turns"))==[]


def test_recovered_backlog_blocks_new_capture_but_failed_predecessor_can_retry(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);old=activate(ctx);install(ctx,[selection,other]);first=capture(ctx,old,session)
    with ctx[1].state.library.transaction() as db:db.execute("UPDATE recordings SET state='failed',error='Previous local operation failed' WHERE id=?",(first['id'],))
    for sequence in range(2,6):capture(ctx,old,session,sequence=sequence)
    current=activate(ctx,client_id=uid());result=checked(take(ctx,current,command(ctx,current)));active=result['activation'];assert len(result['source_recording_ids'])==5
    metadata={'table_session_id':session['id'],'sequence':6,'source':'manual','multi_speaker':True,'chain_id':uid(),'previous_sequence':None}
    assert ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=wav()).status_code==429
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{first['id']}/retry",json={'client_id':active['client_id']}))
    assert len(ctx[1].state.coordinator.recording_tasks)<=ctx[1].state.settings.turn_queue_limit
    async def finish():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(finish);assert ctx[1].state.conversations.recording(first['id'])['state']=='review'
    assert not ctx[4].calls
