import asyncio
import copy
import io
import json
import sqlite3

import numpy as np
import pytest
import soundfile as sf

from rpg_platform.portability import Portability,digest
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_input_corrections import second_cast


def wav():
    output=io.BytesIO();sf.write(output,.1*np.sin(np.arange(64000)*.03),16000,format='WAV',subtype='PCM_16');return output.getvalue()


def detailed():
    terms=['What',' do',' you',' pay?',' Where',' is',' the',' wagon',' going?']
    spans=[(i*8000,(i+1)*8000) for i in range(4)]+[(32000+i*6400,32000+(i+1)*6400) for i in range(5)]
    return {'text':''.join(terms),'sample_rate':16000,'sample_count':64000,'alignment_complete':True,'segments':[],
            'words':[{'word_id':i,'text':word,'start_sample':a,'end_sample':b,'timing':'word','probability':.99} for i,(word,(a,b)) in enumerate(zip(terms,spans))]}


def install(ctx,selections,*,segmentation_failure=False,overlap=False):
    calls=[]
    async def transcript(path,language='en'):return copy.deepcopy(detailed())
    async def segment(session,path):
        if segmentation_failure:raise RuntimeError('Weights missing')
        return {'sample_rate':16000,'sample_count':64000,'segments':[
            {'start_sample':0,'end_sample':32000,'speaker':0,'state':'clean'},
            {'start_sample':32000,'end_sample':64000,'speaker':None if overlap else 1,'state':'possible_overlap' if overlap else 'clean'}]}
    async def match(session,path,**crop):
        calls.append(crop);index=int(crop['start_sample']>=32000)
        return {'state':'matched','suggested_selection':selections[index],'candidates':[]}
    ctx[5].transcribe_detailed=transcript;speakers=ctx[1].state.speakers
    speakers.segment_capture=segment;speakers.analyze_capture=match
    return calls


def capture(ctx,active,session,sequence=1,**extra):
    chains=getattr(ctx[1].state,'test_capture_chains',{})
    key=(active['id'],session['id']);chain=chains.setdefault(key,{'id':uid(),'previous':None})
    metadata={'table_session_id':session['id'],'sequence':sequence,'source':'manual','multi_speaker':True,'chain_id':chain['id'],'previous_sequence':chain['previous'],**extra}
    chain['previous']=sequence;ctx[1].state.test_capture_chains=chains
    result=checked(ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=wav()))
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait)
    return ctx[1].state.conversations.recording(result['id'])


def members(recording,selections):
    analysis=recording['analysis']
    return [{'id':span['id'],'text':span['text'],'attribution':selections[index],
             'source':{'recording_id':recording['id'],'analysis_id':analysis['id'],'word_ids':span['word_ids'],'review_confirmed':True}}
            for index,span in enumerate(analysis['draft']['utterances'])]


def submit(ctx,active,contributions,command=None):
    body={'client_id':active['client_id'],'command_id':command or uid(),'members':contributions}
    return ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body),body


def test_complete_recording_preserves_clock_independent_crops_and_atomic_word_bound_group(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);calls=install(ctx,[selection,other])
    recording=capture(ctx,active,session);analysis=recording['analysis'];draft=analysis['draft']
    assert recording['state']=='review' and len(draft['utterances'])==2
    assert calls==[{'start_sample':0,'end_sample':32000},{'start_sample':32000,'end_sample':64000}]
    assert [i for span in draft['utterances'] for i in span['word_ids']]==list(range(9))
    endpoint=f"/api/activations/{active['id']}/recordings/{recording['id']}/submit"
    assert ctx[0].post(endpoint,json={'client_id':active['client_id'],'command_id':uid(),'text':analysis['transcript']['text'],'attribution':selection}).status_code==409
    response,body=submit(ctx,active,members(recording,[selection,other]));turn=checked(response);drain(ctx)
    assert turn['input_kind']=='reviewed_audio_group' and turn['original_transcript']==detailed()['text']
    assert ctx[4].calls[-1][2]=='What do you pay?\nWhere is the wagon going?'
    again=checked(ctx[0].post(f"/api/activations/{active['id']}/input-groups",json=body));assert again['id']==turn['id']
    assert submit(ctx,active,members(recording,[selection,other]))[0].status_code==409
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT state,turn_id FROM recordings').fetchone()['state']=='submitted'
        assert db.execute('SELECT count(*) FROM recording_group_sources').fetchone()[0]==1
        with pytest.raises(sqlite3.IntegrityError,match='immutable'):db.execute("UPDATE recording_analyses SET transcript_json='{}'")
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    audio=ctx[0].get(f"/api/activations/{active['id']}/recordings/{recording['id']}/source-audio",params={'client_id':active['client_id']})
    assert audio.status_code==200 and audio.headers['content-type'].startswith('audio/wav')
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'])
    imported=packages.apply_import(raw,digest(raw));assert imported['campaign_id']!=ctx[2][0]['campaign_id']
    with ctx[1].state.db.connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('bad',[lambda m:m[:-1],lambda m:[m[1],m[0]],lambda m:[m[0],{**m[1],'source':{**m[1]['source'],'word_ids':[3,4,5,6,7,8]}}]])
