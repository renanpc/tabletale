"""A whole-turn anchor cannot replace independent short-window identity."""
import asyncio
import json
import math
from uuid import uuid4

import pytest
from rpg_platform.short_answers import bank,identify
from rpg_platform.speaker_matching import CALIBRATION_PROTOCOL
from test_conversations import ctx
from test_speakers import speakers,vector,wav
from test_short_answers import setup,raw


def soft_voice(score=.70):
    # Weak against a long-clip centroid, but compatible with this player's
    # independently recorded short references. No previous-turn identity.
    value=vector(0);value[0]=.65
    value[2]=(score-.65*.75)/math.sqrt(1-.75**2)
    value[3]=math.sqrt(1-value[0]**2-value[2]**2)
    return value


def turn():
    return {'start_sample':0,'end_sample':64000,
            'checks':[{'start_sample':0,'end_sample':64000,'kind':'sentence'}],
            'word_ranges':[(0,64000)]}


def rig(speakers,fault=None):
    _,service,person,other,session,profiles,_=setup(speakers)
    path=service.settings.data_dir/'turn.wav';path.write_bytes(wav(90))
    async def embed(path,min_voiced_seconds=1.5,**crop):
        whole=(crop['start_sample'],crop['end_sample'])==(0,64000)
        result=raw(service,seconds=4 if whole else 2,embedding=vector(0) if whole else soft_voice())
        result['windows']=[soft_voice(),soft_voice()] if whole else []
        if whole and fault=='voiced_other':result['windows'][1]=vector(1)
        if whole and fault=='weak_whole':result['embedding']=soft_voice()
        if not whole:
            if fault=='source_other':result['embedding']=vector(1)
            if fault=='guest':result['embedding']=vector(3)
            if fault=='ambiguous':result['embedding']=[a+b for a,b in zip(vector(0),vector(1))]
            if fault=='wrong_model':result['metadata']['model_id']='other-model'
            if fault=='ineligible':result['eligible']=False
        return result
    service.engine.embed=embed
    return service,person,session,profiles,path


def test_duration_allowance_is_context_only_and_clamped_above_enrollment_impostors(speakers):
    _,service,person,_,session,profiles,_=setup(speakers)
    async def run():
        value=raw(service,seconds=2,embedding=soft_voice())
        assert await identify(service,session['id'],profiles,value) is None
        decision=await identify(service,session['id'],profiles,value,contextual=True)
        assert decision['player_id']==person['id']
        point=decision['operating_point']
        assert point['threshold']>=point['impostor_ceiling']+.025
        assert 0<point['standalone_threshold']-point['threshold']<=.05+1e-10
        assert decision['short_answer_evidence']['supporting_originals']==2
        assert decision['short_answer_evidence']['contextual']
        # A narrowly separated fitted point must stop at its impostor guard.
        reference=await bank(service,session['id'],profiles)
        for policy in reference['points']['brief']['variants']:policy['impostor_ceiling']=.69
        assert await identify(service,session['id'],profiles,value,contextual=True) is None
    asyncio.run(run())


@pytest.mark.parametrize('fault',[None,'voiced_other','source_other','guest','ambiguous','weak_whole','wrong_model','ineligible'])
def test_qualified_duration_windows_recover_one_turn_but_never_inherit_its_player(speakers,fault):
    service,person,session,profiles,path=rig(speakers,fault)
    result=asyncio.run(service.verify_complete_turns(session['id'],path,[turn()]))
    assert bool(result)==(fault is None)
    if result:
        decision=result[0];assert decision['player_id']==person['id']
        assert service.validate_decision(decision)
        evidence=decision['context_evidence'];assert evidence['window_validation']=='duration-aware-v1'
        assert {c['kind'] for c in evidence['checks']}=={'voiced_window','source_window'}
        assert all(c['duration_matched']['short_answer_evidence']['contextual'] for c in evidence['checks'])


@pytest.mark.parametrize('change',['room','profile','casting','model'])
def test_nested_duration_evidence_expires_with_its_training_scope(speakers,change):
    service,person,session,profiles,path=rig(speakers)
    decision=asyncio.run(service.verify_complete_turns(session['id'],path,[turn()]))[0]
    assert not decision.get('short_answer_evidence') # Whole uses the ordinary full-turn point.
    assert service.validate_decision(decision)
    with service.library.transaction() as db:
        if change=='room':
            scope=service._calibration_scope(db,session['id'],profiles)
            db.execute('INSERT INTO speaker_calibrations VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),session['id'],service.identity,json.dumps(scope),'[]',.9,.1,json.dumps({'protocol_version':CALIBRATION_PROTOCOL}),'2026-12-06'))
        elif change=='profile':db.execute('UPDATE speaker_profiles SET active_revision_id=NULL WHERE player_id=?',(person['id'],))
        elif change=='casting':db.execute('UPDATE session_castings SET version=version+1 WHERE session_id=? AND player_id=?',(session['id'],person['id']))
        else:decision['model_id']='other-model'
    assert not service.validate_decision(decision)


@pytest.mark.parametrize('kind',['pause','word','sentence','region'])
def test_only_optional_nonword_noise_can_be_skipped(speakers,kind):
    service,person,session,profiles,path=rig(speakers)
    normal=service.engine.embed
    async def embed(path,min_voiced_seconds=1.5,**crop):
        value=await normal(path,min_voiced_seconds,**crop)
        if (crop['start_sample'],crop['end_sample'])==(16000,48000):
            value.update(eligible=False,quality={'voiced_seconds':.4,'segments':[{'start':0,'end':6400}]})
        return value
    service.engine.embed=embed;t=turn()
    # The measured noise island is 1.0–1.4s; the next real word starts at 2s.
    t['word_ranges']=[(0,8000),(32000,64000)]
    if kind=='word':t['word_ranges'].append((16000,20000))
    if kind in {'sentence','region'}:t['checks'].append({'start_sample':16000,'end_sample':48000,'kind':kind})
    result=asyncio.run(service.verify_complete_turns(session['id'],path,[t]))
    assert bool(result)==(kind=='pause')
    if result:assert len(result[0]['context_evidence']['skipped_non_speech_windows'])==1
