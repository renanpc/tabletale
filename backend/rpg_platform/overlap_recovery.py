"""Reviewable two-track recovery with explicit mixed-to-separated lineage."""
import asyncio,copy,hashlib
from uuid import UUID,uuid5

from .library import LibraryError

async def recover_overlaps(source,transcript,draft,diarization,speakers,transcriber,session,analysis_id,root):
    original=copy.deepcopy(transcript);blocks=[];tracks=[];recoveries=[];replaced=set()
    ranges=[];limit=source['sample_count']
    for a,b in diarization.get('overlap_spans',[]):
        a=max(0,a-3200);b=min(limit,b+3200)
        for w in original['words']:
            if w['start_sample']<b and w['end_sample']>a:a=min(a,w['start_sample']);b=max(b,w['end_sample'])
        if ranges and a<=ranges[-1][1]:ranges[-1][1]=max(b,ranges[-1][1])
        else:ranges.append([a,b])
    for index,(a,b) in enumerate(ranges):
        group=str(uuid5(UUID(analysis_id),'overlap:'+str(index)));produced=[]
        try:
            if index>=4 or b-a>12*16000:raise LibraryError(422,'This overlap is too long for bounded recovery. Replay it and repeat the unclear voices separately.')
            separated=await speakers.separation.separate(source['path'],a,b,group)
            if len(separated['tracks'])!=2:raise ValueError('Two separated tracks are required.')
            produced=[(root/t['normalized_path']).resolve() for t in separated['tracks']]
            if any(not p.is_relative_to((root/'assets/input-audio').resolve()) for p in produced):raise ValueError('Invalid separated audio path.')
            candidate=[]
            for channel,track in enumerate(separated['tracks']):
                path=(root/track['normalized_path']).resolve()
                if track['channel']!=channel or track['start_sample']!=a or track['end_sample']!=b:raise ValueError('Separated audio has a different source clock.')
                if not path.is_relative_to((root/'assets/input-audio').resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=track['sha256']:raise ValueError('Invalid separated audio provenance.')
                detail=await transcriber.transcribe_detailed(path,source.get('language','en'))
                if detail['sample_count']!=b-a or not detail.get('words') or not detail.get('text','').strip():raise ValueError('A separated voice was not intelligible. Replay or repeat this overlap.')
                decision=await speakers.analyze_capture(session,path)
                words=[]
                for word in detail['words']:
                    if not 0<=word['start_sample']<=word['end_sample']<=b-a:raise ValueError('Separated words have invalid timing.')
                    words.append({**word,'start_sample':a+word['start_sample'],'end_sample':a+word['end_sample'],'source_track_id':track['id'],'overlap_group_id':group})
                candidate.append({'text':detail['text'],'words':words,'start_sample':a,'end_sample':b,'speaker':None,'state':'recovered_overlap','transcript_review_required':True,'decision':decision,'overlap_group_id':group,'track_id':track['id'],'_track_order':channel})
                tracks.append({**track,'overlap_group_id':group,'model_json':separated['metadata']})
            import re
            texts=[re.findall(r'\w+',c['text'].casefold()) for c in candidate]
            if texts[0]==texts[1]:raise ValueError('Both recovered tracks contain the same words. Review the original overlap rather than accepting duplicate speech.')
            replaced.update(w['word_id'] for w in original['words'] if w['start_sample']<b and w['end_sample']>a)
            blocks.extend(candidate);recoveries.append({'group_id':group,'state':'recovered','start_sample':a,'end_sample':b,'requires_review':True})
        except (Exception,asyncio.CancelledError) as exc:
            if isinstance(exc,asyncio.CancelledError):
                produced.extend((root/t['normalized_path']).resolve() for t in tracks)
            tracks=[t for t in tracks if t['overlap_group_id']!=group]
            for path in produced:
                if path.is_relative_to((root/'assets/input-audio').resolve()):path.unlink(missing_ok=True)
            if isinstance(exc,asyncio.CancelledError):raise
            recoveries.append({'group_id':group,'state':'unresolved','start_sample':a,'end_sample':b,'reason':str(exc)})
    if not blocks:
        draft.update(overlap_recovery=recoveries,automatic_acceptance=False,requires_review=True)
        return transcript,draft,tracks
    for span in draft['utterances']:
        runs=[]
        for wid in span['word_ids']:
            if wid in replaced:continue
            if runs and runs[-1][-1]==wid-1:runs[-1].append(wid)
            else:runs.append([wid])
        for ids in runs:
            words=[{**original['words'][i],'original_mix_word_id':i} for i in ids]
            blocks.append({**span,'words':words,'text':''.join(w['text'] for w in words).strip(),'start_sample':min(w['start_sample'] for w in words),'end_sample':max(w['end_sample'] for w in words)})
    blocks.sort(key=lambda s:(s['start_sample'],s.get('overlap_group_id',''),s.get('_track_order',-1)))
    words=[];utterances=[]
    for index,block in enumerate(blocks):
        block.pop('_track_order',None)
        ids=[]
        for word in block.pop('words'):
            wid=len(words);ids.append(wid);words.append({**word,'word_id':wid})
        utterances.append({**block,'id':str(uuid5(UUID(analysis_id),'line:'+str(index))),'word_ids':ids,'order':index})
    combined={**transcript,'text':'\n'.join(u['text'] for u in utterances),'words':words,'source_layout':'parallel-voices-v1'}
    return combined,{**draft,'utterances':utterances,'original_text':combined['text'],'source_word_count':len(words),'original_mix_transcript':original,'replaced_mix_word_ids':sorted(replaced),'overlap_recovery':recoveries,'automatic_acceptance':False,'requires_review':True},tracks