def test_dropped_duplicated_or_reordered_source_words_reject_whole_group(ctx,bad):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);recording=capture(ctx,active,session)
    result,_=submit(ctx,active,bad(members(recording,[selection,other])))
    assert result.status_code==422
    with ctx[1].state.db.connect() as db:
        assert not db.execute('SELECT * FROM input_groups').fetchall() and not db.execute('SELECT * FROM identity_events').fetchall()
        assert db.execute('SELECT state FROM recordings').fetchone()[0]=='review'


def test_overlap_never_inherits_neighbor_match_and_missing_segmenter_keeps_all_words(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);calls=install(ctx,[selection,other],overlap=True)
    recording=capture(ctx,active,session);draft=recording['analysis']['draft'];assert len(calls)==1
    assert draft['utterances'][1]['state']=='possible_overlap' and 'suggested_selection' not in draft['utterances'][1]['decision']
    calls=install(ctx,[selection,other],segmentation_failure=True)
    failed_segmenter=capture(ctx,active,session,2);analysis=failed_segmenter['analysis']
    assert failed_segmenter['state']=='review' and 'Weights missing' in analysis['diarization']['unavailable_reason']
    assert not calls and [i for s in analysis['draft']['utterances'] for i in s['word_ids']]==list(range(9))


def test_playback_and_known_npc_audio_never_create_physical_identity_suggestions(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);calls=install(ctx,[selection,selection])
    recording=capture(ctx,active,session,playback_active=True)
    assert not calls and all(s['decision']['state']=='uncertain' for s in recording['analysis']['draft']['utterances'])
    async def excluded(hashes):return True
    ctx[1].state.speakers.excludes_capture=excluded
    npc=capture(ctx,active,session,2)
    assert not calls and all(s['decision']['state']=='excluded_echo' for s in npc['analysis']['draft']['utterances'])


def test_group_deletion_removes_analysis_and_normalized_source_audio(ctx):
    from test_conversation_delete import suspend
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);recording=capture(ctx,active,session)
    checked(submit(ctx,active,members(recording,[selection,other]))[0]);drain(ctx)
    with ctx[1].state.db.connect() as db:paths=[r[0] for r in db.execute('SELECT input_path FROM recordings UNION SELECT normalized_path FROM recording_analyses')]
    suspend(ctx,active);checked(ctx[0].request('DELETE',f"/api/conversations/{active['conversation_id']}",json={'expected_version':1}))
    assert all(not (ctx[1].state.settings.data_dir/path).exists() for path in paths)
    with ctx[1].state.db.connect() as db:
        assert not db.execute('SELECT * FROM recording_analyses').fetchall() and not db.execute('SELECT * FROM recording_group_sources').fetchall()
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_known_earlier_capture_must_be_resolved_before_later_acceptance(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other])
    earlier=capture(ctx,active,session,1);later=capture(ctx,active,session,2)
    result,_=submit(ctx,active,members(later,[selection,other]));assert result.status_code==409 and 'earlier capture' in result.text
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{earlier['id']}/discard",json={'client_id':active['client_id']}))
    checked(submit(ctx,active,members(later,[selection,other]))[0]);drain(ctx)


def test_stale_analysis_or_missing_review_confirmation_cannot_bind_words(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);recording=capture(ctx,active,session)
    values=members(recording,[selection,other]);changed=copy.deepcopy(values);changed[0]['source']['analysis_id']=uid()
    assert submit(ctx,active,changed)[0].status_code==409
    changed=copy.deepcopy(values);changed[0]['source']['review_confirmed']=False
    assert submit(ctx,active,changed)[0].status_code==422
    with ctx[1].state.db.connect() as db:assert not db.execute('SELECT * FROM recording_group_sources').fetchall()


def test_character_package_keeps_pending_analysis_hint_roster_without_other_players(ctx):
    *_,session,_,selection=table(ctx);other=second_cast(ctx,session);active=activate(ctx);install(ctx,[selection,other]);recording=capture(ctx,active,session)
    checked(ctx[0].post(f"/api/campaigns/{ctx[2][0]['campaign_id']}/players",json={'label':'UNRELATED_PLAYER'}))
    packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id'])
    imported=packages.apply_import(raw,digest(raw));roster=checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/table-roster"))
    assert len(roster['players'])==2 and len(roster['castings'])==2
    assert all(p['label']!='UNRELATED_PLAYER' for p in roster['players'])
    with ctx[1].state.db.connect() as db:
        draft=json.loads(db.execute('SELECT draft_json FROM recording_analyses a JOIN recordings r ON r.id=a.recording_id WHERE r.character_id=?',(imported['character_ids'][0],)).fetchone()[0])
        assert {s['decision']['suggested_selection']['casting_id'] for s in draft['utterances']}=={c['id'] for c in roster['castings']}
