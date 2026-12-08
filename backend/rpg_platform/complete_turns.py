"""Audio-turn matching independent of punctuation and unreliable word lengths.

Coarse diarizer labels only propose boundaries. Each turn and its independent
sentence/voice checks must match acoustically before automatic use.
"""
import hashlib
import math
import re
from uuid import UUID,uuid5
from .speaker_matching import unit_vector,decide
from .utterance_alignment import phrase_boundary


def candidates(transcript,timeline,analysis_id):
    words=transcript['words'];segments=timeline['segments'];limit=transcript['sample_count']
    if not words or timeline.get('unavailable_reason') or timeline.get('overlap_spans') or any(s['state']=='possible_overlap' for s in segments):return []
    groups=[]
    for s in segments:
        if s['state']!='clean':continue
        if groups and groups[-1]['speaker']==s['speaker'] and s['start_sample']-groups[-1]['end_sample']<=12800:
            groups[-1]['end_sample']=s['end_sample'];groups[-1]['regions'].append(s)
        else:groups.append({'speaker':s['speaker'],'start_sample':s['start_sample'],'end_sample':s['end_sample'],'regions':[s]})
    if not 1<=len(groups)<=32:return []
    bounds=[0]+[(a['end_sample']+b['start_sample'])//2 for a,b in zip(groups,groups[1:])]+[limit]
    output=[]
    for index,g in enumerate(groups):
        a,b=bounds[index:index+2]
        assigned=[w for w in words if a<=(w['start_sample']+w['end_sample'])/2<b or index==len(groups)-1 and w['start_sample']==b]
        if not assigned:continue
        if any(w['start_sample']<a and index or w['end_sample']>b and index<len(groups)-1 for w in assigned):return []
        uncertain=sum(max(0,min(s['end_sample'],g['end_sample'])-max(s['start_sample'],g['start_sample'])) for s in segments if s['state']=='uncertain_speech')
        if uncertain>10400:return []
        clean=sum(r['end_sample']-r['start_sample'] for r in g['regions'])
        if clean<5120 or clean<.55*(g['end_sample']-g['start_sample']):return []
        text_review=False;weak_text=False;alignment=[]
        for w in assigned:
            p=w.get('probability');duration=w['end_sample']-w['start_sample']
            support=sum(max(0,min(r['end_sample'],w['end_sample'])-max(r['start_sample'],w['start_sample'])) for r in g['regions'])
            weak_text|=type(p) not in (int,float) or not math.isfinite(p) or p<.7
            if w.get('timing')!='word' or duration>0 and support<duration*.25:
                x,y=w['start_sample'],w['end_sample']
                if y==x:
                    before=words[w['word_id']-1]['end_sample'] if w['word_id'] else a
                    after=words[w['word_id']+1]['start_sample'] if w['word_id']+1<len(words) else b
                    x=max(a,min(before,x-1280));y=min(b,max(after,y+1280))
                alignment.append({'word_id':w['word_id'],'start_sample':x,'end_sample':y,'guard_samples':1280 if type(p) in (int,float) and p>=.9 else 0})
            text_review=weak_text or bool(alignment)
        phrases=[]
        for w in assigned:
            if phrases and not phrase_boundary(words[w['word_id']-1],w) and not re.search(r'[.!?…][\"\'”’\)\]]*\s*$',words[w['word_id']-1]['text']):phrases[-1].append(w)
            else:phrases.append([w])
        cuts=[a]+[left[-1]['end_sample'] if right[0].get('timing')!='word' or right[0]['start_sample']==right[0]['end_sample'] else (left[-1]['end_sample']+right[0]['start_sample'])//2 for left,right in zip(phrases,phrases[1:])]+[b]
        checks=[{'start_sample':x,'end_sample':y,'kind':'sentence'} for x,y in zip(cuts,cuts[1:])]
        checks.extend({'start_sample':r['start_sample'],'end_sample':r['end_sample'],'kind':'region'} for r in g['regions'] if r['end_sample']-r['start_sample']>=9600)
        ids=[w['word_id'] for w in assigned];text=''.join(w['text'] for w in assigned)
        output.append({'id':str(uuid5(UUID(analysis_id),'audio-turn:'+':'.join(map(str,ids)))),'order':len(output),'start_sample':a,'end_sample':b,'speaker':g['speaker'],'word_ids':ids,'word_ranges':[(w['start_sample'],w['end_sample']) for w in assigned],'source_text':text,'text':text.strip(),'transcript_review_required':bool(text_review),'weak_text_review_required':bool(weak_text),'alignment_review_words':alignment,'state':'clean','attribution_required':True,'checks':checks})
    return output if [v for g in output for v in g['word_ids']]==list(range(len(words))) else []


def stronger_short_match(decision,voiced):
    if decision.get('short_answer_evidence'):return decision.get('state')=='matched' and voiced>=.35
    if voiced>=1.5:return decision.get('state')=='matched'
    point=decision.get('operating_point',{})
    return decision.get('state')=='matched' and voiced>=.75 and decision.get('score',-1)>=min(.99,point.get('threshold',.8)+.05) and decision.get('runner_up_margin',-1)>=point.get('margin',.1)+.03


async def verify(service,session_id,path,turns):
    with service.library.db.connect() as db:
        service._session(db,session_id);profiles=service._profiles(db,session_id)
    if not profiles:return None
    results=[];sha=hashlib.sha256(path.read_bytes()).hexdigest()
    async def window_match(raw,point,short=False):
        vector=unit_vector(raw['embedding'],service.dimension).tolist()
        if short or raw.get('quality',{}).get('voiced_seconds',0)<.6:
            from .short_answers import identify
            return await identify(service,session_id,profiles,raw,contextual=not short)
        decision=decide(vector,profiles,max(.5,point['threshold']-.05),point['margin'])
        # A low absolute score on a short window is not a different speaker.
        # Only enrollment-fitted duration evidence may recover it. A confident
        # other player or an ambiguous margin must never be overridden.
        if decision['state']=='unknown':
            from .short_answers import identify
            recovered=await identify(service,session_id,profiles,raw,contextual=True)
            if recovered:return recovered
        return decision

    def evidence(decision,raw,**position):
        result={**position,'score':decision['score'],'voiced_seconds':raw['quality']['voiced_seconds']}
        if decision.get('short_answer_evidence'):
            result.update(duration_matched={'short_answer_evidence':decision['short_answer_evidence'],'profile_scope':decision['profile_scope']},operating_point=decision['operating_point'])
        return result

    async def match(a,b,minimum,point=None,short=False):
        raw=await service.engine.embed(path,min_voiced_seconds=minimum,start_sample=a,end_sample=b)
        if not raw.get('eligible') or raw.get('quality',{}).get('voiced_seconds',0)<minimum or raw.get('metadata',{}).get('model_id')!=service.identity:return None,raw
        vector=unit_vector(raw['embedding'],service.dimension).tolist()
        if point is not None:
            decision=await window_match(raw,point,short)
        else:
            with service.library.transaction() as db:
                # Retain the full-turn absolute/margin gates. Validate its
                # actual voice windows independently below, using their own
                # durations instead of the full-turn default cutoff.
                decision=service._match(db,session_id,profiles,vector,[],False)
        return decision,raw
    for turn in turns:
        a,b=turn['start_sample'],turn['end_sample'];whole,raw=await match(a,b,.35)
        if raw.get('eligible') and (whole is None or not stronger_short_match(whole,raw['quality']['voiced_seconds'])):
            from .short_answers import identify
            recovered=await identify(service,session_id,profiles,raw)
            if recovered and (not whole or whole.get('state')!='matched' or whole.get('player_id')==recovered['player_id']):whole=recovered
        if whole is None or not stronger_short_match(whole,raw.get('quality',{}).get('voiced_seconds',0)):return None
        # A sub-second single answer is already one acoustic observation.
        # Re-cutting a soft onset into tiny region fragments adds no evidence.
        short_single=bool(whole.get('short_answer_evidence') and raw['quality']['voiced_seconds']<=1.2 and sum(p.get('kind')=='sentence' for p in turn['checks'])==1)
        checks={(p['start_sample'],p['end_sample']) for p in turn['checks'] if not short_single or p.get('kind')=='sentence'};verified=[];skipped=[]
        for index,window in enumerate(raw.get('windows',[])):
            feature={'eligible':True,'embedding':window,'quality':{'voiced_seconds':2.},'metadata':raw['metadata']}
            local=await window_match(feature,whole['operating_point'])
            if local is None or local.get('state')!='matched' or local.get('player_id')!=whole.get('player_id'):return None
            verified.append(evidence(local,feature,kind='voiced_window',voiced_start_sample=index*16000,voiced_end_sample=index*16000+32000))
        if not short_single:checks.update((a+offset,min(b,a+offset+32000)) for offset in range(0,max(0,b-a-32000)+1,16000) if b-a>40000)
        if len(checks)>32:return None
        for x,y in sorted(checks):
            if (x,y)==(a,b):continue
            mandatory=any((p['start_sample'],p['end_sample'])==(x,y) for p in turn['checks'])
            if not mandatory:
                spans=raw.get('quality',{}).get('segments',[])
                voiced=sum(max(0,min(a+s['end'],y)-max(a+s['start'],x)) for s in spans)
                if voiced<9600:continue
            local,feature=await match(x,y,.35 if whole.get('short_answer_evidence') or not mandatory else .6,whole['operating_point'],bool(whole.get('short_answer_evidence')))
            # VAD may retain a breath/noise island in a pause. A supplemental
            # window with <600ms of speech and no measured voiced overlap with
            # any transcript word is not an identity observation. Mandatory
            # sentences/regions and every genuine voiced window still qualify.
            quality=feature.get('quality',{})
            if not mandatory and quality.get('voiced_seconds',0)<.6 and 'segments' in quality and turn.get('word_ranges') and not any(min(x+s['end'],wb)>max(x+s['start'],wa) for s in quality['segments'] for wa,wb in turn['word_ranges']):
                skipped.append({'start_sample':x,'end_sample':y,'voiced_seconds':quality.get('voiced_seconds',0),'reason':'No transcribed voiced speech in this low-speech supplemental window.'});continue
            if local is None or local.get('state')!='matched' or local.get('player_id')!=whole.get('player_id'):return None
            verified.append(evidence(local,feature,kind='source_window',start_sample=x,end_sample=y))
        with service.library.db.connect() as db:
            if service._profile_set(service._profiles(db,session_id))!=service._profile_set(profiles):return None
            casting=db.execute('SELECT * FROM session_castings WHERE session_id=? AND player_id=?',(session_id,whole['player_id'])).fetchone()
            if not casting:return None
            selection={'table_session_id':session_id,'casting_id':casting['id'],'expected_casting_version':casting['version'],'role':casting['role']}
        context={'method':'complete-audio-turn-v1','window_validation':'duration-aware-v1','source_sha256':sha,'start_sample':a,'end_sample':b,'source_score':whole['score'],'minimum_voiced_seconds':.35 if whole.get('short_answer_evidence') else .75,'standalone_short_extra_threshold':.05,'context_window_threshold':max(.5,whole['operating_point']['threshold']-.05),'checks':verified,'skipped_non_speech_windows':skipped}
        covered=all(sum(max(0,min(b,a+s['end']+w.get('guard_samples',0),w['end_sample'])-max(a,a+s['start']-w.get('guard_samples',0),w['start_sample'])) for s in raw.get('quality',{}).get('segments',[]))>=(w['end_sample']-w['start_sample'])*.25 for w in turn.get('alignment_review_words',[]))
        results.append({**whole,'suggested_selection':selection,'model_id':service.identity,'quality':raw['quality'],'audio_alignment_confirmed':covered,'context_evidence':context,'reason':'Matched the complete audio turn and its independent sentence/voice checks.'})
    return results
