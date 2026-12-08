"""Private corpus statistics; no NPC context or recognition training here."""
from collections import Counter,defaultdict
from html import escape
from math import sqrt


def duration_bucket(seconds):
    if seconds is None:return 'unknown'
    for boundary,label in ((2,'under_2s'),(5,'2_to_under_5s'),(10,'5_to_under_10s'),(30,'10_to_under_30s')):
        if seconds<boundary:return label
    return '30_to_60s'


def rate(numerator,denominator):
    if type(numerator) is not int or type(denominator) is not int or not 0<=numerator<=denominator:raise ValueError('Invalid rate counts.')
    if denominator==0:return {'numerator':0,'denominator':0,'estimate':None,'ci95':None}
    z=1.959963984540054;p=numerator/denominator;scale=1+z*z/denominator
    center=(p+z*z/(2*denominator))/scale;radius=z*sqrt(p*(1-p)/denominator+z*z/(4*denominator**2))/scale
    return {'numerator':numerator,'denominator':denominator,'estimate':p,'ci95':{'method':'two-sided 95% Wilson, trial-level','low':0. if numerator==0 else max(0.,center-radius),'high':1. if numerator==denominator else min(1.,center+radius)}}


def aggregate(trials):
    known=[t for t in trials if t['truth_kind']=='known'];negative=[t for t in trials if t['truth_kind']!='known']
    eligible_known=[t for t in known if t['eligible'] is True];eligible_negative=[t for t in negative if t['eligible'] is True]
    guests=[t for t in negative if t['truth_kind']=='guest'];eligible_guests=[t for t in guests if t['eligible'] is True]
    matched=lambda rows:[t for t in rows if t['state']=='matched']
    correct=lambda rows:[t for t in matched(rows) if t['predicted_player_id']==t['expected_speaker_id']]
    wrong=lambda rows:[t for t in matched(rows) if t['predicted_player_id']!=t['expected_speaker_id']]
    confusion=defaultdict(Counter)
    for t in trials:
        truth=t['expected_speaker_id'] if t['truth_kind']=='known' else '<'+t['truth_kind']+'>'
        predicted=t['predicted_player_id'] if t['state']=='matched' else '<'+t['state']+'>'
        confusion[truth][predicted]+=1
    metrics={
        'known_wrong_eligible':rate(len(wrong(eligible_known)),len(eligible_known)),
        'known_wrong_all':rate(len(wrong(known)),len(known)),
        'known_wrong_given_automatic':rate(len(wrong(known)),len(matched(known))),
        'known_correct_coverage_eligible':rate(len(correct(eligible_known)),len(eligible_known)),
        'known_correct_coverage_all':rate(len(correct(known)),len(known)),
        'known_automatic_coverage_eligible':rate(len(matched(eligible_known)),len(eligible_known)),
        'negative_false_accept_eligible':rate(len(matched(eligible_negative)),len(eligible_negative)),
        'negative_false_accept_all':rate(len(matched(negative)),len(negative)),
        'guest_false_accept_eligible':rate(len(matched(eligible_guests)),len(eligible_guests)),
        'guest_false_accept_all':rate(len(matched(guests)),len(guests)),
        'all_abstention':rate(sum(t['state']!='matched' for t in trials),len(trials)),
        'quality_rejection':rate(sum(t['state']=='ineligible' for t in trials),len(trials)),
        'processing_error':rate(sum(t['state']=='processing_error' for t in trials),len(trials)),
    }
    checks={}
    for name,key,relation,target in [('known_error_point','known_wrong_eligible','max',.01),('known_coverage_point','known_correct_coverage_eligible','min',.90),('negative_error_point','negative_false_accept_all','max',.01),('guest_error_point','guest_false_accept_all','max',.01)]:
        measure=metrics[key];checks[name]={'target':target,'comparison':relation,'met':None if measure['estimate'] is None else measure['estimate']<=target if relation=='max' else measure['estimate']>=target,'ci95_supports_target':None if measure['ci95'] is None else measure['ci95']['high']<=target if relation=='max' else measure['ci95']['low']>=target}
    return {'trials':len(trials),'known_trials':len(known),'negative_trials':len(negative),'eligible_known_trials':len(eligible_known),'eligible_negative_trials':len(eligible_negative),'states':dict(Counter(t['state'] for t in trials)),'metrics':metrics,'confusion':{k:dict(v) for k,v in sorted(confusion.items())},'numerical_target_checks_only':checks,'minimum_trial_counts_met':len(eligible_known)>=300 and len(negative)>=300,'full_feature_qualified':False}


