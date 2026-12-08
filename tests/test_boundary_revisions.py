import copy,json,sqlite3
import pytest
from test_conversations import ctx,activate,drain,uid,assign_voice
from test_table import table,checked
from test_input_corrections import second_cast
from test_recording_analysis import install,capture,members,submit,detailed
from test_reply_sources import settings,answer
from rpg_platform.portability import Portability,digest,unpack,pack
from rpg_platform.library import LibraryError

def revise(ctx,active,turn,contributions,command=None):
    body={'client_id':active['client_id'],'command_id':command or uid(),'expected_attempt':turn['attempt'],'expected_group_revision':turn['input_group']['revision'],'members':contributions,'reason':'PRIVATE_BOUNDARY_REASON','confirm_retcon':True}
    return ctx[0].post(f"/api/activations/{active['id']}/input-groups/{turn['id']}/revise-boundaries",json=body),body

def split(contribution,point,new_selection=None):
    words=contribution['source']['word_ids'];index=words.index(point)
    a={**copy.deepcopy(contribution),'source':{**contribution['source'],'word_ids':words[:index]}}
    b={**copy.deepcopy(contribution),'id':uid(),'source':{**contribution['source'],'word_ids':words[index:]}}
    if new_selection:b['attribution']=new_selection
    return a,b

def setup(ctx,paused=False,voice=False):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session)
    if voice:assign_voice(ctx)
    active=activate(ctx);install(ctx,[selection,selection])
    async def transcript(path,language='en'):
        value=detailed();value['words'][0]['text']='My';value['words'][1]['text']=' name';value['words'][2]['text']=' is';value['words'][3]['text']=' Mira.';value['text']=''.join(w['text'] for w in value['words']);return value
    ctx[5].transcribe_detailed=transcript
    if paused:settings(ctx,active,'paused')
    recording=capture(ctx,active,session);contributions=members(recording,[selection,selection]);turn=checked(submit(ctx,active,contributions)[0])
    if not paused:drain(ctx)
    return active,selection,other,recording,contributions,ctx[1].state.conversations.turn(turn['id'])

def test_accepted_split_and_merge_keep_words_heard_evidence_and_name_subjects(ctx):
    active,selection,other,recording,old,turn=setup(ctx);original_reply=turn['assistant_text'];calls=len(ctx[4].calls)
    a,b=split(old[0],3,other);a['text']='My name is';b['text']='Mira.';last={**old[1],'attribution':other};proposed=[a,b,last]
    response,body=revise(ctx,active,turn,proposed);changed=checked(response)['turn']
    assert changed['input_group']['revision']==2 and changed['state']=='interrupted' and changed['assistant_text']==original_reply and len(ctx[4].calls)==calls
    assert [i for m in changed['input_group']['members'] for s in m['source']['contributions'] for i in s['source']['word_ids']]==list(range(9))
    assert all(m['public'].get('name_known_to_npc') is None for m in changed['input_group']['members'])
    assert checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups/{turn['id']}/revise-boundaries",json=body))['created'] is False
    assert ctx[0].post(f"/api/activations/{active['id']}/input-groups/{turn['id']}/correct",json=body).status_code==409
    merged={**a,'text':'My name is Mira.','source':{**a['source'],'word_ids':[0,1,2,3]}}
    changed=checked(revise(ctx,active,changed,[merged,last])[0])['turn'];assert changed['input_group']['revision']==3
    assert changed['input_group']['members'][0]['public']['name_known_to_npc']['value']=='Mira'
    assert changed['input_group']['members'][1]['public'].get('name_known_to_npc') is None
    checked(answer(ctx,active)[0]);drain(ctx);assert 'PRIVATE_' not in json.dumps(ctx[4].calls)
    with ctx[1].state.db.connect() as db:
        rows=list(db.execute('SELECT * FROM input_boundary_revisions ORDER BY revision'));assert len(rows)==2
        first=json.loads(rows[0]['mapping_json']);assert first[0]['parts']==[{'before_id':old[0]['id'],'word_ids':[0,1,2]}] and first[1]['parts']==[{'before_id':old[0]['id'],'word_ids':[3]}]
        assert db.execute('SELECT sum(accepted_count) FROM npc_contacts').fetchone()[0]==2
        with pytest.raises(sqlite3.IntegrityError,match='immutable'):db.execute("UPDATE input_boundary_revisions SET mapping_json='[]'")

