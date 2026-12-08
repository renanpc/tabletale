"""Allowlisted NPC-visible fields; private roster/attribution objects never serialize."""
import re


def public_speaker(value):
    if not value:return None
    name=value.get('name_known_to_npc')
    result={'role':value.get('role','gm_narration'), 'contact_ref':value.get('contact_ref'),
            'familiarity':value.get('familiarity','new_unnamed'),
            'name_known_to_npc':{'value':name['value'],'basis':name.get('basis'),'certainty':'reported'} if isinstance(name,dict) and isinstance(name.get('value'),str) else None}
    if value.get('known_aliases'):result['known_aliases']=[a for a in value['known_aliases'] if isinstance(a,str) and len(a)<=120][:8]
    if value.get('recognition')=='unrecognized_portrayal':result['recognition']='unrecognized_portrayal'
    return result


def complete_utterance(text):
    return bool(re.search(r'\w',text) and re.search(r'''[.!?…]["'”’\)\]]*\s*$''',text))


def public_introductions(values,resolved=False):
    result=[]
    for value in (values or [])[:8]:
        if not isinstance(value,dict) or value.get('subject') not in {'self','other'}:continue
        name=value.get('name' if resolved else 'name_candidate')
        if not isinstance(name,str) or not name.strip() or len(name)>120:continue
        if resolved:
            reference=value.get('contact_ref')
            if not isinstance(reference,str):continue
            result.append({'name':name,'subject':value['subject'],'contact_ref':reference,'certainty':'reported'})
        else:result.append({'name_candidate':name,'subject':value['subject'],'status':'unresolved_no_participant_binding'})
    return result


def public_group(values):
    """Keep group metadata private even if a future caller passes raw members."""
    result=[];overlaps={}
    for item in (values or [])[:32]:
        if not isinstance(item,dict) or not isinstance(item.get('text'),str):continue
        speaker=public_speaker(item.get('speaker')) or {'role':'gm_narration'}
        if speaker['role']=='out_of_character':continue
        groups=[]
        from uuid import UUID
        for value in (item.get('simultaneous_groups') or [])[:8]:
            if isinstance(value,str) and re.fullmatch(r'overlap-[1-8]',value):groups.append(value);continue
            try:reference=str(UUID(value))
            except (ValueError,TypeError,AttributeError):continue
            if reference not in overlaps:overlaps[reference]='overlap-'+str(len(overlaps)+1)
            groups.append(overlaps[reference])
        result.append({'speaker':speaker,'text':item['text'],**({'simultaneous_groups':groups} if groups else {}),
                       'accepted_introductions':public_introductions(item.get('accepted_introductions'),True),
                       'unresolved_introductions':public_introductions(item.get('unresolved_introductions'))})
    return result
