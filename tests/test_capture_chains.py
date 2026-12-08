import asyncio
import copy
import json

from rpg_platform.portability import Portability,digest
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_input_corrections import second_cast
from test_recording_analysis import wav,install,members,submit,detailed


def upload(ctx,active,session,sequence,chain=None,previous=None,origin=None):
    metadata={'table_session_id':session['id'],'sequence':sequence,'source':'upload','multi_speaker':True}
    if chain:metadata.update(chain_id=chain,previous_sequence=previous)
    response=ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata),**({'origin_activation_id':origin} if origin else {})},content=wav())
    if response.status_code>=300:return response
    result=response.json()
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait)
    return ctx[1].state.conversations.recording(result['id'])


def decide(ctx,active,recording,action,**extra):
    fresh=ctx[1].state.conversations.recording(recording['id'])
    body={'client_id':active['client_id'],'command_id':uid(),'action':action,'expected_etag':fresh['source_recovery']['expected_etag'],'reason':'GM reviewed missing or delayed source.','confirm':True,**extra}
    path=f"/api/activations/{active['id']}/recordings/{recording['id']}/recover-source"
    return ctx[0].post(path,json=body),body,path


def reviewed(recording,selections):
    values=members(recording,selections);event=recording['source_recovery'].get('recovery_event_id')
    if event:
        for value in values:value['source']['recovery_event_id']=event
    return values


