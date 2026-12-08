from types import SimpleNamespace as Record

import numpy as np
import pytest

from rpg_platform.segmentation_runtime import union_spans,frame_risks,partition_segments
from rpg_platform.transcription_runtime import timestamped_transcript
from rpg_platform.utterance_alignment import align_utterances


def test_timeline_partition_covers_silence_speakers_and_overlap_without_duplication():
    segments=[{'start_sample':100,'end_sample':1000,'speaker':0},{'start_sample':800,'end_sample':1800,'speaker':1}]
    result=partition_segments(segments,[],[[1200,1400]],2000)
    assert result[0]['start_sample']==0 and result[-1]['end_sample']==2000
    assert all(a['end_sample']==b['start_sample'] for a,b in zip(result,result[1:]))
    assert sum(s['end_sample']-s['start_sample'] for s in result)==2000
    overlap=next(s for s in result if s['state']=='possible_overlap')
    assert (overlap['start_sample'],overlap['end_sample'])==(800,1000) and overlap['speaker'] is None
    assert next(s for s in result if s['state']=='uncertain_speech')['speaker'] is None
    assert result[0]['state']==result[-1]['state']=='unassigned'


def test_powerset_pair_evidence_becomes_review_span_and_quiet_does_not():
    values=np.full((30,7),-20,dtype=np.float32);values[:,0]=0
    assert frame_risks(values,0,16000)==([],[])
    values[5:15,0]=-20;values[5:15,4]=0
    overlap,uncertain=frame_risks(values,16000,32000)
    assert overlap and overlap[0][0]>=16000 and not uncertain
    with pytest.raises(ValueError):frame_risks(np.zeros((10,8)),0,16000)
    with pytest.raises(ValueError):frame_risks(np.full((10,7),float('nan')),0,16000)


def test_interval_union_clamps_and_merges_touching_spans():
    assert union_spans([[-100,100],[100,200],[400,600]],500)==[[0,200],[400,500]]


def test_word_timestamps_keep_each_spoken_word_and_original_segment():
    words=[Record(word=' What',start=.1,end=.3,probability=.9),Record(word=' do you pay?',start=.3,end=1,probability=.8)]
    result=timestamped_transcript([Record(text=' What do you pay?',start=.1,end=1,words=words)],2)
    assert result['text']=='What do you pay?' and result['alignment_complete']
    assert [w['word_id'] for w in result['words']]==[0,1]
    assert ''.join(w['text'] for w in result['words']).strip()==result['text']
    assert result['sample_count']==32000 and result['words'][-1]['end_sample']==16000


def test_incomplete_alignment_keeps_entire_text_as_an_explicit_unresolved_span():
    words=[Record(word='Where',start=.1,end=.3,probability=.8)]
    result=timestamped_transcript([Record(text='Where is the wagon going?',start=.1,end=2,words=words)],3)
    assert not result['alignment_complete'] and result['words'][0]['timing']=='segment_only'
    assert result['words'][0]['text']==result['text']
    assert result['segments'][0]['original_word_alignment'][0]['text']=='Where'


def test_zero_length_punctuation_is_retained_and_bad_alignment_is_rejected():
    result=timestamped_transcript([Record(text='Hello.',start=0,end=1,words=[Record(word='Hello.',start=.5,end=.5,probability=.8)])],2)
    assert result['words'][0]['text']=='Hello.' and result['words'][0]['timing']=='uncertain'
    with pytest.raises(ValueError):timestamped_transcript([Record(text='Oops',start=0,end=1,words=[Record(word='Oops',start=float('nan'),end=.5,probability=.8)])],2)


def test_alignment_preserves_each_word_and_never_gives_overlap_a_neighbor_identity():
    spans=partition_segments([{'start_sample':0,'end_sample':16000,'speaker':0},{'start_sample':16000,'end_sample':32000,'speaker':1}],[[14000,18000]],[],32000)
    words=[{'word_id':i,'text':text,'start_sample':a,'end_sample':b,'timing':'word','probability':.9} for i,(text,a,b) in enumerate([('What do you pay?',0,10000),(' Where',14000,18000),(' is the wagon going?',19000,30000)])]
    result=align_utterances({'text':'What do you pay? Where is the wagon going?','words':words,'sample_rate':16000,'sample_count':32000},{'segments':spans,'sample_rate':16000,'sample_count':32000})
    assert [g['word_ids'] for g in result['utterances']]==[[0],[1],[2]]
    assert result['utterances'][1]['state']=='possible_overlap' and result['utterances'][1]['speaker'] is None
    assert result['utterances'][2]['speaker']==1
    assert ''.join(g['source_text'] for g in result['utterances'])==result['original_text']


