import asyncio,copy
from uuid import uuid4
import pytest
from rpg_platform.complete_turns import candidates,stronger_short_match
from test_conversations import ctx,activate,drain
from test_speakers import speakers,enroll,vector,wav
from test_recording_analysis import detailed,capture,members,submit
from test_table import checked


def timeline():return {'sample_rate':16000,'sample_count':64000,'segments':[{'start_sample':0,'end_sample':64000,'state':'clean','speaker':0}]}


def test_complete_pcm_turn_ignores_sentence_and_zero_length_word_fragments():
    text=detailed();text['words'][1]['end_sample']=text['words'][1]['start_sample']
    turns=candidates(text,timeline(),str(uuid4()))
    assert len(turns)==1 and turns[0]['word_ids']==list(range(len(text['words'])))
    assert (turns[0]['start_sample'],turns[0]['end_sample'])==(0,64000)
    assert turns[0]['text']==text['text'] and not turns[0]['transcript_review_required']
    assert len(turns[0]['checks'])>=2 # independent sentences are still verified


@pytest.mark.parametrize('issue',['overlap','unavailable','long_uncertainty','silent_word'])
def test_complete_turn_does_not_discard_uncertain_source_evidence(issue):
    text=detailed();tl=timeline()
    if issue=='overlap':tl['overlap_spans']=[[0,8000]]
    elif issue=='unavailable':tl['unavailable_reason']='failed'
    elif issue=='long_uncertainty':tl['segments']=[{'start_sample':0,'end_sample':20000,'state':'uncertain_speech','speaker':None},{'start_sample':20000,'end_sample':64000,'state':'clean','speaker':0}]
    else:tl['segments']=[{'start_sample':0,'end_sample':20000,'state':'unassigned','speaker':None},{'start_sample':20000,'end_sample':64000,'state':'clean','speaker':0}]
    result=candidates(text,tl,str(uuid4()))
    assert not result or any(t['transcript_review_required'] for t in result)


@pytest.mark.parametrize('seconds,score,margin,accepted',[(.74,.99,.9,False),(.8,.82,.4,False),(.8,.9,.11,False),(.8,.9,.2,True),(2.,.81,.11,True)])
def test_short_standalone_turns_keep_a_stronger_score_and_margin(seconds,score,margin,accepted):
    d={'state':'matched','score':score,'runner_up_margin':margin,'operating_point':{'threshold':.8,'margin':.1}}
    assert stronger_short_match(d,seconds)==accepted


@pytest.mark.parametrize('changed',[False,True])
def test_full_turn_requires_independent_acoustic_agreement_without_name_inheritance(speakers,changed):
    _,service,person,session=speakers;enroll(speakers,person)
    path=service.settings.data_dir/'assets/input-audio/turn.wav';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(wav(90));calls=[]
    async def embed(path,min_voiced_seconds=1.5,**crop):
        calls.append((min_voiced_seconds,crop));voice=vector(1 if changed and crop['start_sample']>0 else 0)
        return {'eligible':True,'embedding':voice,'windows':[voice]*2,'quality':{'voiced_seconds':3. if crop['end_sample']==64000 and crop['start_sample']==0 else .8},'metadata':{'model_id':service.identity}}
    service.engine.embed=embed;turns=candidates(detailed(),timeline(),str(uuid4()))
    result=asyncio.run(service.verify_complete_turns(session['id'],path,turns))
    assert bool(result)==(not changed) and calls[0][0]==.35
    if result:
        assert result[0]['player_id']==person['id'] and service.validate_decision(result[0])
        assert result[0]['context_evidence']['method']=='complete-audio-turn-v1'
        assert all(v[0] in {.35,.6} for v in calls[1:])


@pytest.mark.parametrize('weak_text',[False,True])
def test_zero_length_word_keeps_complete_http_source_and_weak_text_still_needs_review(speakers,weak_text):
    context,service,person,session=speakers;enroll(speakers,person)
    async def segment(*args):return timeline()
    async def transcribe(*args):
        value=detailed();value['words'][1]['end_sample']=value['words'][1]['start_sample']
        if weak_text:value['words'][3]['probability']=.3
        return value
    async def embed(path,min_voiced_seconds=1.5,**crop):
        return {'eligible':True,'embedding':vector(0),'windows':[vector(0)]*2,'quality':{'voiced_seconds':3. if crop['end_sample']-crop['start_sample']==64000 else 1.5,'segments':[{'start':0,'end':crop['end_sample']-crop['start_sample']}]},'metadata':{'model_id':service.identity}}
    service.engine.embed=embed;service.segment_capture=segment;context[5].transcribe_detailed=transcribe
    active=activate(context);recording=capture(context,active,session,detect_speakers=True)
    draft=recording['analysis']['draft'];assert len(draft['utterances'])==1
    assert draft['automatic_acceptance']==(not weak_text)
    span=draft['utterances'][0];assert span['decision']['state']=='matched' and span['word_ids']==list(range(9))
    values=members(recording,[span['decision']['suggested_selection']]);values[0]['source'].update(automatic=not weak_text,review_confirmed=weak_text)
    result=checked(submit(context,active,values)[0]);drain(context)
    assert result['user_text']==detailed()['text'] and result['input_group']['members'][0]['attribution']['method']==('manual' if weak_text else 'voice_match')
