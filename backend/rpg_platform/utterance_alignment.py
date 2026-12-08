"""Assign timestamped ASR words once, retaining ambiguous source spans for review."""
import math
import re


def phrase_boundary(previous,word):
    """ASR phrases are independent matching units, not proof of identity."""
    old,new=previous.get('transcript_segment'),word.get('transcript_segment')
    segment_changed=old is not None and new is not None and old!=new
    return bool((segment_changed or word['start_sample']-previous['end_sample']>=3200) and re.search(r'''[.!?…]["'”’\)\]]*\s*$''',previous['text']))


def align_utterances(transcript,diarization):
    limit=transcript['sample_count']
    if transcript.get('sample_rate')!=16000 or diarization.get('sample_rate')!=16000 or diarization['sample_count']!=limit:raise ValueError('Transcription and diarization source clocks differ.')
    spans=diarization['segments']
    if not isinstance(limit,int) or not 3200<=limit<=960000:raise ValueError('Invalid source capture length.')
    if not spans or any(not 0<=s['start_sample']<s['end_sample']<=limit for s in spans) or spans[0]['start_sample']!=0 or spans[-1]['end_sample']!=limit or any(a['end_sample']!=b['start_sample'] for a,b in zip(spans,spans[1:])):raise ValueError('Diarization must cover the complete capture in source order.')
    groups=[];words=transcript['words']
    if re.findall(r'\w+',transcript['text'].casefold())!=re.findall(r'\w+',''.join(w['text'] for w in words).casefold()):raise ValueError('Word alignment does not cover the complete transcript.')
    for index,word in enumerate(words):
        if word['word_id']!=index or not isinstance(word['text'],str) or not word['text'].strip():raise ValueError('Source words are missing, empty, duplicated or reordered.')
        start,end=word['start_sample'],word['end_sample']
        if not isinstance(start,int) or not isinstance(end,int) or not 0<=start<=end<=limit:raise ValueError('Word timing is outside the source capture.')
        duration=max(1,end-start);clean={};overlap=uncertain=silence=0
        for span in spans:
            length=max(0,min(end,span['end_sample'])-max(start,span['start_sample']))
            if not length:continue
            if span['state']=='clean':clean[span['speaker']]=clean.get(span['speaker'],0)+length
            elif span['state']=='possible_overlap':overlap+=length
            elif span['state']=='unassigned':silence+=length
            else:uncertain+=length
        ranked=sorted(clean.items(),key=lambda pair:(-pair[1],str(pair[0])))
        speaker=None;state='alignment_uncertain'
        if word.get('timing')=='word' and end>start:
            # ASR often starts a word a few milliseconds before detected speech.
            # Ignore at most 50 ms of silence only when most of that word has
            # clean voice evidence. Actual uncertain speech/other voices retain
            # their review gates, and a word entirely in silence never inherits.
            effective_duration=duration-silence if silence<=800 and ranked and ranked[0][1]>=duration*.7 else duration
            unresolved=uncertain+silence-(duration-effective_duration)
            if overlap>=min(320,duration*.05):state='possible_overlap'
            elif unresolved>=min(480,duration*.15):state='boundary_uncertain'
            elif ranked and ranked[0][1]/effective_duration>=.85 and (len(ranked)<2 or ranked[1][1]/duration<=.1):speaker=ranked[0][0];state='clean'
            else:state='boundary_uncertain'
        probability=word.get('probability');low_confidence=probability is None or not isinstance(probability,(int,float)) or not math.isfinite(probability) or probability<.7
        # Nonlexical punctuation can follow its previous utterance without
        # inventing a participant. Lexical short/unaligned speech stays unknown.
        punctuation=not re.search(r'\w',word['text'])
        if groups and punctuation and start-groups[-1]['end_sample']<=3200:
            current=groups[-1];current['word_ids'].append(index);current['source_text']+=word['text'];current['end_sample']=max(current['end_sample'],end);continue
        if groups and groups[-1]['speaker']==speaker and groups[-1]['state']==state and start-groups[-1]['end_sample']<=12800 and not phrase_boundary(words[index-1],word):
            current=groups[-1];current['word_ids'].append(index);current['source_text']+=word['text'];current['end_sample']=max(current['end_sample'],end);current['transcript_review_required']|=low_confidence
        else:groups.append({'order':len(groups),'start_sample':start,'end_sample':end,'word_ids':[index],'source_text':word['text'],'speaker':speaker,'state':state,'transcript_review_required':low_confidence})
    for group in groups:group['text']=group['source_text'].strip();group['attribution_required']=True
    if [word for group in groups for word in group['word_ids']]!=list(range(len(words))):raise ValueError('A source word was dropped or assigned twice.')
    return {'original_text':transcript['text'],'sample_rate':16000,'sample_count':limit,'source_word_count':len(words),'utterances':groups,'requires_review':True,
            'policy':'Capture-local speaker labels are hints. Each utterance needs an independent accepted participant assignment; uncertain words never inherit a neighboring identity.'}
