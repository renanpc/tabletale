"""Frozen explicit speaker choices and automatic-recognition case controls."""
from uuid import UUID,uuid5
from .library import LibraryError


def bypassed(metadata):
    modes=metadata.get('recognition_modes')
    return bool(metadata.get('manual_speaker') or metadata.get('manual_role') or modes is not None and not modes['single'] and not modes['multiple'])


def bypass_draft(library,capture,transcript,analysis_id):
    from .table_store import TableStore
    metadata=capture['speaker']['capture'];selection=metadata.get('manual_speaker');role=metadata.get('manual_role')
    manual=bool(selection or role);reason='Speaker chosen before recording.' if manual else 'Automatic recognition is off. Choose who spoke.'
    decision={'state':'manual' if manual else 'disabled','reason':reason,'candidates':[]}
    if selection:
        try:
            with library.db.connect() as db:decision['preview']=TableStore(library).resolve(db,capture['character_id'],selection)
            decision['suggested_selection']=selection
        except LibraryError as exc:manual=False;decision.update(state='uncertain',reason='Saved player assignment changed. Confirm who spoke. '+exc.detail)
    elif role:decision['role']=role
    ids=list(range(len(transcript['words'])))
    span={'id':str(uuid5(UUID(analysis_id),':'.join(map(str,ids)))),'order':0,'text':transcript['text'].strip(),'source_text':transcript['text'],
          'word_ids':ids,'start_sample':min(w['start_sample'] for w in transcript['words']),'end_sample':max(w['end_sample'] for w in transcript['words']),
          'speaker':None,'state':'manual','attribution_required':not manual,'transcript_review_required':False,'decision':decision}
    accepted=manual and not metadata.get('playback_active') and not metadata.get('repair')
    return {'original_text':transcript['text'],'sample_rate':16000,'sample_count':transcript['sample_count'],'source_word_count':len(ids),'utterances':[span],
            'automatic_acceptance':False,'manual_acceptance':accepted,'requires_review':not accepted,'recognition_bypassed':True}


def apply_modes(metadata,draft,diarization):
    modes=metadata.get('recognition_modes')
    if modes is None:return
    people={u['decision'].get('player_id') for u in draft['utterances'] if u['decision']['state']=='matched'}-{None}
    labels={s['speaker'] for s in diarization['segments'] if s['state']=='clean'}
    overlap=bool(diarization.get('overlap_spans')) or any(s['state']=='possible_overlap' for s in diarization['segments'])
    all_matched=all(u['decision']['state']=='matched' for u in draft['utterances'])
    case='multiple' if overlap or len(people)>1 or not all_matched and len(labels)>1 else 'single'
    draft['recognition_case']=case
    if not modes[case]:
        for u in draft['utterances']:u['decision']={'state':'disabled','reason':f'Automatic recognition for {case} speakers is off. Choose who spoke.','candidates':[]}
        draft.update(automatic_acceptance=False,requires_review=True)


def validate_capture_choice(db,recording,analysis,members):
    import json
    row=db.execute('SELECT capture_json FROM recording_speakers WHERE recording_id=?',(recording,)).fetchone()
    metadata=json.loads(row[0]) if row else {}
    if not analysis['draft'].get('manual_acceptance') or len(members)!=1:raise LibraryError(409,'This recording needs explicit review before sending.')
    member=members[0];span=analysis['draft']['utterances'][0]
    selection=member.attribution.model_dump(mode='json',exclude_none=True) if member.attribution else None
    expected={k:v for k,v in (metadata.get('manual_speaker') or {}).items() if v is not None} or None
    if member.source.word_ids!=span['word_ids'] or member.text!=span['text'] or selection!=expected or member.role!=metadata.get('manual_role') or not member.audible or member.listening_npc_ids or member.introduction_subject:raise LibraryError(409,'The quick-start choice must keep the original complete recording. Review changes explicitly.')


def validate_package_choices(rows):
    import json
    from .conversation_models import RecognitionModes
    from .table_models import AttributionSelection
    sessions={r['id']:r for r in rows['table_sessions']};castings={r['id']:r for r in rows['session_castings']}
    for row in rows['recording_speakers']:
        metadata=json.loads(row['capture_json']);selection=metadata.get('manual_speaker');role=metadata.get('manual_role')
        if metadata.get('recognition_modes') is not None:RecognitionModes.model_validate(metadata['recognition_modes'])
        if role and role!='gm_narration' or selection and role:raise ValueError('capture speaker choice')
        if selection:
            AttributionSelection.model_validate(selection)
            if not selection.get('casting_id') or selection['table_session_id']!=row['table_session_id'] or selection['table_session_id'] not in sessions or castings[selection['casting_id']]['session_id']!=row['table_session_id']:raise ValueError('capture speaker scope')
