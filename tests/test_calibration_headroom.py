import json,math
import numpy as np
from test_conversations import ctx
from test_speakers import speakers,enroll,probe
from test_table import checked
from rpg_platform.speaker_matching import CALIBRATION_STRATEGY,calibrate,decide


def examples():
    # Two similar voices with practice samples that are cleaner than live speech.
    def vector(a,b):
        y=(b-.85*a)/math.sqrt(1-.85**2)
        return [a,y,math.sqrt(1-a*a-y*y)]
    profiles=[{'id':str(i),'player_id':str(i),'revision_id':'r','samples':[{'tag':'natural','embedding':v}]} for i,v in enumerate([[1.,0.,0.],[.85,math.sqrt(1-.85**2),0.]])]
    values=[('0',.9659,.86817),('0',.958881,.865451),('1',.757648,.922506),('1',.789732,.936337),(None,.895428,.84685),(None,.88336,.831355)]
    probes=[{'expected_player_id':expected,'embedding':vector(a,b),'windows':[vector(a,b)]*3} for expected,a,b in values]
    return profiles,probes,vector(.919088,.833947)


def test_headroom_recognizes_live_variation_while_rejecting_calibration_guests():
    profiles,probes,live=examples()
    assert decide(live,profiles,.921505,.08,[live]*3)['state']=='unknown'
    result=calibrate(profiles,probes)
    assert result['metrics']['operating_point_strategy']==CALIBRATION_STRATEGY
    assert result['metrics']['separation_headroom']>.01
    assert decide(live,profiles,result['threshold'],result['margin'],[live]*3)['player_id']=='0'
    for p in probes:
        match=decide(p['embedding'],profiles,result['threshold'],result['margin'],p['windows'])
        assert match['player_id']==p['expected_player_id']
    # Mixed windows and an equally similar new voice still require review.
    assert decide(live,profiles,result['threshold'],result['margin'],[probes[2]['embedding']]*3)['state']=='uncertain'
    ambiguous=(np.asarray(profiles[0]['samples'][0]['embedding'])+profiles[1]['samples'][0]['embedding']).tolist()
    assert decide(ambiguous,profiles,result['threshold'],result['margin'])['state']=='uncertain'


def test_existing_calibration_is_refit_once_from_original_probes_not_incoming_or_held_out(speakers):
    ctx,s,player,session=speakers;client=ctx[0];enroll(speakers,player)
    other=checked(client.post(f"/api/campaigns/{player['campaign_id']}/players",json={'label':'Other player'}))
    checked(client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':other['id']}));enroll(speakers,other,1,5)
    ids=[probe(speakers,index,person,seed=1200+i)['id'] for i,(index,person) in enumerate([(0,player['id']),(0,player['id']),(1,other['id']),(1,other['id']),(2,None),(2,None)])]
    result=checked(client.post(f"/api/table-sessions/{session['id']}/speaker-calibration",json={'probe_ids':ids}))
    held=probe(speakers,0,other['id'],'held_out',1300) # Deliberately wrong evaluation label.
    with s.library.transaction() as db:
        metrics={k:v for k,v in result['metrics'].items() if k not in {'operating_point_strategy','separation_headroom'}}
        db.execute('UPDATE speaker_calibrations SET metrics_json=?,threshold=.999 WHERE id=?',(json.dumps(metrics),result['id']))
    match=checked(client.post(f"/api/table-sessions/{session['id']}/speaker-identification",json={'probe_id':held['id']}))
    assert match['player_id']==player['id'] and match['calibration_id']!=result['id']
    with s.library.db.connect() as db:
        rows=db.execute('SELECT * FROM speaker_calibrations ORDER BY created_at').fetchall();assert len(rows)==2
        assert rows[0]['threshold']==.999
        assert json.loads(rows[1]['probe_ids_json'])==ids and held['id'] not in ids
        assert json.loads(rows[1]['metrics_json'])['replaces_calibration_id']==result['id']
    again=checked(client.post(f"/api/table-sessions/{session['id']}/speaker-identification",json={'probe_id':held['id']}))
    assert again['calibration_id']==match['calibration_id']
