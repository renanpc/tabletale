"""Original PCM frame evidence; equal prose is never a deduplication signal."""
import hashlib
import io
import json
from math import gcd
from pathlib import Path
import numpy as np
import soundfile as sf
from .library import LibraryError,identifier,timestamp

def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True)
def digest(raw):return hashlib.sha256(raw).hexdigest()

def pcm(raw,clock):
    try:
        with sf.SoundFile(io.BytesIO(raw)) as audio:
            if audio.format!='WAV' or audio.subtype!='PCM_16' or audio.channels!=1 or audio.samplerate!=clock['sample_rate'] or len(audio)!=clock['end_frame']-clock['start_frame']:raise ValueError('Clock must exactly match the original mono PCM-16 WAV rate and frame count.')
            return audio.read(dtype='int16').astype('<i2').tobytes()
    except (ValueError,RuntimeError,sf.LibsndfileError) as exc:raise LibraryError(422,'Invalid original microphone frame clock: '+str(exc)) from exc

def covers(intervals,start,end):
    cursor=start
    for left,right in sorted(intervals):
        if right<=cursor:continue
        if left>cursor:return False
        cursor=max(cursor,right)
        if cursor>=end:return True
    return False

def word_dispositions(clock,transcript,intervals):
    excluded=[];ambiguous=[];rate=clock['sample_rate']
    expected=((clock['end_frame']-clock['start_frame'])*16000+rate-1)//rate
    if transcript['sample_count']!=expected:raise ValueError('Normalized analysis clock does not match the original frames.')
    divisor=gcd(rate,16000);guard=0 if rate==16000 else (10*max(rate//divisor,16000//divisor)+(16000//divisor)-1)//(16000//divisor)+1
    for word in transcript['words']:
        start=max(clock['start_frame'],clock['start_frame']+word['start_sample']*rate//16000-guard)
        end=min(clock['end_frame'],clock['start_frame']+(word['end_sample']*rate+15999)//16000+guard)
        if end<=start:continue
        if any(left<end and right>start for left,right in intervals):
            if word.get('timing')=='word' and covers(intervals,start,end):excluded.append(word['word_id'])
            else:ambiguous.append(word['word_id'])
    return excluded,ambiguous

class SourceFrames:
    def __init__(self,store):self.store=store;self.library=store.library
    @staticmethod
    def supported(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recording_frame_sources'").fetchone())

    def raw(self,row):
        root=Path(self.store.settings.data_dir).resolve();path=(root/row['input_path']).resolve()
        if not path.is_relative_to(root/'assets/input-audio') or not path.is_file():raise LibraryError(410,'Original PCM needed to verify reused frames is missing. Restore the source; no words were discarded.')
        return path.read_bytes()

    def prepare(self,db,origin,values,raw):
        clock=values.get('frame_clock')
        if not clock or not self.supported(db):return None
        samples=pcm(raw,clock);stream=db.execute('SELECT * FROM microphone_streams WHERE id=?',(clock['stream_id'],)).fetchone()
        if stream:
            if any(stream[k]!=origin[k] for k in ('character_id','conversation_id','client_id')) or stream['activation_id']!=origin['id'] or stream['table_session_id']!=values['table_session_id'] or stream['sample_rate']!=clock['sample_rate']:raise LibraryError(422,'Microphone stream belongs to another original activation, table, rate or recorder session.')
        else:db.execute('INSERT INTO microphone_streams VALUES (?,?,?,?,?,?,?,?)',(clock['stream_id'],origin['id'],origin['character_id'],origin['conversation_id'],origin['client_id'],values['table_session_id'],clock['sample_rate'],timestamp()))
        for previous in db.execute('SELECT f.*,r.input_path FROM recording_frame_sources f JOIN recordings r ON r.id=f.recording_id WHERE f.stream_id=? AND f.start_frame<? AND f.end_frame>?',(clock['stream_id'],clock['end_frame'],clock['start_frame'])):
            original=pcm(self.raw(previous),{'sample_rate':clock['sample_rate'],'start_frame':previous['start_frame'],'end_frame':previous['end_frame']})
            if digest(original)!=previous['pcm_sha256']:raise LibraryError(422,'Earlier original PCM changed; frame reuse cannot be verified.')
            start=max(clock['start_frame'],previous['start_frame']);end=min(clock['end_frame'],previous['end_frame'])
            if samples[(start-clock['start_frame'])*2:(end-clock['start_frame'])*2]!=original[(start-previous['start_frame'])*2:(end-previous['start_frame'])*2]:raise LibraryError(422,'Overlapping frame clocks contain different PCM. Restart the microphone with a new stream ID; original saved audio is retained.')
        return {**clock,'pcm_sha256':digest(samples)}

    @staticmethod
    def register(db,rid,clock):
        if clock:db.execute('INSERT INTO recording_frame_sources VALUES (?,?,?,?,?,?,?)',(rid,clock['stream_id'],clock['start_frame'],clock['end_frame'],clock['pcm_sha256'],int(clock.get('interrupted',False)),timestamp()))

    def state(self,db,rid):
        if not self.supported(db):return {'eligible':True,'state':'legacy_runtime','excluded_word_ids':[]}
        row=db.execute('SELECT f.*,s.sample_rate,r.input_path,r.state AS recording_state FROM recording_frame_sources f JOIN microphone_streams s ON s.id=f.stream_id JOIN recordings r ON r.id=f.recording_id WHERE f.recording_id=?',(rid,)).fetchone()
        if not row:return {'eligible':True,'state':'unverifiable_manual_review','excluded_word_ids':[],'reason':'No shared frame clock: retain all words and review manually; no audio reuse was inferred.'}
        acceptance=db.execute('SELECT * FROM recording_frame_acceptances WHERE recording_id=?',(rid,)).fetchone()
        def owner_sources(owners):
            result=[]
            for owner in owners:
                source=db.execute('SELECT r.original_text,t.user_text FROM recordings r JOIN conversation_turns t ON t.id=r.turn_id WHERE r.id=?',(owner['recording_id'],)).fetchone()
                if source:result.append({'recording_id':owner['recording_id'],'turn_id':owner['turn_id'],'original_text':source['original_text'],'accepted_turn_text':source['user_text']})
            return result
        if acceptance and acceptance['review_event_id']:
            event=db.execute('SELECT * FROM frame_review_events WHERE id=?',(acceptance['review_event_id'],)).fetchone();evidence=json.loads(event['evidence_json'])
            return {**evidence,'eligible':True,'state':'accepted_frame_review','review_event_id':event['id'],'owner_sources':owner_sources(evidence['owners'])}
        if acceptance:return {'eligible':True,'state':'accepted_distinct_frames','excluded_word_ids':[],'review_event_id':None,'clock':{k:row[k] for k in ('stream_id','sample_rate','start_frame','end_frame')}}
        analysis=db.execute('SELECT * FROM recording_analyses WHERE recording_id=? ORDER BY revision DESC LIMIT 1',(rid,)).fetchone()
        owners=[dict(r) for r in db.execute('SELECT f.*,a.turn_id FROM recording_frame_sources f JOIN recording_frame_acceptances a ON a.recording_id=f.recording_id WHERE f.stream_id=? AND f.recording_id!=? AND f.start_frame<? AND f.end_frame>? ORDER BY f.created_at,f.recording_id',(row['stream_id'],rid,row['end_frame'],row['start_frame']))]
        intervals=[(max(row['start_frame'],o['start_frame']),min(row['end_frame'],o['end_frame'])) for o in owners]
        if intervals:
            try:
                original=pcm(self.raw(row),row)
                if digest(original)!=row['pcm_sha256']:raise LibraryError(422,'Original PCM changed; do not infer reused words.')
                for owner in owners:
                    source=db.execute('SELECT f.*,r.input_path FROM recording_frame_sources f JOIN recordings r ON r.id=f.recording_id WHERE f.recording_id=?',(owner['recording_id'],)).fetchone()
                    previous=pcm(self.raw(source),{**dict(source),'sample_rate':row['sample_rate']})
                    if digest(previous)!=owner['pcm_sha256']:raise LibraryError(422,'Earlier accepted PCM changed; do not infer reused words.')
                    left=max(row['start_frame'],owner['start_frame']);right=min(row['end_frame'],owner['end_frame'])
                    if original[(left-row['start_frame'])*2:(right-row['start_frame'])*2]!=previous[(left-owner['start_frame'])*2:(right-owner['start_frame'])*2]:raise LibraryError(422,'Reused source frames differ from accepted PCM.')
            except LibraryError as exc:return {'eligible':False,'state':'frame_evidence_unavailable','excluded_word_ids':[],'reason':exc.detail,'requires_word_analysis':False}
        excluded=[];ambiguous=[];rate=row['sample_rate'];clock={'stream_id':row['stream_id'],'sample_rate':rate,'start_frame':row['start_frame'],'end_frame':row['end_frame']}
        if analysis and intervals:
            # resample_poly compensates linear-phase delay; guard its FIR support
            # before excluding a word near a reused/new boundary. At 16 kHz no
            # resampling takes place. Unknown segment timing is never deduped.
            try:excluded,ambiguous=word_dispositions(clock,json.loads(analysis['transcript_json']),intervals)
            except ValueError as exc:raise LibraryError(422,str(exc)) from exc
        evidence={'clock':clock,'analysis_id':analysis['id'] if analysis else None,'owners':owners,'overlap_intervals':[list(x) for x in intervals],'excluded_word_ids':excluded,'ambiguous_word_ids':ambiguous,'interrupted':bool(row['interrupted'])}
        etag=digest(encoded(evidence).encode());requires=bool(intervals or row['interrupted'])
        event=db.execute('SELECT * FROM frame_review_events WHERE recording_id=? AND expected_etag=? ORDER BY created_at DESC,id DESC LIMIT 1',(rid,etag)).fetchone()
        return {**evidence,'expected_etag':etag,'review_event_id':event['id'] if event else None,'eligible':not requires or bool(event),'state':'reviewed_frames' if event else 'frame_review_required' if requires else 'distinct_frames','requires_word_analysis':bool(intervals and not analysis),'owner_sources':owner_sources(owners)}

    def decide(self,aid,rid,body):
        values=body.model_dump(mode='json');request_hash=digest(encoded(values).encode())
        with self.library.transaction() as db:
            known=db.execute('SELECT * FROM frame_review_events WHERE client_id=? AND command_id=?',(values['client_id'],values['command_id'])).fetchone()
            if known:
                if known['recording_id']!=rid or known['request_hash']!=request_hash:raise LibraryError(409,'Frame-review command belongs to another source.')
                return {'created':False,'event_id':known['id'],'frames':self.state(db,rid)}
            active=self.store._active(db,aid,values['client_id']);capture=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
            if not capture or any(capture[k]!=active[k] for k in ('character_id','conversation_id','client_id')) or capture['state']!='review':raise LibraryError(409,'Review frames in their original pending conversation and recorder session.')
            state=self.state(db,rid)
            if state.get('expected_etag')!=body.expected_etag or state['state']!='frame_review_required':raise LibraryError(409,'Frame ownership changed or no review is needed. Reload this source.')
            if state['requires_word_analysis']:raise LibraryError(409,'Analyze the source words before reviewing reused audio.')
            if not body.reason.strip():raise LibraryError(422,'Record the reason for this frame review.')
            event=identifier();evidence={k:state[k] for k in ('clock','analysis_id','owners','overlap_intervals','excluded_word_ids','ambiguous_word_ids','interrupted')}
            db.execute('INSERT INTO frame_review_events VALUES (?,?,?,?,?,?,?,?,?,?)',(event,rid,state['analysis_id'],values['client_id'],values['command_id'],request_hash,body.expected_etag,body.reason.strip(),encoded(evidence),timestamp()))
            self.store._event(db,active,'source.frames_reviewed',{'recording_id':rid,'event_id':event})
            return {'created':True,'event_id':event,'frames':self.state(db,rid)}

    def validate(self,db,rid,members=None,correcting=False):
        state=self.state(db,rid)
        if not state['eligible']:raise LibraryError(409,'Review reused/interrupted audio frames first. Original words are retained.')
        event=state.get('review_event_id');excluded=set(state.get('excluded_word_ids',[]))
        if members is not None:
            for member in members:
                if (str(member.source.frame_review_event_id) if member.source.frame_review_event_id else None)!=event:raise LibraryError(409,'Source frame review changed. Reload and confirm the current source-word boundaries.')
                ids=set(member.source.word_ids)
                if ids&excluded and (not ids<=excluded or member.audible is not False):raise LibraryError(422,'Keep proven reused words in separate inaudible contributions; do not drop original words or mix them with new speech.')
        elif excluded:raise LibraryError(409,'Use complete source-word review to exclude reused audio; a whole transcript cannot bypass it.')
        return event

    @staticmethod
    def bind(db,rid,tid,event=None):
        if SourceFrames.supported(db) and db.execute('SELECT 1 FROM recording_frame_sources WHERE recording_id=?',(rid,)).fetchone():db.execute('INSERT OR IGNORE INTO recording_frame_acceptances VALUES (?,?,?,?)',(rid,tid,event,timestamp()))
