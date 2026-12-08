"""Deterministic open-set matching; scores are similarities, not probabilities."""
import numpy as np
from .library import LibraryError

CALIBRATION_PROTOCOL='open-set-windows-v2'
CALIBRATION_STRATEGY='separation-headroom-v1'
ENROLLMENT_PROTOCOL='enrolled-voices-v1'
ENROLLMENT_THRESHOLD=.80
ENROLLMENT_MARGIN=.10


def unit_vector(value,dimension=None):
    if not isinstance(value,list) or not 1<=len(value)<=1024 or (dimension and len(value)!=dimension):raise LibraryError(422,'Speaker embedding dimension is invalid.')
    try:array=np.asarray(value,dtype=np.float64)
    except (ValueError,TypeError) as exc:raise LibraryError(422,'Invalid speaker vector.') from exc
    if array.ndim!=1 or not np.isfinite(array).all() or np.linalg.norm(array)<1e-8:raise LibraryError(422,'Invalid speaker vector.')
    return array/np.linalg.norm(array)


def ranked(vector,profiles):
    query=unit_vector(vector)
    scores=[]
    for profile in profiles:
        tags={}
        for sample in profile['samples']:tags.setdefault(sample['tag'],[]).append(unit_vector(sample['embedding'],len(vector)))
        prototypes=[np.mean(samples,axis=0) for samples in tags.values()]
        score=max(float(np.dot(query,p/np.linalg.norm(p))) for p in prototypes if np.linalg.norm(p)>1e-8)
        scores.append({'player_id':profile['player_id'],'profile_id':profile['id'],'revision_id':profile['revision_id'],'score':score})
    return sorted(scores,key=lambda item:(-item['score'],item['player_id']))


def decide(vector,profiles,threshold,margin,windows=()):
    scores=ranked(vector,profiles)
    if not scores:return {'state':'unknown','player_id':None,'reason':'No compatible enrolled speakers.','candidates':[]}
    best=scores[0];second=scores[1]['score'] if len(scores)>1 else -1.
    state='matched' if best['score']>=threshold and best['score']-second>=margin else 'unknown' if best['score']<threshold else 'uncertain'
    reason='Calibrated match.' if state=='matched' else 'No enrolled speaker meets the calibrated threshold.' if state=='unknown' else 'Two enrolled speakers are too similar for a safe match.'
    if state=='matched' and windows:
        winners=[ranked(window,profiles)[0]['player_id'] for window in windows]
        if sum(w==best['player_id'] for w in winners)/len(winners)<.8:
            state='uncertain';reason='Speaker windows disagree; review mixed speech or a changed voice.'
    return {'state':state,'player_id':best['player_id'] if state=='matched' else None,'reason':reason,'candidates':scores[:3],'score':best['score'],'runner_up_margin':best['score']-second}


def decide_enrolled(vector,profiles,windows=()):
    """A conservative starting point, including for a one-player campaign.

    This is not room calibration or a claim of measured open-set accuracy.
    Absolute window scores matter: with one profile every window trivially
    wins the ranking, even when it belongs to someone else.
    """
    result=decide(vector,profiles,ENROLLMENT_THRESHOLD,ENROLLMENT_MARGIN)
    if result['state']=='matched' and windows:
        votes=[decide(w,profiles,.75,ENROLLMENT_MARGIN) for w in windows]
        if sum(v['player_id']==result['player_id'] for v in votes)/len(votes)<.8:
            result.update(state='uncertain',player_id=None,reason='Voice windows do not agree strongly enough. Confirm who spoke.')
    if result['state']=='matched':result['reason']='Matched a saved player voice using default thresholds; optional room calibration has not been applied.'
    return result


def enrollment_operating_point(profiles):
    """Provisional ECAPA point using enrollment only, never live/test labels.

    Leave each original clip out of its own prototype before measuring genuine
    similarity and other-player confusion. This is not guest/room calibration.
    """
    if len(profiles)<2 or any(len(p['samples'])<3 for p in profiles):return None
    genuine=[];impostor=[];gaps=[]
    for profile in profiles:
        for index,sample in enumerate(profile['samples']):
            reduced=[{**p,'samples':[s for i,s in enumerate(p['samples']) if i!=index]} if p['id']==profile['id'] else p for p in profiles]
            scores=ranked(sample['embedding'],reduced)
            if scores[0]['player_id']!=profile['player_id']:return None
            negative=max(s['score'] for s in scores if s['player_id']!=profile['player_id'])
            genuine.append(scores[0]['score']);impostor.append(negative);gaps.append(scores[0]['score']-negative)
    if min(genuine)-max(impostor)<.12 or min(gaps)<.15:return None
    threshold=max(.5,(min(genuine)+max(impostor))/2)
    if threshold>min(genuine)-.03:return None
    return {'threshold':threshold,'margin':max(.10,min(.20,min(gaps)/3)),'strategy':'enrollment-only-loo-v1','room_calibrated':False,'enrollment_trials':len(genuine)}