@pytest.mark.parametrize('bad',['drop','reorder','foreign_source','extra_typed'])
def test_bad_boundary_revision_rolls_back_original_input_and_acquaintance(ctx,bad):
    active,selection,other,recording,old,turn=setup(ctx);a,b=split(old[0],2);a['text']='My name';b['text']='is Mira.';proposed=[a,b,old[1]]
    if bad=='drop':proposed=proposed[1:]
    if bad=='reorder':proposed=[b,a,old[1]]
    if bad=='foreign_source':proposed[0]['source']['analysis_id']=uid()
    if bad=='extra_typed':proposed.append({'id':uid(),'text':'Invented extra statement.','role':'gm_narration'})
    assert revise(ctx,active,turn,proposed)[0].status_code==422
    current=ctx[1].state.conversations.turn(turn['id']);assert current['input_group']['revision']==1 and current['user_text']==turn['user_text'] and current['assistant_text']==turn['assistant_text']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM input_boundary_revisions').fetchone()[0]==0

def test_boundary_edit_of_unstarted_group_preserves_queue_and_frozen_casting(ctx):
    active,selection,other,recording,old,turn=setup(ctx,paused=True)
    roster=checked(ctx[0].get(f"/api/campaigns/{ctx[2][0]['campaign_id']}/table-roster"));cast=next(c for c in roster['castings'] if c['id']==selection['casting_id']);new_pc=next(c for c in roster['player_characters'] if c['id']!=turn['attribution']['private']['player_character_id'])
    checked(ctx[0].put(f"/api/table-sessions/{cast['session_id']}/castings/{cast['id']}",json={'expected_version':cast['version'],'player_character_id':new_pc['id'],'role':'player_character'}))
    a,b=split(old[0],2);a['text']='My name';b['text']='is Mira.';changed=checked(revise(ctx,active,turn,[a,b,old[1]])[0])['turn']
    assert changed['state']=='queued' and changed['context']['input_correction']['mode']=='queued_replace' and not ctx[4].calls
    assert all(m['attribution']['private']['player_character_id']==turn['attribution']['private']['player_character_id'] for m in changed['input_group']['members'])
    checked(answer(ctx,active)[0]);drain(ctx);assert ctx[4].calls[-1][2]=='My name is Mira. Where is the wagon going?'