def test_missing_upload_is_held_even_if_later_http_finishes_first_then_recovers_original_order(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    b=upload(ctx,active,session,20,chain,10)
    assert b['source_recovery']['state']=='missing_predecessor' and b['source_recovery']['missing_sequences']==[10]
    result,_=submit(ctx,active,members(b,[selection,other]));assert result.status_code==409
    assert not ctx[4].calls
    a=upload(ctx,active,session,10,chain)
    b=ctx[1].state.conversations.recording(b['id']);assert b['source_recovery']['state']=='earlier_capture_unresolved'
    checked(submit(ctx,active,members(a,[selection,other])+members(b,[selection,other]))[0]);drain(ctx)
    assert len(ctx[4].calls)==1
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM recording_group_sources').fetchone()[0]==2


def test_missing_transitive_predecessor_is_not_hidden_by_arriving_middle_packet(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    c=upload(ctx,active,session,30,chain,20);upload(ctx,active,session,20,chain,10)
    c=ctx[1].state.conversations.recording(c['id']);assert c['source_recovery']['missing_sequences']==[10]
    result,_=submit(ctx,active,members(c,[selection,other]));assert result.status_code==409


def test_acknowledged_gap_does_not_authorize_late_packet_until_explicit_current_recovery(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    b=upload(ctx,active,session,20,chain,10)
    response,body,path=decide(ctx,active,b,'gap_acknowledged');event=checked(response)['event_id']
    assert checked(ctx[0].post(path,json=body))['event_id']==event
    assert ctx[0].post(path,json=body|{'reason':'Different intent'}).status_code==409
    b=ctx[1].state.conversations.recording(b['id']);assert b['source_recovery']['eligible']
    checked(submit(ctx,active,reviewed(b,[selection,other]))[0]);drain(ctx)
    # A name from delayed audio must not become earlier NPC knowledge.
    async def intro(path,language='en'):
        data=detailed()
        for word,text in zip(data['words'][:4],['My',' name',' is',' Mira.']):word['text']=text
        data['text']=''.join(w['text'] for w in data['words']);return data
    ctx[5].transcribe_detailed=intro
    a=upload(ctx,active,session,10,chain);assert a['source_recovery']['late'] and not a['source_recovery']['eligible']
    assert submit(ctx,active,members(a,[selection,other]))[0].status_code==409
    response,_,_=decide(ctx,active,a,'late_as_current');checked(response)
    a=ctx[1].state.conversations.recording(a['id']);assert a['source_recovery']['state']=='recovered_as_current'
    assert submit(ctx,active,members(a,[selection,other]))[0].status_code==409 # explicit binding required
    checked(submit(ctx,active,reviewed(a,[selection,other]))[0]);drain(ctx)
    assert ctx[4].calls[-1][0]['group_utterances'][0]['speaker']['name_known_to_npc']['value']=='Mira'
    assert all(not part['speaker']['name_known_to_npc'] for h in ctx[4].calls[-1][1] for part in h['group_utterances'])
    assert 'PRIVATE_' not in json.dumps(ctx[4].calls)
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'])
    packages.apply_import(raw,digest(raw))
    with ctx[1].state.db.connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_forks_foreign_chains_and_stale_previews_are_rejected_without_orphan_audio(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    b=upload(ctx,active,session,20,chain,10);root=ctx[1].state.settings.data_dir/'assets/input-audio';before=set(root.iterdir())
    fork=upload(ctx,active,session,30,chain,10);assert fork.status_code==409 and set(root.iterdir())==before
    etag=b['source_recovery']['expected_etag'];upload(ctx,active,session,10,chain)
    response,_,_=decide(ctx,active,b,'gap_acknowledged',expected_etag=etag);assert response.status_code==409
    other_active=activate(ctx,1,active['client_id'],2)
    assert upload(ctx,other_active,session,40,chain,20).status_code==422


def test_legacy_multi_capture_requires_explicit_order_confirmation_and_event_binding(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other])
    old=upload(ctx,active,session,10);assert old['source_recovery']['state']=='legacy_order_review'
    assert submit(ctx,active,members(old,[selection,other]))[0].status_code==409
    checked(decide(ctx,active,old,'legacy_order_confirmed')[0]);old=ctx[1].state.conversations.recording(old['id'])
    assert submit(ctx,active,members(old,[selection,other]))[0].status_code==409
    checked(submit(ctx,active,reviewed(old,[selection,other]))[0]);drain(ctx)


def test_current_recovery_stays_before_future_captures_in_the_same_activation(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    b=upload(ctx,active,session,20,chain,10);checked(decide(ctx,active,b,'gap_acknowledged')[0])
    b=ctx[1].state.conversations.recording(b['id']);checked(submit(ctx,active,reviewed(b,[selection,other]))[0]);drain(ctx)
    a=upload(ctx,active,session,10,chain);checked(decide(ctx,active,a,'late_as_current',reason='PRIVATE_RECOVERY_REASON')[0])
    a=ctx[1].state.conversations.recording(a['id']);checked(submit(ctx,active,reviewed(a,[selection,other]))[0]);drain(ctx)
    c=upload(ctx,active,session,30,chain,20);assert c['source_recovery']['eligible']
    checked(submit(ctx,active,reviewed(c,[selection,other]))[0]);drain(ctx)
    assert 'PRIVATE_' not in json.dumps(ctx[4].calls)


def test_recovery_does_not_skip_other_received_unresolved_captures(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    b=upload(ctx,active,session,20,chain,10);checked(decide(ctx,active,b,'gap_acknowledged')[0])
    a=upload(ctx,active,session,10,chain);checked(decide(ctx,active,a,'late_as_current')[0])
    a=ctx[1].state.conversations.recording(a['id']);assert not a['source_recovery']['eligible'] and b['id'] in a['source_recovery']['blocked_recording_ids']
    b=ctx[1].state.conversations.recording(b['id']);checked(submit(ctx,active,reviewed(b,[selection,other]))[0]);drain(ctx)
    a=ctx[1].state.conversations.recording(a['id']);assert a['source_recovery']['eligible']


def test_restored_upload_uses_original_chain_activation_and_portable_current_recovery(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);chain=uid()
    b=upload(ctx,active,session,20,chain,10);checked(decide(ctx,active,b,'gap_acknowledged')[0])
    b=ctx[1].state.conversations.recording(b['id']);checked(submit(ctx,active,reviewed(b,[selection,other]))[0]);drain(ctx)
    resumed=activate(ctx,0,active['client_id'],2)
    a=upload(ctx,resumed,session,10,chain,origin=active['id']);assert a['source_recovery']['late']
    checked(decide(ctx,resumed,a,'late_as_current')[0]);a=ctx[1].state.conversations.recording(a['id'])
    checked(submit(ctx,resumed,reviewed(a,[selection,other]))[0]);drain(ctx)
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'])
    packages.apply_import(raw,digest(raw))
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT activation_id FROM capture_chains WHERE id=?',(chain,)).fetchone()[0]==active['id']
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