def decide_ecapa(vector,profiles,windows=()):
    point=enrollment_operating_point(profiles)
    if point is None:
        result=decide_enrolled(vector,profiles,windows);result['operating_point']={'threshold':ENROLLMENT_THRESHOLD,'margin':ENROLLMENT_MARGIN,'strategy':'conservative-default-no-enrollment-separation','room_calibrated':False};return result
    result=decide(vector,profiles,point['threshold'],point['margin'])
    if result['state']=='matched' and windows:
        votes=[decide(w,profiles,max(.5,point['threshold']-.05),point['margin']) for w in windows]
        if sum(v['player_id']==result['player_id'] for v in votes)/len(votes)<.8:result.update(state='uncertain',player_id=None,reason='Voice windows do not agree strongly enough. Confirm who spoke.')
    result['operating_point']=point
    if result['state']=='matched':result['reason']='Matched ECAPA enrollment-only separation checks. Optional room/guest calibration has not been applied.'
    return result


def calibrate(profiles,probes):
    """Maximize known coverage with zero calibration errors, then separation.

    Only original calibration probes participate. Conservative threshold/margin
    tie breakers apply after headroom, not at the expense of live tolerance.
    """
    known=[p for p in probes if p['expected_player_id'] is not None];guests=[p for p in probes if p['expected_player_id'] is None]
    if len(profiles)<2 or len(known)<4 or len(guests)<2 or any(sum(p['expected_player_id']==profile['player_id'] for p in known)<2 for profile in profiles):
        raise LibraryError(422,'Calibrate with at least two enrolled players, two separate calibration clips per player, and two guest clips.')
    measurements=[]
    for probe in probes:
        scores=ranked(probe['embedding'],profiles);best=scores[0]['player_id'];windows=probe.get('windows',())
        consistent=not windows or sum(ranked(w,profiles)[0]['player_id']==best for w in windows)/len(windows)>=.8
        measurements.append((probe,scores,consistent))
    scores=sorted({s[0]['score'] for _,s,_ in measurements})
    gaps=sorted({s[0]['score']-s[1]['score'] for _,s,_ in measurements})
    thresholds=sorted(set([.35,.95]+[min(.99,max(.0,s+offset)) for s in scores for offset in (-.001,.001)]+[(a+b)/2 for a,b in zip(scores,scores[1:]) if 0<=(a+b)/2<=.99]))
    margins=sorted(set([.03,.05,.08,.10,.12,.15,.20,.25]+[(a+b)/2 for a,b in zip(gaps,gaps[1:]) if .03<=(a+b)/2<=.25]))
    best=None
    for threshold in thresholds:
        for margin in margins:
            accepted=errors=correct=0;slacks=[]
            for probe,scores,consistent in measurements:
                top=scores[0];gap=top['score']-(scores[1]['score'] if len(scores)>1 else -1.)
                match=consistent and top['score']>=threshold and gap>=margin
                if match:
                    accepted+=1
                    if top['player_id']==probe['expected_player_id']:
                        correct+=1;slacks.append(min(top['score']-threshold,gap-margin))
                    else:errors+=1
                elif consistent and top['player_id']!=probe['expected_player_id']:
                    # A negative recording is rejected by either gate. Leave
                    # space around that separation instead of hugging the
                    # weakest known practice recording with a maximal cutoff.
                    slacks.append(max(threshold-top['score'],margin-gap))
            headroom=min(slacks) if slacks else 0.
            value=(correct,-errors,headroom,threshold,margin)
            if errors==0 and correct>0 and (best is None or value>best[0]):best=(value,threshold,margin,correct,accepted)
    if not best:raise LibraryError(409,'Calibration cannot safely separate this group. Add cleaner independent samples or try the other CPU model; manual attribution remains available.')
    value,threshold,margin,correct,accepted=best
    return {'threshold':threshold,'margin':margin,'metrics':{'protocol_version':CALIBRATION_PROTOCOL,'operating_point_strategy':CALIBRATION_STRATEGY,'separation_headroom':value[2],'known_trials':len(known),'guest_trials':len(guests),'correct_matches':correct,'false_matches':0,'accepted':accepted,'known_coverage':correct/len(known),'scope':'calibration_only','release_quality_proven':False,'detail':'An operating point for these calibration recordings only, including separation headroom and the runtime window-consistency gate. Evaluate independent held-out room recordings before trusting live recognition.'}}
