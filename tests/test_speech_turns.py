import copy,json
from pathlib import Path
from uuid import uuid4
import pytest
import io,asyncio
import numpy as np
import soundfile as sf
from test_conversations import ctx,activate,drain
from test_speakers import speakers,enroll,vector
from test_recording_analysis import capture,members,submit
from test_table import checked
from rpg_platform.utterance_alignment import align_utterances
from rpg_platform.speech_turns import review_turns,bridged_regions

CASES=json.loads((Path(__file__).parent/'fixtures/speech-turn-gaps.json').read_text('utf-8'))


@pytest.mark.parametrize('case',CASES,ids=[c['name'] for c in CASES])
def test_real_timing_regression_groups_fragments_without_inventing_a_name(case):
    aligned=align_utterances(case['transcript'],case['diarization'])['utterances'];assert len(aligned)==case['old_pieces']
    for span in aligned:span.update(id=str(uuid4()),decision={'state':'uncertain'})
    before=copy.deepcopy(aligned);turns=review_turns(aligned,str(uuid4()))
    assert len(turns)==1 and turns[0]['decision']['state']=='uncertain'
    assert turns[0]['word_ids']==list(range(len(case['transcript']['words'])))
    assert turns[0]['text']==case['transcript']['text'] and aligned==before


def test_short_gap_is_a_verification_candidate_not_automatic_identity():
    case=CASES[0];regions=bridged_regions(case['transcript'],case['diarization'])
    assert len(regions)==2 and all(r['end_sample']-r['start_sample']>=16000 for r in regions)
    assert not bridged_regions(CASES[1]['transcript'],CASES[1]['diarization'])


@pytest.mark.parametrize('problem',['other_voice','overlap','long_uncertainty','untimed_word','weak_transcript','short_clean_region'])
def test_group_verification_cannot_erase_voice_changes_or_missing_evidence(problem):
    case=copy.deepcopy(CASES[0]);segments=case['diarization']['segments']
    if problem=='other_voice':segments[-2]['speaker']=8
    elif problem=='overlap':segments[2]['state']='possible_overlap'
    elif problem=='long_uncertainty':segments[1]['state']='uncertain_speech'
    elif problem=='untimed_word':case['transcript']['words'][3]['end_sample']=case['transcript']['words'][3]['start_sample']
    elif problem=='weak_transcript':case['transcript']['words'][3]['probability']=.3
    else:segments[1]['end_sample']=segments[1]['start_sample']+8000
    assert not bridged_regions(case['transcript'],case['diarization'])


def test_review_preserves_speaker_changes_returning_speaker_and_parallel_tracks():
    def span(i,person,speaker,track=None):
        return {'id':str(uuid4()),'text':str(i),'source_text':(' ' if i else '')+str(i),'word_ids':[i],'start_sample':i*24000,'end_sample':(i+1)*24000,'state':'clean','speaker':speaker,'track_id':track,'decision':{'state':'matched','suggested_selection':{'casting_id':person,'role':'player_character'}}}
    values=[span(0,'first',0),span(1,'first',0),span(2,'second',1),span(3,'first',0)]
    turns=review_turns(values,str(uuid4()));assert [t['word_ids'] for t in turns]==[[0,1],[2],[3]]
    assert [t['decision']['suggested_selection']['casting_id'] for t in turns]==['first','second','first']
    parallel=[span(0,'first',0,'a'),span(1,'first',0,'b')]
    assert len(review_turns(parallel,str(uuid4())))==2


@pytest.mark.parametrize('disagree',[False,True])
def test_brief_gap_recovery_requires_complete_source_and_each_clean_region_to_match(speakers,monkeypatch,disagree):
    context,service,player,session=speakers;enroll(speakers,player);case=CASES[0]
    async def segment(*args):return copy.deepcopy(case['diarization'])
    async def transcript(*args):return copy.deepcopy(case['transcript'])
    async def embed(path,min_voiced_seconds=1.5,**crop):
        length=(crop['end_sample']-crop['start_sample'])/16000 if crop else 4.
        voice=vector(1 if disagree and crop.get('start_sample',0)>40000 else 0)
        return {'eligible':length*.95>=min_voiced_seconds,'embedding':voice,'windows':[voice]*2,'quality':{'voiced_seconds':length*.95},'metadata':{'model_id':service.identity}}
    raw=io.BytesIO();sf.write(raw,.1*np.sin(np.arange(case['transcript']['sample_count'])*.03),16000,format='WAV',subtype='PCM_16')
    monkeypatch.setattr('test_recording_analysis.wav',lambda:raw.getvalue());service.segment_capture=segment;service.engine.embed=embed;context[5].transcribe_detailed=transcript
    active=activate(context);recording=capture(context,active,session,detect_speakers=True);draft=recording['analysis']['draft']
    assert len(draft['review_turns'])==1 and draft['automatic_acceptance'] is not disagree
    if not disagree:
        assert len(draft['utterances'])==1 and len(draft['boundary_review_utterances'])==3
        assert service.validate_decision(draft['utterances'][0]['decision'])
        values=members(recording,[draft['utterances'][0]['decision']['suggested_selection']]);values[0]['source'].update(automatic=True,review_confirmed=False)
        result=checked(submit(context,active,values)[0]);drain(context)
        assert result['user_text']==case['transcript']['text'] and result['input_group']['members'][0]['attribution']['method']=='voice_match'
