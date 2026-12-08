import copy
import pytest
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_input_corrections import second_cast
from test_recording_analysis import capture,members,submit,detailed,install
from rpg_platform.portability import Portability,digest


def prepare(context):
    *_,session,_,selection=table(context)
    async def text(*args):return copy.deepcopy(detailed())
    context[5].transcribe_detailed=text
    return session,selection,activate(context)


def forbid_recognition(context):
    calls=[]
    async def forbidden(*args,**kwargs):calls.append(True);raise AssertionError('Recognition must be bypassed')
    service=context[1].state.speakers
    service.segment_capture=service.analyze_capture=service.excludes_capture=service.verify_capture_phrases=forbidden
    return calls


@pytest.mark.parametrize('gm',[False,True])
def test_direct_speaker_needs_no_enrollment_and_sends_once_without_recognition(ctx,gm):
    session,selection,active=prepare(ctx);calls=forbid_recognition(ctx)
    choice={'manual_role':'gm_narration'} if gm else {'manual_speaker':selection}
    recording=capture(ctx,active,session,detect_speakers=True,**choice)
    assert recording['analysis']['draft']['manual_acceptance'] and not calls
    contribution=members(recording,[None if gm else selection])[0]
    if gm:contribution['role']='gm_narration'
    contribution['source'].update(capture_confirmed=True,review_confirmed=False)
    response,body=submit(ctx,active,[contribution]);turn=checked(response);drain(ctx)
    assert turn['user_text']==detailed()['text']
    member=turn['input_group']['members'][0]
    assert member['attribution'] is None if gm else member['attribution']['method']=='manual_capture'
    assert member['public']['role']=='gm_narration' if gm else member['public']['name_known_to_npc'] is None
    assert checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body))['id']==turn['id']
    package=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=package.export(session['campaign_id']);assert package.apply_import(raw,digest(raw))['campaign_id']!=session['campaign_id']


def test_both_recognition_switches_off_do_not_load_or_call_speaker_models(ctx):
    session,selection,active=prepare(ctx);calls=forbid_recognition(ctx)
    recording=capture(ctx,active,session,detect_speakers=True,recognition_modes={'single':False,'multiple':False})
    draft=recording['analysis']['draft'];assert not draft['manual_acceptance'] and not draft['automatic_acceptance'] and not calls
    contribution=members(recording,[selection])[0];forged=copy.deepcopy(contribution);forged['source'].update(automatic=True,review_confirmed=False)
    assert submit(ctx,active,[forged])[0].status_code==409
    checked(submit(ctx,active,[contribution])[0])


def test_quick_start_cannot_relabel_or_edit_a_frozen_capture_implicitly(ctx):
    session,selection,active=prepare(ctx);other=second_cast(ctx,session);forbid_recognition(ctx)
    recording=capture(ctx,active,session,detect_speakers=True,manual_speaker=selection)
    contribution=members(recording,[selection])[0];contribution['source'].update(capture_confirmed=True,review_confirmed=False)
    changed=copy.deepcopy(contribution);changed['attribution']=other
    assert submit(ctx,active,[changed])[0].status_code==409
    changed=copy.deepcopy(contribution);changed['text']='An edited phrase.'
    assert submit(ctx,active,[changed])[0].status_code==409
    checked(submit(ctx,active,[contribution])[0])


@pytest.mark.parametrize('many',[False,True])
@pytest.mark.parametrize('single,multiple',[(True,True),(True,False),(False,True),(False,False)])
def test_automatic_assignment_respects_the_independent_case_switch(ctx,single,multiple,many):
    session,selection,active=prepare(ctx);other=second_cast(ctx,session) if many else selection;install(ctx,[selection,other])
    original=ctx[1].state.speakers.analyze_capture
    async def match(*args,**kwargs):
        value=await original(*args,**kwargs)
        # Production decisions carry the physical player's private identifier.
        value['player_id']=value['suggested_selection']['casting_id'];return value
    ctx[1].state.speakers.analyze_capture=match
    ctx[1].state.conversations.validate_speaker_decision=lambda d:True
    recording=capture(ctx,active,session,detect_speakers=True,recognition_modes={'single':single,'multiple':multiple})
    allowed=multiple if many else single
    assert recording['analysis']['draft']['automatic_acceptance']==allowed
    if not allowed:assert all(s['decision']['state']=='disabled' for s in recording['analysis']['draft']['utterances'])


