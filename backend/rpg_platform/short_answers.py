"""Short-answer identity from independent, duration-matched enrollment clips.

No previous-speaker state or live/test labels participate. Derived references
are held only in memory and invalidated by model/profile/room-check changes.
"""
import hashlib,json
import numpy as np
from .speaker_matching import unit_vector,ENROLLMENT_PROTOCOL

POLICY='duration-matched-enrollment-v1'
BUCKETS={'tiny':{'limit':.75,'margin':.15,'support':3},'short':{'limit':1.6,'margin':.12,'support':2},'brief':{'limit':2.8,'margin':.10,'support':2}}


def bucket_for(seconds):
    if seconds<.35:return None
    return next((key for key,rule in BUCKETS.items() if seconds<=rule['limit']),None)


def scores(vector,people,bucket,*,exclude=None,support=2):
    query=unit_vector(vector);ranked=[]
    for person in people:
        clips=[]
        for clip in person['clips']:
            if clip['sha256']==exclude:continue
            features=clip['references'].get(bucket,[])
            if not features:continue
            score=max(float(np.dot(query,unit_vector(v,len(vector)))) for v in features)
            clips.append((score,clip['sha256']))
        clips.sort(reverse=True)
        if len(clips)<support:continue
        top=clips[:support]
        ranked.append({'player_id':person['player_id'],'profile_id':person['id'],'revision_id':person['revision_id'],'score':sum(v[0] for v in top)/support,'supporting_originals':len(top)})
    return sorted(ranked,key=lambda v:(-v['score'],v['player_id']))


def fit(people,guests=()):
    points={}
    hashes=[c['sha256'] for p in people for c in p['clips']]
    if len(people)<2 or len(set(hashes))!=len(hashes):return points
    for key,rule in BUCKETS.items():
        options=[]
        # Select reference duration using original enrollment folds only. A
        # half-second query may benefit from a steadier 1–1.8s reference.
        for reference_bucket in BUCKETS:
            positives=[];negatives=[]
            for person in people:
                for clip in person['clips']:
                    for vector in clip['references'].get(key,[]):
                        ranked=scores(vector,people,reference_bucket,exclude=clip['sha256'],support=2)
                        genuine=next((v['score'] for v in ranked if v['player_id']==person['player_id']),None)
                        others=[v['score'] for v in ranked if v['player_id']!=person['player_id']]
                        if genuine is None or not others:continue
                        negatives.extend(others);positives.append((genuine,max(others)))
            for clip in guests:
                for vector in clip['references'].get(key,[]):
                    negatives.extend(v['score'] for v in scores(vector,people,reference_bucket,support=2))
            if not positives or not negatives:continue
            genuine_low=float(np.quantile([v[0] for v in positives],.1));impostor=max(negatives)
            if genuine_low-impostor<.05:continue
            threshold=max(impostor+.025,(impostor+genuine_low)/2)
            accepted=sum(score>=threshold and score-other>=rule['margin'] for score,other in positives)
            if threshold>=.98 or not accepted:continue
            point={'threshold':threshold,'margin':rule['margin'],'support':rule['support'],'reference_bucket':reference_bucket,'strategy':POLICY,'enrollment_trials':len(positives),'enrollment_accepted':accepted,'impostor_ceiling':impostor,'separation_headroom':genuine_low-impostor,'guest_sources':len(guests)}
            options.append(((accepted,genuine_low-impostor,reference_bucket==key),point))
        if options:
            ordered=[v[1] for v in sorted(options,key=lambda v:v[0],reverse=True)]
            points[key]={**ordered[0],'variants':ordered}
    return points


def calibration(service,db,session,profiles):
    from .speaker_matching import CALIBRATION_PROTOCOL
    scope=service._calibration_scope(db,session,profiles)
    row=next((r for r in db.execute('SELECT * FROM speaker_calibrations WHERE session_id=? AND model_id=? ORDER BY created_at DESC,id DESC',(session,service.identity)) if json.loads(r['profile_set_json'])==scope and json.loads(r['metrics_json']).get('protocol_version')==CALIBRATION_PROTOCOL),None)
    return scope,dict(row) if row else None


