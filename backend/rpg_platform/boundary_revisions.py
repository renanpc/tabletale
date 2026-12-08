"""Append-only acoustic boundary lineage, independent of NPC-visible dialogue."""
import copy
import json
from .library import LibraryError

def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True)

def units(member):
    source=member.get('source')
    return [('word',source['recording_id'],source['analysis_id'],i) for i in source['word_ids']] if source else [('typed',member['id'])]

def lineage(before,after):
    """Keep every original word/typed anchor exactly once and in source order."""
    old=[u for member in before for u in units(member)];new=[u for member in after for u in units(member)]
    if not any(member.get('source') for member in before):raise LibraryError(422,'Boundary revision requires accepted source words. Use the ordinary text/speaker correction editor.')
    if old!=new or len(set(old))!=len(old):raise LibraryError(422,'Keep every original source word and typed contribution in its original order exactly once. No new or missing source words are allowed.')
    lookup={u:member for member in before for u in units(member)};result=[]
    for member in after:
        overlaps=[]
        for u in units(member):
            previous=lookup[u];source=member.get('source');old_source=previous.get('source')
            if source and {k:v for k,v in source.items() if k!='word_ids'}!={k:v for k,v in old_source.items() if k!='word_ids'}:raise LibraryError(422,'Preserve each word’s original recording, analysis, frame and recovery evidence when changing boundaries.')
            if not overlaps or overlaps[-1]['before_id']!=previous['id']:overlaps.append({'before_id':previous['id'],'word_ids':[]})
            if source:overlaps[-1]['word_ids'].append(u[-1])
        result.append({'after_id':member['id'],'source':{k:member['source'][k] for k in ('recording_id','analysis_id')} if member.get('source') else None,'parts':overlaps})
    return result

def frozen_sources(before,frozen,after):
    lookup={u:member for member in before for u in units(member)};result={}
    for member in after:
        originals=list({lookup[u]['id']:lookup[u] for u in units(member)}.values())
        value={'source':member,'actor':None,'freeze_actor':False,'subject_contacts':{},'rebind_subject':any(member.get('introduction_subject')!=old.get('introduction_subject') for old in originals)}
        if all(member['attribution']==old['attribution'] and member['role']==old['role'] for old in originals):
            actors=[frozen[old['id']]['actor'] for old in originals]
            fingerprints={encoded({'private':actor['private'],'contact_ref':actor['public'].get('contact_ref'),'role':actor['public']['role']}) if actor else 'gm' for actor in actors}
            if len(fingerprints)!=1:raise LibraryError(409,'These source words have different frozen portrayals. Correct their assignments explicitly before merging them.')
            value.update(actor=copy.deepcopy(actors[0]),freeze_actor=True)
        if member.get('introduction_subject') and all(member['introduction_subject']==old.get('introduction_subject') for old in originals):
            subjects=[frozen[old['id']].get('subject_contacts',{}) for old in originals]
            if len({encoded(s) for s in subjects})!=1:raise LibraryError(409,'These source words introduce different frozen participants. Correct the introduced subject explicitly before merging.')
            value['subject_contacts']=copy.deepcopy(subjects[0])
        result[member['id']]=value
    return result
