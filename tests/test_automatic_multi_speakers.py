import copy,hashlib,io,json
from pathlib import Path
import numpy as np
import soundfile as sf
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_input_corrections import second_cast
from test_recording_analysis import install,capture,members,submit,detailed
from rpg_platform.portability import Portability,digest


def prepare(ctx,overlap=False):
    *_,session,_,first=table(ctx);second=second_cast(ctx,session)
    install(ctx,[first,second],overlap=overlap)
    ctx[1].state.conversations.validate_speaker_decision=lambda decision:True
    return session,[first,second],activate(ctx)


def automatic(ctx,active,session):
    return capture(ctx,active,session,detect_speakers=True,frame_clock={'stream_id':uid(),'sample_rate':16000,'start_frame':0,'end_frame':64000})


def test_clear_multi_speaker_capture_accepts_once_without_manual_attribution(ctx):
    session,selections,active=prepare(ctx);recording=automatic(ctx,active,session)
    assert recording['analysis']['draft']['automatic_acceptance'] and recording['source_frames']['eligible']
    contributions=members(recording,selections)
    for m in contributions:m['source'].update(automatic=True,review_confirmed=False)
    response,body=submit(ctx,active,contributions);turn=checked(response);drain(ctx)
    assert len(turn['input_group']['members'])==2
    assert all(m['attribution']['method']=='voice_match' for m in turn['input_group']['members'])
    assert ctx[4].calls[-1][2]=='What do you pay?\nWhere is the wagon going?'
    assert all(m['speaker']['name_known_to_npc'] is None for m in ctx[4].calls[-1][0]['group_utterances'])
    again=checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body));assert again['id']==turn['id']


def test_automatic_source_cannot_bypass_edits_unknowns_or_changed_profiles(ctx):
    session,selections,active=prepare(ctx);recording=automatic(ctx,active,session);contributions=members(recording,selections)
    for m in contributions:m['source'].update(automatic=True,review_confirmed=False)
    edited=copy.deepcopy(contributions);edited[0]['text']='An edited phrase.'
    assert submit(ctx,active,edited)[0].status_code==409
    ctx[1].state.conversations.validate_speaker_decision=lambda decision:False
    assert submit(ctx,active,contributions)[0].status_code==409
    assert ctx[1].state.conversations.recording(recording['id'])['turn_id'] is None


def test_unknown_lines_get_distinct_source_contacts_and_round_trip(ctx):
    session,selections,active=prepare(ctx);recording=automatic(ctx,active,session)
    contributions=members(recording,selections)
    for member,span in zip(contributions,recording['analysis']['draft']['utterances']):member['attribution']={'table_session_id':session['id'],'unidentified_id':recording['id'],'unidentified_span_id':span['id'],'role':'player_character'}
    turn=checked(submit(ctx,active,contributions)[0]);drain(ctx)
    contacts=[m['public']['contact_ref'] for m in turn['input_group']['members']];assert len(set(contacts))==2
    package=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=package.export(session['campaign_id']);result=package.apply_import(raw,digest(raw));assert result['campaign_id']!=session['campaign_id']


def overlap_fixture(ctx,selections):
    root=ctx[1].state.settings.data_dir;paths={}
    async def segment(session,path):return {'sample_rate':16000,'sample_count':64000,'segments':[{'start_sample':0,'end_sample':64000,'speaker':None,'state':'possible_overlap'}],'overlap_spans':[[0,64000]]}
    class Separate:
        async def separate(self,path,a,b,group):
            tracks=[]
            for i in range(2):
                tid=uid();relative=f'assets/input-audio/{path.name.split(".")[0]}.{tid}.separated.wav';target=root/relative
                sf.write(target,.1*np.sin(np.arange(b-a)*(.03+i*.01)),16000,subtype='PCM_16');paths[str(target)]=i
                tracks.append({'id':tid,'normalized_path':relative,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'start_sample':a,'end_sample':b,'channel':i})
            return {'tracks':tracks,'metadata':{'engine':'deterministic-separation-fixture'}}
        async def stop(self):pass
    async def transcribe(path,language='en'):
        if str(path) not in paths:return copy.deepcopy(detailed())
        terms=['I',' will',' guard',' it.'] if paths[str(path)]==0 else ['What',' is',' the',' pay?']
        return {'text':''.join(terms),'sample_rate':16000,'sample_count':64000,'alignment_complete':True,'words':[{'word_id':i,'text':word,'start_sample':i*16000,'end_sample':(i+1)*16000,'probability':.99,'timing':'word'} for i,word in enumerate(terms)]}
    async def match(session,path,**crop):return {'state':'matched','player_id':str(paths.get(str(path),0)),'suggested_selection':selections[paths.get(str(path),0)],'candidates':[]}
    ctx[1].state.speakers.segment_capture=segment;ctx[1].state.speakers.separation=Separate();ctx[1].state.speakers.analyze_capture=match;ctx[5].transcribe_detailed=transcribe
    return paths


