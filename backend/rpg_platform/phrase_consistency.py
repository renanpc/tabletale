"""Verify text phrases against the same complete-source recognition evidence.

Whole-source matching retains the normal duration, profile and window gates.
Each shorter phrase must independently pass the same score/margin gates. This
never copies a name just because two spans share a coarse diarization label.
"""
import hashlib,math

from .utterance_alignment import phrase_boundary
from .speaker_matching import unit_vector


def review_phrases(transcript,diarization):
    words=transcript['words'];groups=[]
    def needs_review(word):
        probability=word.get('probability')
        return word.get('timing')!='word' or not isinstance(probability,(int,float)) or not math.isfinite(probability) or probability<.7
    for word in words:
        if groups and word['start_sample']-groups[-1]['end_sample']<=12800 and not phrase_boundary(words[word['word_id']-1],word):
            group=groups[-1];group['word_ids'].append(word['word_id']);group['source_text']+=word['text'];group['end_sample']=max(group['end_sample'],word['end_sample'])
        else:groups.append({'word_ids':[word['word_id']],'source_text':word['text'],'start_sample':word['start_sample'],'end_sample':word['end_sample']})
    for i,group in enumerate(groups):
        group.update(order=i,text=group['source_text'].strip(),speaker=None,state='clean',attribution_required=True,
                     transcript_review_required=any(needs_review(words[w]) for w in group['word_ids']))
        regions=[s for s in diarization['segments'] if s['start_sample']<group['end_sample'] and s['end_sample']>group['start_sample']]
        # A complete source match does not erase an actual internal voice change,
        # overlap or substantial uncertain speech within a proposed phrase.
        if len({s['speaker'] for s in regions if s['state']=='clean'})>1:return []
        if any(s['state']=='possible_overlap' for s in regions):return []
        for wid in group['word_ids']:
            word=words[wid];duration=word['end_sample']-word['start_sample']
            support=sum(max(0,min(s['end_sample'],word['end_sample'])-max(s['start_sample'],word['start_sample'])) for s in regions if s['state']=='clean')
            if duration<=0 or support<duration*.25:return []
        uncertain=sum(min(s['end_sample'],group['end_sample'])-max(s['start_sample'],group['start_sample']) for s in regions if s['state']=='uncertain_speech')
        if uncertain>1280:return []
    return groups if 1<=len(groups)<=32 else []


async def verify_phrases(service,session_id,path,phrases):
    if not phrases or any(p['end_sample']-p['start_sample']<16000 for p in phrases):return None
    with service.library.db.connect() as db:
        service._session(db,session_id);profiles=service._profiles(db,session_id)
    if not profiles:return None
    raw=await service.engine.embed(path,min_voiced_seconds=1.5)
    if not raw.get('eligible') or raw.get('quality',{}).get('voiced_seconds',0)<1.5:return None
    if raw.get('metadata',{}).get('model_id')!=service.identity:return None
    with service.library.transaction() as db:
        whole=service._match(db,session_id,profiles,unit_vector(raw['embedding'],service.dimension).tolist(),[unit_vector(w,service.dimension).tolist() for w in raw.get('windows',[])],False)
    if whole['state']!='matched':return None
    decisions=[]
    for phrase in phrases:
        # One second is used only with a qualified complete-source reference,
        # never for a standalone short recording or a neighbor's identity.
        crop=await service.engine.embed(path,min_voiced_seconds=1.,start_sample=phrase['start_sample'],end_sample=phrase['end_sample'])
        if not crop.get('eligible') or crop.get('quality',{}).get('voiced_seconds',0)<1. or crop.get('metadata',{}).get('model_id')!=service.identity:return None
        with service.library.transaction() as db:
            local=service._match(db,session_id,profiles,unit_vector(crop['embedding'],service.dimension).tolist(),[],False)
        if local['state']!='matched' or local['player_id']!=whole['player_id']:return None
        decisions.append({**local,'quality':crop['quality']})
    with service.library.db.connect() as db:
        current=service._profiles(db,session_id)
        if service._profile_set(current)!=service._profile_set(profiles):return None
        casting=db.execute('SELECT * FROM session_castings WHERE session_id=? AND player_id=?',(session_id,whole['player_id'])).fetchone()
        if not casting:return None
        selection={'table_session_id':session_id,'casting_id':casting['id'],'expected_casting_version':casting['version'],'role':casting['role']}
    evidence={'method':'complete-source-phrases-v1','source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_score':whole['score'],
              'source_window_count':len(raw.get('windows',[])),
              'phrases':[{'start_sample':p['start_sample'],'end_sample':p['end_sample'],'score':d['score']} for p,d in zip(phrases,decisions)]}
    return [{**whole,'model_id':service.identity,'suggested_selection':selection,'quality':local['quality'],'context_evidence':evidence,
             'reason':'Matched the complete recording; every phrase independently matches the same saved voice.'} for local in decisions]
