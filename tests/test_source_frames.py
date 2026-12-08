import asyncio,copy,io,json,sqlite3
import numpy as np
import soundfile as sf
import pytest
from test_conversations import ctx,activate,drain,uid
from test_table import table,checked
from test_recording_analysis import submit
from rpg_platform.portability import Portability,digest,unpack,pack

def audio(start,end,rate=16000):
    out=io.BytesIO();samples=(np.sin(np.arange(start,end)*.027)*10000).astype('int16');sf.write(out,samples,rate,format='WAV',subtype='PCM_16');return out.getvalue()

def install(ctx):
    async def transcript(path,language='en'):
        count=sf.info(path).frames;terms=['My',' name',' is',' Mira.',' Where',' do',' we',' go?']
        return {'text':''.join(terms),'sample_rate':16000,'sample_count':count,'alignment_complete':True,'segments':[],
                'words':[{'word_id':i,'text':w,'start_sample':i*count//8,'end_sample':(i+1)*count//8,'timing':'word'} for i,w in enumerate(terms)]}
    async def segmentation(session,path):return {'sample_rate':16000,'sample_count':sf.info(path).frames,'segments':[{'start_sample':0,'end_sample':sf.info(path).frames,'speaker':None,'state':'unassigned'}]}
    ctx[5].transcribe_detailed=transcript;ctx[1].state.speakers.segment_capture=segmentation

def capture(ctx,active,session,stream,sequence,start,end,rate=16000,raw=None,multi=True,**extra):
    chain=getattr(ctx[1].state,'frame_chain',None)
    if not chain:chain=ctx[1].state.frame_chain=uid()
    metadata={'table_session_id':session['id'],'sequence':sequence,'source':'automatic','multi_speaker':multi,'chain_id':chain,'previous_sequence':None if sequence==1 else sequence-1,
              'frame_clock':{'stream_id':stream,'sample_rate':rate,'start_frame':start,'end_frame':end,**extra}}
    response=ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=audio(start,end,rate) if raw is None else raw)
    if response.status_code!=202:return response
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait);return ctx[1].state.conversations.recording(response.json()['id'])

def members(recording,selection,excluded=()):
    analysis=recording['analysis'];excluded=set(excluded);partitions=[]
    for word in analysis['transcript']['words']:
        i=word['word_id']
        if partitions and (partitions[-1][0] in excluded)==(i in excluded):partitions[-1].append(i)
        else:partitions.append([i])
    eid=recording['source_frames'].get('review_event_id')
    return [{'id':uid(),'text':''.join(analysis['transcript']['words'][i]['text'] for i in ids).strip(),'attribution':selection,'audible':ids[0] not in excluded,
             'source':{'recording_id':recording['id'],'analysis_id':analysis['id'],'word_ids':ids,'review_confirmed':True,**({'frame_review_event_id':eid} if eid else {})}} for ids in partitions]

def decide(ctx,active,recording,**extra):
    body={'client_id':active['client_id'],'command_id':uid(),'expected_etag':recording['source_frames']['expected_etag'],'reason':'PRIVATE_FRAME_REVIEW_REASON','confirm':True,**extra}
    return ctx[0].post(f"/api/activations/{active['id']}/recordings/{recording['id']}/review-frames",json=body),body

def test_reused_pcm_words_are_saved_inaudibly_without_duplicate_introduction(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000);checked(submit(ctx,active,members(first,selection))[0]);drain(ctx)
    later=capture(ctx,active,session,stream,2,32000,96000);state=later['source_frames'];assert not state['eligible'] and state['excluded_word_ids']==[0,1,2,3]
    assert submit(ctx,active,members(later,selection))[0].status_code==409
    result,command=decide(ctx,active,later);checked(result)
    assert checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{later['id']}/review-frames",json=command))['created'] is False
    later=ctx[1].state.conversations.recording(later['id']);bad=members(later,selection)
    assert submit(ctx,active,bad)[0].status_code==422
    good=members(later,selection,later['source_frames']['excluded_word_ids']);turn=checked(submit(ctx,active,good)[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='Where do we go?' and 'PRIVATE_FRAME' not in json.dumps(ctx[4].calls)
    assert [i for m in turn['input_group']['members'] for s in m['source']['contributions'] for i in s['source']['word_ids']]==list(range(8))
    with ctx[1].state.db.connect() as db:
        assert db.execute("SELECT count(*) FROM identity_events WHERE kind='self_introduction'").fetchone()[0]==1
        assert db.execute('SELECT accepted_count FROM npc_contacts').fetchone()[0]==2
        with pytest.raises(sqlite3.IntegrityError,match='immutable'):db.execute('UPDATE recording_frame_sources SET start_frame=2')
    # Later acceptance never retroactively holds the first source/correction.
    assert ctx[1].state.conversations.recording(first['id'])['source_frames']['eligible']

@pytest.mark.parametrize('rate',[24000,44100,48000])
def test_non_16khz_source_mapping_guards_reused_new_boundary(ctx,rate):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,rate*4,rate);checked(submit(ctx,active,members(first,selection))[0]);drain(ctx)
    later=capture(ctx,active,session,stream,2,rate*2,rate*6,rate)
    assert later['analysis']['transcript']['sample_count']==64000
    assert later['source_frames']['excluded_word_ids']==[0,1,2] and later['source_frames']['ambiguous_word_ids']==[3,4]
    checked(decide(ctx,active,later)[0]);later=ctx[1].state.conversations.recording(later['id']);checked(submit(ctx,active,members(later,selection,[0,1,2]))[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='Mira. Where do we go?'

def test_pending_or_discarded_audio_does_not_own_words_and_repetition_is_new_input(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000);later=capture(ctx,active,session,stream,2,32000,96000)
    assert later['source_frames']['eligible'] and not later['source_frames']['excluded_word_ids']
    assert submit(ctx,active,members(later,selection))[0].status_code==409 # source chain still holds it
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{first['id']}/discard",json={'client_id':active['client_id']}))
    checked(submit(ctx,active,members(later,selection))[0]);drain(ctx);assert ctx[4].calls[-1][2]=='My name is Mira. Where do we go?'
    third=capture(ctx,active,session,stream,3,96000,160000);assert third['source_frames']['state']=='distinct_frames'
    checked(submit(ctx,active,members(third,selection))[0]);drain(ctx);assert ctx[4].calls[-1][2]=='My name is Mira. Where do we go?'

def test_clock_lies_and_foreign_streams_reject_before_audio_write(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid();first=capture(ctx,active,session,stream,1,0,64000)
    files=set((ctx[1].state.settings.data_dir/'assets/input-audio').glob('*'))
    assert capture(ctx,active,session,stream,2,32000,96000,raw=audio(0,64000)).status_code==422
    assert capture(ctx,active,session,stream,2,32000,95000,raw=audio(32000,96000)).status_code==422
    assert set((ctx[1].state.settings.data_dir/'assets/input-audio').glob('*'))==files
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{first['id']}/discard",json={'client_id':active['client_id']}))
    other=activate(ctx,index=1,client_id=active['client_id'],sequence=2)
    assert capture(ctx,other,session,stream,2,64000,128000).status_code==422

def test_new_stream_and_discontinuous_prefix_keep_words_for_explicit_review(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx)
    first=capture(ctx,active,session,uid(),1,0,64000);checked(submit(ctx,active,members(first,selection))[0]);drain(ctx)
    later=capture(ctx,active,session,uid(),2,0,64000,interrupted=True)
    assert later['source_frames']['interrupted'] and not later['source_frames']['excluded_word_ids'] and not later['source_frames']['eligible']
    checked(decide(ctx,active,later)[0]);later=ctx[1].state.conversations.recording(later['id']);checked(submit(ctx,active,members(later,selection))[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='My name is Mira. Where do we go?'

def test_frame_ownership_package_roundtrip_and_conversation_delete(ctx,tmp_path):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000);checked(submit(ctx,active,members(first,selection))[0]);drain(ctx)
    later=capture(ctx,active,session,stream,2,32000,96000);checked(decide(ctx,active,later)[0]);later=ctx[1].state.conversations.recording(later['id']);checked(submit(ctx,active,members(later,selection,[0,1,2,3]))[0]);drain(ctx)
    service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=service.export(ctx[2][0]['campaign_id']);assert service.preview(raw)['counts']['recording_frame_acceptances']==2
    imported=service.apply_import(raw,digest(raw));npc=next(c for c in checked(ctx[0].get(f"/api/campaigns/{imported['campaign_id']}/characters")) if c['name']=='Gundren');conv=checked(ctx[0].get(f"/api/characters/{npc['id']}/conversations"))[0]
    # Remapped streams/owners/evidence can be exported and validated again.
    assert service.preview(service.export(imported['campaign_id']))['counts']['frame_review_events']==1
    checked(ctx[0].request('DELETE',f"/api/conversations/{conv['id']}",json={'expected_version':conv['version'],'identity_policy':'retcon','expected_identity_etag':checked(ctx[0].get(f"/api/conversations/{conv['id']}/identity-impact"))['expected_etag']}))
    Portability.restore(service.backup(),tmp_path/'restored')

def test_single_speaker_overlap_requires_word_analysis_instead_of_full_transcript_bypass(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000,multi=False)
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{first['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':first['review_text'],'attribution':selection}));drain(ctx)
    later=capture(ctx,active,session,stream,2,32000,96000,multi=False)
    # If already owned when scheduled, the runtime automatically uses detailed
    # word review; a late-created overlap can be upgraded with analyze-words.
    assert later['analysis'] and not later['source_frames']['eligible']
    assert ctx[0].post(f"/api/activations/{active['id']}/recordings/{later['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':later['review_text'],'attribution':selection}).status_code==409


def test_late_ownership_can_upgrade_single_speaker_capture_without_losing_initial_asr(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000,multi=False);later=capture(ctx,active,session,stream,2,32000,96000,multi=False)
    assert not later.get('analysis')
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{first['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':first['review_text'],'attribution':selection}));drain(ctx)
    later=ctx[1].state.conversations.recording(later['id']);assert later['source_frames']['requires_word_analysis']
    checked(ctx[0].post(f"/api/activations/{active['id']}/recordings/{later['id']}/analyze-words",json={'client_id':active['client_id']}))
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait);later=ctx[1].state.conversations.recording(later['id'])
    assert later['original_text']=='First sentence. Second sentence.' and later['analysis']['transcript']['text']=='My name is Mira. Where do we go?'
    checked(decide(ctx,active,later)[0]);later=ctx[1].state.conversations.recording(later['id']);checked(submit(ctx,active,members(later,selection,[0,1,2,3]))[0]);drain(ctx)
    assert ctx[4].calls[-1][2]=='Where do we go?'


def test_new_owner_invalidates_preview_without_reusing_a_stale_frame_decision(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000);checked(submit(ctx,active,members(first,selection))[0]);drain(ctx)
    middle=capture(ctx,active,session,stream,2,64000,128000);last=capture(ctx,active,session,stream,3,32000,96000)
    old=last['source_frames']['expected_etag'];_,body=decide(ctx,active,last);last=ctx[1].state.conversations.recording(last['id']);frozen=members(last,selection,[0,1,2,3])
    checked(submit(ctx,active,members(middle,selection))[0]);drain(ctx)
    current=ctx[1].state.conversations.recording(last['id']);assert current['source_frames']['expected_etag']!=old and current['source_frames']['excluded_word_ids']==list(range(8))
    assert submit(ctx,active,frozen)[0].status_code==409
    stale={**body,'command_id':uid()};assert ctx[0].post(f"/api/activations/{active['id']}/recordings/{last['id']}/review-frames",json=stale).status_code==409
    checked(decide(ctx,active,current)[0]);current=ctx[1].state.conversations.recording(last['id']);checked(submit(ctx,active,members(current,selection,list(range(8))))[0]);drain(ctx)
    with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM frame_review_events').fetchone()[0]==2


def test_changed_pcm_evidence_holds_words_instead_of_excluding_them(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx);install(ctx);stream=uid()
    first=capture(ctx,active,session,stream,1,0,64000);checked(submit(ctx,active,members(first,selection))[0]);drain(ctx)
    later=capture(ctx,active,session,stream,2,32000,96000)
    with ctx[1].state.db.connect() as db:path=ctx[1].state.settings.data_dir/db.execute('SELECT input_path FROM recordings WHERE id=?',(first['id'],)).fetchone()[0]
    path.write_bytes(audio(5,64005))
    current=ctx[1].state.conversations.recording(later['id']);assert current['source_frames']['state']=='frame_evidence_unavailable' and not current['source_frames']['excluded_word_ids']
    assert submit(ctx,active,members(later,selection))[0].status_code==409


def test_unclocked_legacy_table_capture_requires_explicit_reviewed_send(ctx):
    *_,session,_,selection=table(ctx);active=activate(ctx)
    metadata={'table_session_id':session['id'],'sequence':1,'source':'automatic'}
    result=checked(ctx[0].post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=audio(0,64000)))
    async def wait():await asyncio.gather(*list(ctx[1].state.coordinator.recording_tasks.values()))
    ctx[0].portal.call(wait)
    body={'client_id':active['client_id'],'command_id':uid(),'text':'A complete reviewed sentence.','attribution':selection,'close_now':False}
    path=f"/api/activations/{active['id']}/recordings/{result['id']}/submit"
    assert ctx[0].post(path,json=body).status_code==409
    body.update(command_id=uid(),close_now=True);checked(ctx[0].post(path,json=body));drain(ctx)
