import asyncio,copy
import pytest
from test_conversations import ctx,activate,drain
from test_speakers import speakers,enroll,vector,wav
from test_recording_analysis import capture,members,submit,detailed
from test_table import checked
from rpg_platform.phrase_consistency import review_phrases


@pytest.mark.parametrize('variant,accepted',[
    ('consistent',True),('guest_phrase',False),('short_phrase',False),
    ('whole_windows_disagree',False),('model_changed',False),
])
def test_context_keeps_full_source_gates_and_requires_every_phrase_to_match(speakers,variant,accepted):
    _,service,player,session=speakers;enroll(speakers,player)
    path=service.settings.data_dir/'assets/input-audio/context-check.wav';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(wav(200))
    calls=[]
    async def embed(path,min_voiced_seconds=1.5,**crop):
        calls.append((min_voiced_seconds,crop));is_crop=bool(crop)
        voice=vector(1 if variant=='guest_phrase' and crop.get('start_sample')==40000 else 0)
        clear=.7 if variant=='short_phrase' and crop.get('start_sample')==0 else 1.2 if crop.get('start_sample')==0 else 3.5 if is_crop else 6.
        windows=[vector(1)]*3 if variant=='whole_windows_disagree' else [vector(0)]*4+[vector(1)]
        return {'eligible':clear>=min_voiced_seconds,'embedding':voice,'windows':windows,'quality':{'voiced_seconds':clear},'metadata':{'model_id':'other' if variant=='model_changed' else service.identity}}
    service.engine.embed=embed
    phrases=[{'start_sample':0,'end_sample':32000},{'start_sample':40000,'end_sample':96000}]
    result=asyncio.run(service.verify_capture_phrases(session['id'],path,phrases))
    assert bool(result)==accepted
    assert calls[0][0]==1.5
    if result:
        assert all(d['player_id']==player['id'] and service.validate_decision(d) for d in result)
        assert result[0]['context_evidence']['source_window_count']==5
        assert [c[0] for c in calls]==[1.5,1.,1.]
        # The same first crop still cannot identify someone standalone: only
        # a separately qualified complete source permits this verification.
        standalone=asyncio.run(service.analyze_capture(session['id'],path,start_sample=0,end_sample=32000))
        assert standalone['state']=='uncertain'


def sample():
    words=[{'word_id':0,'text':'Parece','start_sample':0,'end_sample':8960,'timing':'word','probability':.99},
           {'word_id':1,'text':' bom.','start_sample':8960,'end_sample':28000,'timing':'word','probability':.99},
           {'word_id':2,'text':' Qual é o segredo?','start_sample':33600,'end_sample':100000,'timing':'word','probability':.99}]
    transcript={'words':words}
    timeline={'segments':[{'start_sample':0,'end_sample':3700,'speaker':None,'state':'unassigned'},
                          {'start_sample':3700,'end_sample':32000,'speaker':2,'state':'clean'},
                          {'start_sample':32000,'end_sample':100000,'speaker':1,'state':'clean'}]}
    return transcript,timeline


def test_phrase_units_keep_soft_onset_words_without_treating_coarse_labels_as_people():
    transcript,timeline=sample();phrases=review_phrases(transcript,timeline)
    assert [p['word_ids'] for p in phrases]==[[0,1],[2]]
    assert [p['text'] for p in phrases]==['Parece bom.','Qual é o segredo?']


@pytest.mark.parametrize('problem',['overlap','internal_voice_change','uncertain_speech','silent_word'])
def test_context_cannot_erase_overlap_voice_changes_or_unvoiced_words(problem):
    transcript,timeline=sample()
    if problem=='silent_word':timeline['segments'][0]['end_sample']=8960;timeline['segments'][1]['start_sample']=8960
    elif problem=='internal_voice_change':timeline['segments'].insert(2,{'start_sample':12000,'end_sample':26000,'speaker':0,'state':'clean'})
    else:timeline['segments'][1]['state']='possible_overlap' if problem=='overlap' else 'uncertain_speech'
    assert not review_phrases(transcript,timeline)


def test_missing_word_confidence_stays_review_required():
    transcript,timeline=sample();transcript['words'][0]['probability']=None
    assert review_phrases(transcript,timeline)[0]['transcript_review_required']


def test_context_verified_chat_submits_complete_source_once_with_real_decision_validation(speakers):
    context,service,player,session=speakers;enroll(speakers,player)
    async def segment(*args):return {'sample_rate':16000,'sample_count':64000,'segments':[
        {'start_sample':0,'end_sample':3200,'speaker':None,'state':'unassigned'},
        {'start_sample':3200,'end_sample':64000,'speaker':0,'state':'clean'}]}
    async def transcribe(*args):
        result=copy.deepcopy(detailed())
        for word in result['words']:word['transcript_segment']=int(word['word_id']>=4)
        return result
    async def embed(path,min_voiced_seconds=1.5,**crop):
        clear=3.5 if not crop else 1.2 if crop['start_sample']<32000 else 1.7
        return {'eligible':clear>=min_voiced_seconds,'embedding':vector(0),'windows':[vector(0)]*2,'quality':{'voiced_seconds':clear},'metadata':{'model_id':service.identity}}
    service.engine.embed=embed;service.segment_capture=segment;context[5].transcribe_detailed=transcribe
    active=activate(context);recording=capture(context,active,session,detect_speakers=True)
    draft=recording['analysis']['draft'];assert draft['automatic_acceptance']
    assert len(draft['boundary_review_utterances'])>len(draft['utterances'])==1
    assert draft['utterances'][0]['decision']['context_evidence']['method']=='complete-audio-turn-v1'
    assert all(service.validate_decision(span['decision']) for span in draft['utterances'])
    contributions=members(recording,[span['decision']['suggested_selection'] for span in draft['utterances']])
    for member in contributions:member['source'].update(automatic=True,review_confirmed=False)
    response,body=submit(context,active,contributions);turn=checked(response);drain(context)
    assert all(m['attribution']['method']=='voice_match' for m in turn['input_group']['members'])
    assert turn['user_text']=='What do you pay? Where is the wagon going?'
    assert checked(context[0].post(f"/api/activations/{active['id']}/input-groups",json=body))['id']==turn['id']