def test_boundary_audit_packages_restore_reexport_delete_and_source_replay(ctx,tmp_path):
    active,selection,other,recording,old,turn=setup(ctx);a,b=split(old[0],2);a['text']='My name';b['text']='is Mira.';changed=checked(revise(ctx,active,turn,[a,b,old[1]])[0])['turn']
    sources=checked(ctx[0].get(f"/api/activations/{active['id']}/turns/{turn['id']}/source-analyses",params={'client_id':active['client_id']}));assert sources[0]['analysis']['id']==recording['analysis']['id']
    service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=service.export(ctx[2][0]['campaign_id']);assert service.preview(raw)['counts']['input_boundary_revisions']==1
    imported=service.apply_import(raw,digest(raw));assert service.preview(service.export(imported['campaign_id']))['counts']['input_boundary_revisions']==1
    manifest,files=unpack(raw);rows=json.loads(files['records.json']);rows['input_boundary_revisions'][0]['mapping_json']='[]';files['records.json']=json.dumps(rows).encode()
    with pytest.raises(LibraryError):service.preview(pack({'kind':'campaign','name':'Broken lineage'},files))
    npc=next(c for c in checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/characters")) if c['name']=='Gundren');conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0];impact=checked(ctx[0].get(f"/api/conversations/{conv['id']}/identity-impact"))
    checked(ctx[0].request('DELETE',f"/api/conversations/{conv['id']}",json={'expected_version':conv['version'],'identity_policy':'retcon','expected_identity_etag':impact['expected_etag']}));Portability.restore(service.backup(),tmp_path/'restored')


def test_accepted_source_replay_survives_new_recorder_session_without_adopting_pending(ctx):
    active,selection,other,recording,old,turn=setup(ctx)
    pending=capture(ctx,active,{'id':selection['table_session_id']},sequence=2)
    resumed=activate(ctx,client_id=uid())
    sources=checked(ctx[0].get(f"/api/activations/{resumed['id']}/turns/{turn['id']}/source-analyses",params={'client_id':resumed['client_id']}));assert sources[0]['recording_id']==recording['id']
    assert ctx[0].get(f"/api/activations/{resumed['id']}/recordings/{recording['id']}/source-audio",params={'client_id':resumed['client_id']}).status_code==200
    assert ctx[0].get(f"/api/activations/{resumed['id']}/recordings/{pending['id']}/source-audio",params={'client_id':resumed['client_id']}).status_code==409
    foreign=activate(ctx,index=1,client_id=resumed['client_id'],sequence=2)
    assert ctx[0].get(f"/api/activations/{foreign['id']}/turns/{turn['id']}/source-analyses",params={'client_id':foreign['client_id']}).status_code==409


def test_direct_audio_turn_keeps_original_playable_history_after_resume(ctx):
    from test_source_frames import audio
    active=activate(ctx);raw=audio(0,32000)
    turn=checked(ctx[0].post(f"/api/activations/{active['id']}/audio-turns",params={'client_id':active['client_id'],'command_id':uid()},content=raw));drain(ctx)
    resumed=activate(ctx,client_id=uid());sources=checked(ctx[0].get(f"/api/activations/{resumed['id']}/turns/{turn['id']}/source-analyses",params={'client_id':resumed['client_id']}))
    assert sources[0]['recording_id'] is None and sources[0]['original_text']=='First sentence. Second sentence.'
    assert ctx[0].get(sources[0]['source_audio_url']).content==raw


def test_boundary_revision_keeps_frozen_introduced_subject_after_recasting(ctx):
    active,selection,other,recording,old,turn=setup(ctx)
    third=copy.deepcopy(old);third[0].update(text='This is Mira.',introduction_subject=other)
    body={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1,'expected_group_revision':1,'members':third,'reason':'GM establishes the actual introduced participant.','confirm_retcon':True}
    path=f"/api/activations/{active['id']}/input-groups/{turn['id']}/correct";changed=checked(ctx[0].post(path,json=body))['turn']
    with ctx[1].state.db.connect() as db:
        original_target=db.execute("SELECT contact_id FROM identity_events WHERE source_turn_id=? AND source_revision=2 AND kind='third_party'",(turn['id'],)).fetchone()[0]
    roster=checked(ctx[0].get(f"/api/campaigns/{ctx[2][0]['campaign_id']}/table-roster"));cast=next(c for c in roster['castings'] if c['id']==other['casting_id'])
    checked(ctx[0].put(f"/api/table-sessions/{cast['session_id']}/castings/{cast['id']}",json={'expected_version':1,'player_character_id':turn['attribution']['private']['player_character_id'],'role':'player_character'}))
    a,b=split(third[0],2);a['text']='This is';b['text']='Mira.';changed=checked(revise(ctx,active,changed,[a,b,third[1]])[0])['turn']
    with ctx[1].state.db.connect() as db:assert db.execute("SELECT contact_id FROM identity_events WHERE source_turn_id=? AND source_revision=3 AND kind='third_party'",(turn['id'],)).fetchone()[0]==original_target
    # An explicit new subject must replace the older frozen binding too.
    now=changed['input_group']['members'][0]['source']['contributions']+changed['input_group']['members'][1]['source']['contributions'] if len(changed['input_group']['members'])>1 else changed['input_group']['members'][0]['source']['contributions']
    now=copy.deepcopy(now)
    for contribution in now:contribution['introduction_subject']=selection
    body.update(command_id=uid(),expected_group_revision=3,members=now)
    checked(ctx[0].post(path,json=body))
    with ctx[1].state.db.connect() as db:assert db.execute("SELECT contact_id FROM identity_events WHERE source_turn_id=? AND source_revision=4 AND kind='third_party'",(turn['id'],)).fetchone()[0]!=original_target


def test_boundary_edit_retains_confirmed_voice_receipts_and_explicit_retry(ctx):
    active,selection,other,recording,old,turn=setup(ctx,voice=True);clip=turn['audio_chunks'][0]
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':clip['duration_seconds'],'complete':True}))
    a,b=split(old[0],3,other);a['text']='My name is';b['text']='Mira.';changed=checked(revise(ctx,active,ctx[1].state.conversations.turn(turn['id']),[a,b,old[1]])[0])['turn']
    assert changed['state']=='interrupted' and changed['context']['input_correction']['mode']=='retained_reply' and changed['audio_chunks'][0]['playback_complete']
    assert changed['assistant_text']==turn['assistant_text'] and len(ctx[4].calls)==1
    checked(ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}));drain(ctx)
    latest=ctx[1].state.conversations.turn(turn['id']);assert latest['attempt']==2 and latest['state']=='completed'
    assert len(ctx[4].calls)==2 and not latest['audio_chunks'][0]['playback_complete']
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT playback_complete FROM turn_audio_chunks WHERE id=?',(clip['chunk_id'],)).fetchone()[0]==1
