import json
from test_speakers import ctx, speakers, enroll, wav
from test_table import checked


def workspace(fixture):
    ctx,_,player,_=fixture
    return checked(ctx[0].post(f"/api/campaigns/{player['campaign_id']}/player-workspace"))


def test_campaign_recovers_current_pending_clips_without_a_browser_session(speakers):
    ctx,service,player,_=speakers;client=ctx[0]
    ids=[checked(client.post(f"/api/players/{player['id']}/speaker-enrollments",content=wav(i+80)))['id'] for i in range(2)]
    state=workspace(speakers);person=next(p for p in state['players'] if p['id']==player['id'])
    assert person['voice_pending_sample_ids']==ids and person['voice_pending_clips']==2 and person['voice_pending_seconds']==16
    assert not person['voice_saved'] and not state['voice_check_ready']
    assert not any(word in json.dumps(state) for word in ('embedding','normalized_path','original_path'))
    with service.library.transaction() as db:db.execute("UPDATE speaker_enrollments SET model_id='older-model' WHERE id=?",(ids[0],))
    changed=next(p for p in workspace(speakers)['players'] if p['id']==player['id'])
    assert changed['voice_pending_sample_ids']==[ids[1]] and changed['voice_pending_seconds']==8


def test_new_setup_does_not_restore_unused_clips_older_than_published_voice(speakers):
    ctx,service,player,_=speakers;client=ctx[0];path=f"/api/players/{player['id']}/speaker-enrollments"
    old=[checked(client.post(path,content=wav(i+70)))['id'] for i in range(4)]
    checked(client.post(f"/api/players/{player['id']}/speaker-profile",json={'sample_ids':old[:3],'expected_profile_version':0,'confirm_speaker':True}))
    p=next(p for p in workspace(speakers)['players'] if p['id']==player['id'])
    assert p['voice_saved'] and p['voice_pending_clips']==0
    fresh=checked(client.post(path,content=wav(79)))['id']
    p=next(p for p in workspace(speakers)['players'] if p['id']==player['id'])
    assert p['voice_saved'] and p['voice_pending_sample_ids']==[fresh]


def test_discard_is_atomic_and_cannot_delete_a_published_or_other_players_voice(speakers):
    ctx,service,player,_=speakers;client=ctx[0];ids,profile=enroll(speakers,player)
    path=f"/api/players/{player['id']}/speaker-enrollments"
    draft=checked(client.post(path,content=wav(98)))['id']
    # A mixed request must not delete its pending part before rejecting a saved part.
    assert client.request('DELETE',path,json={'sample_ids':[draft,ids[0]],'confirm_delete':True}).status_code==409
    assert client.request('DELETE',path,json={'sample_ids':[draft],'confirm_delete':False}).status_code==422
    other=checked(client.post(f"/api/campaigns/{player['campaign_id']}/players",json={'label':'Another player'}))
    assert client.request('DELETE',f"/api/players/{other['id']}/speaker-enrollments",json={'sample_ids':[draft],'confirm_delete':True}).status_code==409
    with service.library.db.connect() as db:
        row=db.execute('SELECT * FROM speaker_enrollments WHERE id=?',(draft,)).fetchone();paths=[service._path(row[key]) for key in ('original_path','normalized_path')]
        assert all(p.exists() for p in paths)
    assert checked(client.request('DELETE',path,json={'sample_ids':[draft],'confirm_delete':True}))=={'discarded':1}
    assert all(not p.exists() for p in paths)
    state=workspace(speakers);p=next(p for p in state['players'] if p['id']==player['id'])
    assert p['voice_saved'] and p['voice_version']==profile['version'] and p['voice_pending_clips']==0
    with service.library.db.connect() as db:
        assert db.execute('SELECT count(*) FROM speaker_enrollments WHERE player_id=?',(player['id'],)).fetchone()[0]==3
        assert db.execute('SELECT count(*) FROM speaker_profile_revisions').fetchone()[0]==1
