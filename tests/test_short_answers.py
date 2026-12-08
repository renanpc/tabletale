import asyncio,copy,json,math
import pytest
from rpg_platform.short_answers import fit,scores,identify,bank,bucket_for,BUCKETS
from rpg_platform.speaker_matching import CALIBRATION_PROTOCOL
from test_conversations import ctx,activate,drain,uid
from test_speakers import speakers,enroll,vector
from test_recording_analysis import capture,members,submit
from test_table import checked


def short_vector(index):
    value=[0.]*256;value[index]=.75;value[2]=math.sqrt(1-.75**2);return value


def setup(speakers):
    context,service,first,session=speakers;enroll(speakers,first)
    second=checked(context[0].post(f"/api/campaigns/{first['campaign_id']}/players",json={'label':'Other player'}))
    checked(context[0].post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':second['id']}));enroll(speakers,second,1,7)
    calls=[]
    async def references(path):
        calls.append(str(path))
        with service.library.db.connect() as db:row=db.execute('SELECT embedding_json FROM speaker_enrollments WHERE normalized_path=?',(path.relative_to(service.settings.data_dir).as_posix(),)).fetchone()
        index=json.loads(row[0]).index(1.)
        return {'eligible':True,'references':{k:[short_vector(index)]*5 for k in BUCKETS},'quality':{'voiced_seconds':8},'metadata':{'model_id':service.identity}}
    service.engine.short_references=references
    with service.library.db.connect() as db:profiles=service._profiles(db,session['id'])
    return context,service,first,second,session,profiles,calls


def raw(service,index=0,seconds=.77,embedding=None):
    return {'eligible':True,'embedding':embedding or short_vector(index),'quality':{'voiced_seconds':seconds,'segments':[{'start':0,'end':round(seconds*16000)}]},'metadata':{'model_id':service.identity}}


def test_short_answers_identify_current_speaker_after_another_player_without_previous_speaker_bias(speakers):
    _,service,first,second,session,profiles,calls=setup(speakers)
    async def run():
        for index,person in [(0,first),(1,second),(0,first)]:
            result=await identify(service,session['id'],profiles,raw(service,index))
            assert result['player_id']==person['id'] and result['short_answer_evidence']['supporting_originals']==2
        assert len(calls)==6 # one reference extraction per original, reused across turns
    asyncio.run(run())


@pytest.mark.parametrize('kind',['guest','ambiguous','too_short','wrong_model','ineligible'])
def test_unknown_or_ambiguous_short_voice_is_not_automatically_assigned(speakers,kind):
    _,service,_,_,session,profiles,_=setup(speakers);value=raw(service)
    if kind=='guest':value['embedding']=vector(2) # shared phonetic component, no player's timbre
    elif kind=='ambiguous':value['embedding']=[a+b for a,b in zip(short_vector(0),short_vector(1))]
    elif kind=='too_short':value['quality']['voiced_seconds']=.2
    elif kind=='wrong_model':value['metadata']['model_id']='other'
    else:value['eligible']=False
    assert asyncio.run(identify(service,session['id'],profiles,value)) is None


def test_reference_fit_requires_independent_recordings_and_rejects_duplicate_voices():
    people=[{'id':str(i),'revision_id':'r','player_id':str(i),'clips':[{'sha256':str(i)+str(c),'references':{k:[short_vector(i)]*5 for k in BUCKETS}} for c in range(3)]} for i in range(2)]
    assert fit(people)
    for clip in people[1]['clips']:clip['references']=people[0]['clips'][0]['references']
    assert not fit(people)
    people[1]['clips'][0]['sha256']=people[0]['clips'][0]['sha256'];assert not fit(people)


def test_guest_calibration_can_disable_unsafe_short_matching():
    people=[{'id':str(i),'revision_id':'r','player_id':str(i),'clips':[{'sha256':str(i)+str(c),'references':{k:[short_vector(i)]*5 for k in BUCKETS}} for c in range(3)]} for i in range(2)]
    assert fit(people)
    # A guest acoustically indistinguishable from an enrollment must not be
    # ignored to retain known-player coverage.
    guest={'sha256':'guest','references':{k:[short_vector(0)]*5 for k in BUCKETS}}
    assert not fit(people,[guest])


def test_disagreeing_reference_durations_do_not_override_each_other(speakers):
    _,service,_,_,session,profiles,_=setup(speakers)
    reference=asyncio.run(bank(service,session['id'],profiles))
    # Simulate one otherwise-qualified duration representation supporting a
    # different person. The single successful representation cannot win alone.
    for person in reference['people']:
        index=person['samples'][0]['embedding'].index(1.)
        for clip in person['clips']:clip['references']['tiny']=[short_vector(1-index)]*5
    assert asyncio.run(identify(service,session['id'],profiles,raw(service))) is None


def test_profile_or_room_check_change_invalidates_short_answer_evidence_and_cache(speakers):
    _,service,person,_,session,profiles,calls=setup(speakers)
    decision=asyncio.run(identify(service,session['id'],profiles,raw(service)))
    with service.library.db.connect() as db:cast=dict(db.execute('SELECT * FROM session_castings WHERE session_id=? AND player_id=?',(session['id'],person['id'])).fetchone())
    decision.update(model_id=service.identity,suggested_selection={'table_session_id':session['id'],'casting_id':cast['id'],'expected_casting_version':cast['version'],'role':cast['role']})
    assert service.validate_decision(decision)
    with service.library.transaction() as db:
        scope=service._calibration_scope(db,session['id'],profiles)
        db.execute('INSERT INTO speaker_calibrations VALUES (?,?,?,?,?,?,?,?,?)',(uid(),session['id'],service.identity,json.dumps(scope),'[]',.9,.1,json.dumps({'protocol_version':CALIBRATION_PROTOCOL}),'2026-12-05'))
    assert not service.validate_decision(decision)
    asyncio.run(identify(service,session['id'],profiles,raw(service)));assert len(calls)==12


def test_deleting_saved_voice_purges_derived_references(speakers):
    _,service,person,_,session,profiles,_=setup(speakers)
    asyncio.run(identify(service,session['id'],profiles,raw(service)));assert service.short_answer_banks
    asyncio.run(service.delete_profile(person['id'],1));assert not service.short_answer_banks


@pytest.mark.parametrize('mixed',[False,True])
def test_short_voice_passes_complete_http_intake_without_confirmation_but_not_for_a_changed_sentence(speakers,mixed):
    context,service,person,other,session,profiles,_=setup(speakers)
    async def segment(*args):return {'sample_rate':16000,'sample_count':64000,'segments':[{'start_sample':0,'end_sample':3200,'state':'unassigned','speaker':None},{'start_sample':3200,'end_sample':16000,'state':'clean','speaker':0},{'start_sample':16000,'end_sample':64000,'state':'unassigned','speaker':None}]}
    async def transcription(*args):
        words=[{'word_id':i,'text':text,'start_sample':a,'end_sample':b,'timing':timing,'probability':.99} for i,(text,a,b,timing) in enumerate([('Do',0,3200,'word'),(' you',6400,6400,'uncertain'),(' know',6400,9600,'word'),(' me?',9600,12800,'word')])]
        if mixed:
            words.extend([{'word_id':4,'text':' Yes.','start_sample':14000,'end_sample':16000,'timing':'word','probability':.99}])
        return {'text':''.join(w['text'] for w in words),'sample_rate':16000,'sample_count':64000,'alignment_complete':True,'segments':[],'words':words}
    async def embed(path,min_voiced_seconds=1.5,**crop):
        result=raw(service,1 if mixed and crop.get('start_sample',0)>0 else 0)
        result['eligible']=min_voiced_seconds<=.77
        return result
    service.engine.embed=embed;service.segment_capture=segment;context[5].transcribe_detailed=transcription
    active=activate(context);recording=capture(context,active,session,detect_speakers=True)
    draft=recording['analysis']['draft'];assert draft['automatic_acceptance']==(not mixed)
    if not mixed:
        assert len(draft['utterances'])==1 and not draft['utterances'][0]['transcript_review_required']
        span=draft['utterances'][0];assert span['decision']['short_answer_evidence']['policy']=='duration-matched-enrollment-v1'
        values=members(recording,[span['decision']['suggested_selection']]);values[0]['source'].update(automatic=True,review_confirmed=False)
        result=checked(submit(context,active,values)[0]);drain(context)
        assert result['user_text']=='Do you know me?' and result['input_group']['members'][0]['attribution']['method']=='voice_match'