def test_overlap_tracks_retain_parallel_words_review_provenance_export_and_deletion(ctx):
    session,selections,active=prepare(ctx);paths=overlap_fixture(ctx,selections);recording=automatic(ctx,active,session)
    analysis=recording['analysis'];assert not analysis['draft']['automatic_acceptance']
    spans=analysis['draft']['utterances'];assert [s['text'] for s in spans]==['I will guard it.','What is the pay?']
    assert spans[0]['overlap_group_id']==spans[1]['overlap_group_id']
    assert len(analysis['draft']['replaced_mix_word_ids'])==9
    response=ctx[0].get(f"/api/activations/{active['id']}/recordings/{recording['id']}/source-audio",params={'client_id':active['client_id'],'track_id':spans[0]['track_id']});assert response.status_code==200
    wrong=ctx[0].get(f"/api/activations/{active['id']}/recordings/{recording['id']}/source-audio",params={'client_id':active['client_id'],'track_id':uid()});assert wrong.status_code==404
    turn=checked(submit(ctx,active,members(recording,selections))[0]);drain(ctx)
    values=ctx[4].calls[-1][0]['group_utterances'];assert all(v.get('simultaneous_groups') for v in values)
    package=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=package.export(session['campaign_id']);package.validate_import(raw);result=package.apply_import(raw,digest(raw))
    assert result['campaign_id']!=session['campaign_id']
    impact=checked(ctx[0].get(f"/api/campaigns/{session['campaign_id']}/deletion-preview"))
    deleted=ctx[0].request('DELETE',f"/api/campaigns/{session['campaign_id']}",json={'expected_version':impact['expected_version'],'expected_etag':impact['expected_etag'],'confirm_name':impact['name']});checked(deleted)
    assert all(not Path(path).exists() for path in paths)
    with ctx[1].state.db.connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_failed_overlap_recovery_keeps_original_words_and_never_automatically_sends(ctx):
    session,selections,active=prepare(ctx);overlap_fixture(ctx,selections)
    async def fail(*args):raise RuntimeError('Test separation unavailable')
    ctx[1].state.speakers.separation.separate=fail
    recording=automatic(ctx,active,session);analysis=recording['analysis']
    assert analysis['transcript']['text']==detailed()['text'] and not analysis['draft']['automatic_acceptance']
    assert analysis['draft']['overlap_recovery'][0]['state']=='unresolved'


def test_failed_first_separated_transcription_cleans_both_tracks(ctx):
    session,selections,active=prepare(ctx);paths=overlap_fixture(ctx,selections)
    transcribe=ctx[5].transcribe_detailed
    async def fail_track(path,language='en'):
        if str(path) in paths:raise RuntimeError('Separated speech is unintelligible')
        return await transcribe(path,language)
    ctx[5].transcribe_detailed=fail_track
    recording=automatic(ctx,active,session)
    assert recording['analysis']['draft']['overlap_recovery'][0]['state']=='unresolved'
    assert len(paths)==2 and all(not Path(path).exists() for path in paths)
    with ctx[1].state.db.connect() as db:assert not db.execute('select * from recording_voice_tracks').fetchall()


