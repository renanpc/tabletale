from test_conversations import ctx,activate,uid,drain
from test_speakers import speakers,enroll,probe,vector
from test_live_speakers import capture,wait_recordings
from test_table import checked
from rpg_platform.speaker_matching import decide_enrolled


def test_one_saved_player_recognized_repeatedly_without_calibration_and_name_stays_private(speakers):
    ctx,s,player,session=speakers;client,app,*_=ctx
    enroll(speakers,player)
    data=checked(client.post(f"/api/campaigns/{player['campaign_id']}/player-workspace"))
    assert data['recognition_ready'] and not data['voice_check_ready']
    active=activate(ctx)
    for sequence in (1,2):
        recording=checked(capture(speakers,active,sequence=sequence));wait_recordings(ctx)
        recording=app.state.conversations.recording(recording['id']);decision=recording['speaker']['decision']
        assert decision['state']=='matched' and decision['matching_basis']=='enrolled-voices-v1'
        assert decision['preview']['public']['name_known_to_npc'] is None
        body={'client_id':active['client_id'],'command_id':uid(),'text':'A complete player question.','use_speaker_suggestion':True,'expected_speaker_version':recording['speaker']['version']}
        turn=checked(client.post(f"/api/activations/{active['id']}/recordings/{recording['id']}/submit",json=body))
        assert turn['attribution']['method']=='voice_match' and turn['attribution']['private']['player_id']==player['id']
        drain(ctx)
    with s.library.db.connect() as db:assert db.execute('SELECT COUNT(*) FROM speaker_calibrations').fetchone()[0]==0


def test_guest_is_not_the_only_enrolled_player_and_profile_changes_invalidate_suggestions(speakers):
    ctx,s,player,session=speakers;client=ctx[0];ids,_=enroll(speakers,player)
    guest=probe(speakers,1,split='held_out',seed=991)
    decision=checked(client.post(f"/api/table-sessions/{session['id']}/speaker-identification",json={'probe_id':guest['id']}))
    assert decision['state']=='unknown' and decision['player_id'] is None
    known=probe(speakers,0,split='held_out',seed=992)
    with s.library.db.connect() as db:path=s.settings.data_dir/db.execute('SELECT normalized_path FROM speaker_probes WHERE id=?',(known['id'],)).fetchone()[0]
    match=client.portal.call(s.analyze_capture,session['id'],path);assert s.validate_decision(match)
    checked(client.post(f"/api/players/{player['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':1,'confirm_speaker':True}))
    assert not s.validate_decision(match)


def test_single_profile_still_requires_absolute_window_similarity():
    profiles=[{'id':'profile','player_id':'one','revision_id':'rev','samples':[{'tag':'natural','embedding':vector(0)}]}]
    assert decide_enrolled(vector(0),profiles,[vector(1)]*3)['state']=='uncertain'
    other=[{**profiles[0],'id':'second','player_id':'two'}]
    assert decide_enrolled(vector(0),profiles+other)['state']=='uncertain'
