"""Complete review turns without treating coarse diarization labels as identity."""
import copy
import math
from uuid import UUID,uuid5


def selection_key(span):
    decision=span.get('decision',{})
    choice=decision.get('suggested_selection') if decision.get('state') in {'matched','manual'} else None
    return tuple(choice.get(k) for k in ('table_session_id','casting_id','expected_casting_version','anonymous_id','role')) if choice else None


def review_turns(utterances,analysis_id):
    """Presentation only: preserve every word, change, parallel track and order.

    Ambiguous boundaries may share a review card; this never grants automatic
    attribution. Independently conflicting names or physical labels split it.
    """
    groups=[]
    for index,source in enumerate(utterances):
        span=copy.deepcopy(source);key=selection_key(span)
        label=span.get('speaker');previous=groups[-1] if groups else None
        merge=previous and previous['word_ids'][-1]+1==span['word_ids'][0] and previous.get('track_id')==span.get('track_id') and previous.get('overlap_group_id')==span.get('overlap_group_id') and span['start_sample']-previous['end_sample']<=28800
        same_person=bool(key and previous and previous['_keys']=={key})
        if merge and key and previous['_keys'] and key not in previous['_keys']:merge=False
        if merge and label is not None and previous['_labels'] and label not in previous['_labels'] and not same_person:merge=False
        if merge and not same_person:
            future=next((s.get('speaker') for s in utterances[index+1:] if s.get('speaker') is not None),None)
            short=span['end_sample']-span['start_sample']<=12800
            supported=label is not None and label in previous['_labels'] or label is None and bool(previous['_labels']) and (short or future in previous['_labels']) or label is not None and not previous['_labels'] and previous['end_sample']-previous['start_sample']<=12800
            if not supported:merge=False
        if merge:
            previous['word_ids']+=span['word_ids'];previous['text']=previous['text'].rstrip()+' '+span['text'].lstrip();previous['end_sample']=max(previous['end_sample'],span['end_sample'])
            previous['_parts'].append(span)
            if key:previous['_keys'].add(key)
            if label is not None:previous['_labels'].add(label)
        else:
            span.update(_keys={key} if key else set(),_labels={label} if label is not None else set(),_parts=[copy.deepcopy(span)]);groups.append(span)
    for i,group in enumerate(groups):
        parts=group.pop('_parts');keys=group.pop('_keys');group.pop('_labels')
        if all('source_text' in s for s in parts):group['source_text']=''.join(s['source_text'] for s in parts);group['text']=group['source_text'].strip()
        group['id']=str(uuid5(UUID(analysis_id),'review-turn:'+':'.join(map(str,group['word_ids']))));group['order']=i
        group['review_span_ids']=[s['id'] for s in parts]
        group['transcript_review_required']=any(s.get('transcript_review_required') for s in parts)
        if len(keys)==1 and all(selection_key(s) in keys for s in parts):
            group['decision']=copy.deepcopy(parts[0]['decision']);group['state']='clean' if all(s['state'] in {'clean','manual'} for s in parts) else 'uncertain'
        else:
            group['decision']={'state':'uncertain','reason':'Choose the speaker for this complete turn. Original word boundaries are retained.','candidates':[]}
            group['state']='possible_overlap' if any('overlap' in s['state'] for s in parts) else 'uncertain'
    return groups


def bridged_regions(transcript,diarization):
    """Bounded candidate for independent verification, never name propagation."""
    words=transcript['words'];segments=diarization['segments']
    if not words or diarization.get('overlap_spans') or diarization.get('unavailable_reason') or any(s['state']=='possible_overlap' for s in segments):return []
    if len({s['speaker'] for s in segments if s['state']=='clean'})!=1:return []
    a,b=words[0]['start_sample'],max(w['end_sample'] for w in words)
    if b-a<24000:return []
    # Unaligned words, weak ASR and sentence-to-sentence voice switches remain
    # explicit review cases. This pass only bridges short intra-sentence gaps.
    from .utterance_alignment import phrase_boundary
    for i,w in enumerate(words):
        p=w.get('probability')
        if w.get('timing')!='word' or w['end_sample']<=w['start_sample'] or type(p) not in {int,float} or not math.isfinite(p) or p<.7:return []
        if i and phrase_boundary(words[i-1],w):return []
    uncertain=[s for s in segments if s['state']=='uncertain_speech' and s['start_sample']<b and s['end_sample']>a]
    if sum(min(b,s['end_sample'])-max(a,s['start_sample']) for s in uncertain)>10400:return [] # 650 ms maximum
    if any(min(b,s['end_sample'])-max(a,s['start_sample'])>12800 for s in segments if s['state']=='unassigned' and s['start_sample']<b and s['end_sample']>a):return []
    regions=[{'start_sample':max(a,s['start_sample']),'end_sample':min(b,s['end_sample'])} for s in segments if s['state']=='clean' and s['start_sample']<b and s['end_sample']>a]
    if not regions or any(r['end_sample']-r['start_sample']<16000 for r in regions):return []
    if sum(r['end_sample']-r['start_sample'] for r in regions)<.65*(b-a):return []
    return regions