def summarize(trials):
    result={'overall':aggregate(trials),'slices':{}}
    for field in ('language','style','condition','duration_bucket','sitting','physical_speaker_id','truth_kind'):
        groups=defaultdict(list)
        for row in trials:groups[row.get(field) or '<unannotated>'].append(row)
        result['slices'][field]={key:aggregate(rows) for key,rows in sorted(groups.items())}
    result['uncertainty_caveat']='Wilson intervals describe nominal independent trial-level binomial uncertainty. Repeated speakers/sittings can be correlated; these intervals do not account for clustering or establish room/generalization quality.'
    return result


def markdown(report):
    lines=['# Private speaker corpus evaluation','',f"Status: {report['status']}. Full feature qualified: **false**.",'','This report contains private source/physical-speaker identifiers and scores. No embeddings are included. No NPC knowledge or casting is changed.','',f"Declared corpus: `{report['corpus_kind']}`. Manifest SHA-256: `{report['manifest_sha256']}`.",'',f"Calibration protocol: `{report['calibration_protocol']}`. Thresholds use calibration only; held-out answers never tune them.",'']
    def show(m):
        if m['denominator']==0:return '0/0 · insufficient'
        return f"{m['numerator']}/{m['denominator']} = {m['estimate']:.2%} (95% Wilson {m['ci95']['low']:.2%}–{m['ci95']['high']:.2%})"
    for key,model in report['models'].items():
        lines += [f'## {key}', '',f"Status: {model['status']}.",'']
        if model.get('error'):lines += [model['error'],'']
        if model.get('quality_by_split'):
            lines += ['| Split | Processed | Eligible | Ineligible | Processing errors |','|---|---:|---:|---:|---:|']
            for split,q in model['quality_by_split'].items():lines.append(f"| {split} | {q['processed']} | {q['eligible']} | {q['ineligible']} | {q['processing_error']} |")
            lines.append('')
        if not model.get('statistics'):continue
        stats=model['statistics'];lines += ['| Scope | Trials | Known wrong / eligible | Correct coverage / eligible | Negative false accept / all | Abstention / all |','|---|---:|---|---|---|---|']
        def row(label,s):
            m=s['metrics'];safe=escape(str(label)).replace('|','\\|').replace('\n',' ')
            return f"| {safe} | {s['trials']} | {show(m['known_wrong_eligible'])} | {show(m['known_correct_coverage_eligible'])} | {show(m['negative_false_accept_all'])} | {show(m['all_abstention'])} |"
        lines.append(row('Overall',stats['overall']))
        for field in ('language','style','condition','duration_bucket','sitting','physical_speaker_id','truth_kind'):
            for value,slice_ in stats['slices'][field].items():lines.append(row(field+': '+value,slice_))
        lines += ['', '### Overall rates and denominators','','| Measure | Numerator / denominator, estimate and interval |','|---|---|']
        for name,measure in stats['overall']['metrics'].items():lines.append('| '+name+' | '+show(measure)+' |')
        lines += ['', '### Confusion counts','','| Declared truth | Decision / predicted physical speaker | Count |','|---|---|---:|']
        for truth,outcomes in stats['overall']['confusion'].items():
            for predicted,count in outcomes.items():lines.append(f'| `{truth}` | `{predicted}` | {count} |')
        lines += ['', 'Quality rejects, processing errors, eligible/all denominators and per-speaker confusion are retained in report.json; they are not silently dropped.', '',stats['uncertainty_caveat'],'']
    lines += ['## Dataset limitations','',*[f'- {item}' for item in report['limitations']],'','Numerical target checks apply only to this declared sample. Actual room/guest/acting/overlap/echo/phone and sustained-table gates remain required; this tool never marks the feature released.','']
    return '\n'.join(lines)