def test_same_coarse_speaker_label_after_a_pause_still_gets_independent_utterance_assignment():
    spans=[{'start_sample':0,'end_sample':60000,'speaker':0,'state':'clean'}]
    words=[{'word_id':i,'text':text,'start_sample':a,'end_sample':b,'timing':'word','probability':.9} for i,(text,a,b) in enumerate([('First question.',0,16000),(' Second question.',40000,58000)])]
    result=align_utterances({'text':'First question. Second question.','words':words,'sample_rate':16000,'sample_count':60000},{'segments':spans,'sample_rate':16000,'sample_count':60000})
    assert len(result['utterances'])==2 and all(g['attribution_required'] for g in result['utterances'])
    with pytest.raises(ValueError):align_utterances({'text':'x','words':[words[1]],'sample_rate':16000,'sample_count':60000},{'segments':spans,'sample_rate':16000,'sample_count':60000})


@pytest.mark.parametrize('lead_state,lead_samples,expected',[
    ('unassigned',495,'clean'),
    ('uncertain_speech',495,'boundary_uncertain'),
    ('unassigned',1000,'boundary_uncertain'),
    ('possible_overlap',495,'possible_overlap'),
])
def test_short_asr_onset_silence_does_not_force_review_but_uncertain_voices_do(lead_state,lead_samples,expected):
    # Real-recording regression: Whisper's "E" starts 31 ms before speech.
    words=[{'word_id':0,'text':'E','start_sample':0,'end_sample':2240,'timing':'word','probability':.96},
           {'word_id':1,'text':' se a gente encontrar perigo?','start_sample':2240,'end_sample':64000,'timing':'word','probability':.99}]
    spans=[{'start_sample':0,'end_sample':lead_samples,'speaker':None,'state':lead_state},
           {'start_sample':lead_samples,'end_sample':64000,'speaker':1,'state':'clean'}]
    result=align_utterances({'text':'E se a gente encontrar perigo?','words':words,'sample_rate':16000,'sample_count':64000},
                            {'segments':spans,'sample_rate':16000,'sample_count':64000})
    assert result['utterances'][0]['state']==expected
    assert [wid for span in result['utterances'] for wid in span['word_ids']]==[0,1]
    assert len(result['utterances'])==(1 if expected=='clean' else 2)


@pytest.mark.parametrize('segments',[(0,1),(None,None)])
def test_questions_separated_by_280ms_are_not_merged_under_one_coarse_voice(segments):
    words=[{'word_id':0,'text':'Perguntar mais uma coisa?','start_sample':0,'end_sample':27200,'timing':'word','probability':.99},
           {'word_id':1,'text':' O que você quer perguntar para ele?','start_sample':31680,'end_sample':66880,'timing':'word','probability':.99}]
    for w,segment in zip(words,segments):
        if segment is not None:w['transcript_segment']=segment
    result=align_utterances({'text':''.join(w['text'] for w in words),'words':words,'sample_rate':16000,'sample_count':94806},
                            {'segments':[{'start_sample':0,'end_sample':94806,'speaker':1,'state':'clean'}],'sample_rate':16000,'sample_count':94806})
    assert [s['word_ids'] for s in result['utterances']]==[[0],[1]]


def test_asr_segment_change_mid_sentence_does_not_fragment_an_otherwise_clean_voice():
    words=[{'word_id':0,'text':'Se encontrarmos perigo no caminho,','start_sample':0,'end_sample':32640,'timing':'word','probability':.99,'transcript_segment':0},
           {'word_id':1,'text':' como faremos?','start_sample':35840,'end_sample':81920,'timing':'word','probability':.99,'transcript_segment':1}]
    result=align_utterances({'text':''.join(w['text'] for w in words),'words':words,'sample_rate':16000,'sample_count':90000},
                            {'segments':[{'start_sample':0,'end_sample':90000,'speaker':1,'state':'clean'}],'sample_rate':16000,'sample_count':90000})
    assert [s['word_ids'] for s in result['utterances']]==[[0,1]]