async def bank(service,session,profiles):
    if not hasattr(service.engine,'short_references') or len(profiles)<2:return None
    with service.library.db.connect() as db:
        scope,room=calibration(service,db,session,profiles)
        key=hashlib.sha256(json.dumps([POLICY,service.identity,scope,room['id'] if room else None],sort_keys=True).encode()).hexdigest()
        cached=getattr(service,'short_answer_banks',{}).get(key)
        if cached is not None:return cached
        people=[];sources=[]
        for profile in profiles:
            row=db.execute('SELECT sample_ids_json FROM speaker_profile_revisions WHERE id=?',(profile['revision_id'],)).fetchone()
            if not row:return None
            samples=[dict(db.execute('SELECT * FROM speaker_enrollments WHERE id=?',(rid,)).fetchone()) for rid in json.loads(row['sample_ids_json'])]
            if len(samples)<3 or any(s['state']!='confirmed' or s['model_id']!=service.identity for s in samples):return None
            # Cover both saved styles without unbounded startup work for
            # profiles with many historical enrollment clips.
            selected=[]
            for tag in ('natural','acting'):
                candidate=next((s for s in samples if s['sample_tag']==tag),None)
                if candidate:selected.append(candidate)
            samples=selected+[s for s in samples if s not in selected]
            samples=samples[:4]
            people.append({**profile,'clips':[]});sources.append(samples)
        guest_rows=[]
        if room:
            for rid in json.loads(room['probe_ids_json']):
                probe=db.execute("SELECT * FROM speaker_probes WHERE id=? AND split='calibration' AND expected_player_id IS NULL AND model_id=?",(rid,service.identity)).fetchone()
                if probe:guest_rows.append(dict(probe))
        if len(guest_rows)>16:return None # Never silently omit negative calibration evidence.
    async def references(row):
        path=service._path(row['normalized_path'])
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Enrollment source changed; short recognition stays manual.')
        result=await service.engine.short_references(path)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Enrollment source changed while extracting references.')
        if not result.get('eligible') or result.get('metadata',{}).get('model_id')!=service.identity:raise ValueError('No compatible short enrollment references.')
        values=result.get('references',{})
        if set(values)!=set(BUCKETS) or any(not 3<=len(v)<=5 for v in values.values()):raise ValueError('Incomplete duration-matched enrollment references.')
        return {'sha256':row['sha256'],'references':{k:[unit_vector(v,service.dimension).tolist() for v in values[k]] for k in BUCKETS}}
    for person,rows in zip(people,sources):
        for row in rows:person['clips'].append(await references(row))
    guests=[await references(row) for row in guest_rows]
    with service.library.db.connect() as db:
        current=service._profiles(db,session);current_scope,current_room=calibration(service,db,session,current)
        if current_scope!=scope or (current_room['id'] if current_room else None)!=(room['id'] if room else None):return None
    value={'people':people,'points':fit(people,guests),'scope':scope,'calibration_id':room['id'] if room else None,'fingerprint':key}
    if not hasattr(service,'short_answer_banks'):service.short_answer_banks={}
    if len(service.short_answer_banks)>=8:service.short_answer_banks.clear()
    service.short_answer_banks[key]=value
    return value


async def identify(service,session,profiles,raw,*,contextual=False):
    if not raw.get('eligible'):return None
    seconds=raw.get('quality',{}).get('voiced_seconds',0);bucket=bucket_for(seconds)
    if not bucket or raw.get('metadata',{}).get('model_id')!=service.identity:return None
    reference=await bank(service,session,profiles)
    if not reference or bucket not in reference['points']:return None
    policies=reference['points'][bucket].get('variants',[reference['points'][bucket]])
    accepted=[];winners=set()
    for point in policies:
        if contextual:
            # Only complete-turn verification opts in, after its whole-source
            # threshold/margin passed. Reuse its existing 0.05 window allowance
            # without crossing the independently measured negative ceiling.
            point={**point,'standalone_threshold':point['threshold'],'threshold':max(point['threshold']-.05,point['impostor_ceiling']+.025),'context_allowance':.05}
        ranked=scores(raw['embedding'],reference['people'],point['reference_bucket'],support=point['support'])
        if len(ranked)<2:return None
        best=ranked[0];gap=best['score']-ranked[1]['score'];winners.add(best['player_id'])
        if best['score']>=point['threshold'] and gap>=point['margin']:
            accepted.append(((best['score']-point['threshold'])/max(.01,1-point['threshold']),point,ranked,gap))
    # All qualified reference durations must rank the same current voice;
    # one must also meet its independently trained absolute/margin gates.
    if len(winners)!=1 or not accepted:return None
    _,point,ranked,gap=max(accepted,key=lambda v:v[0]);best=ranked[0]
    return {'state':'matched','player_id':best['player_id'],'score':best['score'],'runner_up_margin':gap,'candidates':ranked[:3],'matching_basis':ENROLLMENT_PROTOCOL,'profile_scope':reference['scope'],'calibration_id':None,'operating_point':point,'release_quality_proven':False,'reason':'Short answer independently matches duration-matched examples from multiple original enrollment recordings.','short_answer_evidence':{'policy':POLICY,'bucket':bucket,'supporting_originals':best['supporting_originals'],'reference_durations_agree':len(winners)==1,'reference_fingerprint':reference['fingerprint'],'calibration_id':reference['calibration_id'],'voiced_seconds':seconds,'contextual':contextual}}


def valid(service,db,session,profiles,decision):
    evidence=decision.get('short_answer_evidence',{})
    scope,room=calibration(service,db,session,profiles)
    expected=hashlib.sha256(json.dumps([POLICY,service.identity,scope,room['id'] if room else None],sort_keys=True).encode()).hexdigest()
    return evidence.get('policy')==POLICY and evidence.get('reference_fingerprint')==expected and scope==decision.get('profile_scope') and evidence.get('calibration_id')==(room['id'] if room else None)