def test_speaker_switch_preserves_each_recordings_original_attribution(ctx):
    session,selection,active=prepare(ctx);other=second_cast(ctx,session);forbid_recognition(ctx)
    first=capture(ctx,active,session,sequence=1,detect_speakers=True,manual_speaker=selection)
    second=capture(ctx,active,session,sequence=2,detect_speakers=True,manual_speaker=other)
    a=members(first,[selection])[0];a['source'].update(capture_confirmed=True,review_confirmed=False)
    b=members(second,[other])[0];b['source'].update(capture_confirmed=True,review_confirmed=False)
    assert submit(ctx,active,[b])[0].status_code==409 # older source stays first
    one=checked(submit(ctx,active,[a])[0]);two=checked(submit(ctx,active,[b])[0])
    assert one['input_group']['members'][0]['attribution']['selection']['casting_id']==selection['casting_id']
    assert two['input_group']['members'][0]['attribution']['selection']['casting_id']==other['casting_id']


def test_stale_manual_choice_retains_audio_for_review_without_automatic_relabel(ctx):
    session,selection,active=prepare(ctx);forbid_recognition(ctx)
    checked(ctx[0].put(f"/api/table-sessions/{session['id']}/castings/{selection['casting_id']}",json={'expected_version':selection['expected_casting_version'],'role':'player_character','player_character_id':None}))
    recording=capture(ctx,active,session,manual_speaker=selection)
    assert recording['state']=='review' and not recording['analysis']['draft']['manual_acceptance']
    assert 'suggested_selection' not in recording['analysis']['draft']['utterances'][0]['decision']
    contribution=members(recording,[selection])[0];contribution['source'].update(capture_confirmed=True,review_confirmed=False)
    assert submit(ctx,active,[contribution])[0].status_code==409


def test_manual_choice_during_playback_still_needs_source_review(ctx):
    session,selection,active=prepare(ctx);forbid_recognition(ctx)
    recording=capture(ctx,active,session,manual_speaker=selection,playback_active=True)
    assert not recording['analysis']['draft']['manual_acceptance']
    contribution=members(recording,[selection])[0];contribution['source'].update(capture_confirmed=True,review_confirmed=False)
    assert submit(ctx,active,[contribution])[0].status_code==409


def test_optional_quick_start_defaults_do_not_change_old_command_payloads():
    from rpg_platform.conversation_models import CaptureMetadata,SourceWords
    metadata=CaptureMetadata(table_session_id=uid(),sequence=1,source='automatic').model_dump(mode='json')
    assert not {'manual_speaker','manual_role','recognition_modes'} & metadata.keys()
    assert 'capture_confirmed' not in SourceWords(recording_id=uid(),analysis_id=uid(),word_ids=[0],review_confirmed=True).model_dump(mode='json')


def test_character_export_retains_stale_unaccepted_manual_choice_and_remaps_it(ctx):
    import json
    session,selection,active=prepare(ctx);forbid_recognition(ctx)
    checked(ctx[0].put(f"/api/table-sessions/{session['id']}/castings/{selection['casting_id']}",json={'expected_version':selection['expected_casting_version'],'role':'player_character','player_character_id':None}))
    recording=capture(ctx,active,session,manual_speaker=selection)
    package=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
    raw=package.export(session['campaign_id'],active['character_id']);result=package.apply_import(raw,digest(raw))
    with ctx[1].state.db.connect() as db:
        imported=db.execute('SELECT s.capture_json FROM recording_speakers s JOIN recordings r ON r.id=s.recording_id JOIN characters c ON c.id=r.character_id WHERE c.campaign_id=?',(result['campaign_id'],)).fetchone()
        frozen=json.loads(imported[0])['manual_speaker'];assert frozen['casting_id']!=selection['casting_id']
        assert db.execute('SELECT session_id FROM session_castings WHERE id=?',(frozen['casting_id'],)).fetchone()[0]==frozen['table_session_id']