def test_simultaneous_markers_survive_prompt_projection_without_private_ids():
    from rpg_platform.speaker_context import public_group
    group=uid();raw=[{'text':'First question?','simultaneous_groups':[group,'private-player-name'],'speaker':{'role':'player_character','player_label':'Private person'}},
                     {'text':'Second question?','simultaneous_groups':[group]}]
    once=public_group(raw);twice=public_group(once)
    assert [v['simultaneous_groups'] for v in once]==[v['simultaneous_groups'] for v in twice]==[['overlap-1'],['overlap-1']]
    assert group not in json.dumps(twice) and 'Private person' not in json.dumps(twice)


def test_independent_phrase_matches_can_differ_within_one_coarse_cluster(ctx):
    session,selections,active=prepare(ctx);calls=[]
    async def segment(*args):return {'sample_rate':16000,'sample_count':64000,'segments':[{'start_sample':0,'end_sample':64000,'speaker':0,'state':'clean'}]}
    async def transcribe(*args):
        result=detailed()
        for w in result['words']:w['transcript_segment']=int(w['word_id']>=4)
        return result
    async def match(session,path,**crop):
        calls.append(crop);index=int(crop['start_sample']>=32000)
        return {'state':'matched','player_id':str(index),'suggested_selection':selections[index],'candidates':[]}
    ctx[1].state.speakers.segment_capture=segment;ctx[1].state.speakers.analyze_capture=match;ctx[5].transcribe_detailed=transcribe
    recording=automatic(ctx,active,session)
    assert recording['analysis']['draft']['automatic_acceptance']
    assert calls==[{'start_sample':0,'end_sample':32000},{'start_sample':32000,'end_sample':64000}]
    assert [u['decision']['player_id'] for u in recording['analysis']['draft']['utterances']]==['0','1']


def test_short_phrase_never_inherits_a_later_matched_person_from_coarse_label(ctx):
    session,selections,active=prepare(ctx)
    async def segment(*args):return {'sample_rate':16000,'sample_count':64000,'segments':[{'start_sample':0,'end_sample':64000,'speaker':0,'state':'clean'}]}
    async def transcribe(*args):return {'text':'Wait? Tell me more about the job.','sample_rate':16000,'sample_count':64000,'words':[
        {'word_id':0,'text':'Wait?','start_sample':0,'end_sample':16000,'timing':'word','probability':.99,'transcript_segment':0},
        {'word_id':1,'text':' Tell me more about the job.','start_sample':20480,'end_sample':64000,'timing':'word','probability':.99,'transcript_segment':1}]}
    ctx[1].state.speakers.segment_capture=segment;ctx[5].transcribe_detailed=transcribe
    recording=automatic(ctx,active,session);draft=recording['analysis']['draft']
    assert not draft['automatic_acceptance']
    assert [s['decision']['state'] for s in draft['utterances']]==['uncertain','matched']


def test_reviewed_word_split_supports_distinct_unknown_people_and_import(ctx):
    session,selections,active=prepare(ctx);recording=automatic(ctx,active,session)
    original=members(recording,selections)[0];left={**copy.deepcopy(original),'id':uid(),'text':'What do','source':{**original['source'],'word_ids':[0,1]}}
    right={**copy.deepcopy(original),'id':uid(),'text':'you pay?','source':{**original['source'],'word_ids':[2,3]}}
    remaining=members(recording,selections)[1]
    for m in (left,right):m['attribution']={'table_session_id':session['id'],'unidentified_id':recording['id'],'unidentified_span_id':m['id'],'unidentified_source':{'analysis_id':recording['analysis']['id'],'word_ids':m['source']['word_ids']},'role':'player_character'}
    forged=copy.deepcopy(left);forged['attribution']['unidentified_source']['word_ids']=[2,3]
    assert submit(ctx,active,[forged,right,remaining])[0].status_code==422
    turn=checked(submit(ctx,active,[left,right,remaining])[0]);drain(ctx)
    assert len({m['public']['contact_ref'] for m in turn['input_group']['members'][:2]})==2
    package=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=package.export(session['campaign_id']);result=package.apply_import(raw,digest(raw));assert result['campaign_id']!=session['campaign_id']
