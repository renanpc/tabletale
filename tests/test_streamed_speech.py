import asyncio,json
from uuid import uuid5
import numpy as np
import soundfile as sf
from test_conversations import ctx,assign_voice,activate,submit,drain,uid
from test_simple_voices import form
from test_table import checked
from rpg_platform.portability import Portability,digest
from rpg_platform.speech_delivery import heard_text,streams_complete

def qwen(ctx,index=0):
    client,app,chars,*_=ctx
    assign_voice(ctx,index);char=chars[index]
    chars[index]=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=form(char,engine='qwen3',source='recording',reference_text='Hello, friends.')))

def streamer(ctx):
    client,app,*_=ctx;engine=ctx[-1]
    from dataclasses import replace
    app.state.coordinator.settings=replace(app.state.coordinator.settings,qwen_streaming=True)
    async def setup():engine.first=asyncio.Event();engine.release=asyncio.Event();engine.cancelled=set()
    client.portal.call(setup)
    async def cancel(job):engine.cancelled.add(job);engine.release.set()
    async def generate(snapshot,progress,on_piece):
        engine.calls.append(snapshot);await progress('synthesizing')
        for index in range(2):
            if str(snapshot.job_id) in engine.cancelled:return {'cancelled':True}
            child=uuid5(snapshot.job_id,'piece:'+str(index));path=app.state.settings.data_dir/'assets/generated-audio'/(str(child)+'.wav')
            sf.write(path,np.sin(np.arange(24000)*.05)*.1,24000)
            await on_piece({'job_id':str(snapshot.job_id),'piece_id':str(child),'index':index,'final':index==1,'artifact':path.relative_to(app.state.settings.data_dir).as_posix(),'metadata':{'engine':'qwen3'}})
            if index==0:engine.first.set();await engine.release.wait()
        path=app.state.settings.data_dir/'assets/generated-audio'/(str(snapshot.job_id)+'.wav');sf.write(path,np.sin(np.arange(48000)*.05)*.1,24000)
        return {'artifact':path.relative_to(app.state.settings.data_dir).as_posix(),'metadata':{'engine':'qwen3','duration_seconds':2}}
    engine.synthesize_stream=generate;engine.cancel_job=cancel
    return engine

def rows(app,tid):
    with app.state.db.connect() as db:return [dict(r) for r in db.execute('SELECT * FROM turn_audio_chunks WHERE turn_id=? ORDER BY sequence',(tid,))]

def ack(client,active,turn,chunk):
    return checked(client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':chunk['chunk_id'],'seconds':chunk['duration_seconds'],'complete':True}))

def test_pieces_play_before_generation_finishes_and_only_complete_sentences_enter_history(ctx):
    client,app,*_=ctx;qwen(ctx);engine=streamer(ctx);active=activate(ctx);turn=submit(ctx,active)
    client.portal.call(engine.first.wait)
    early=app.state.conversations.turn(turn['id']);clips=early['audio_chunks']
    assert early['state']=='synthesizing' and len(clips)==1 and clips[0]['text']==''
    assert client.get(f"/api/speech/jobs/{clips[0]['speech_job_id']}/audio").status_code==200
    ack(client,active,turn,clips[0]);assert heard_text(rows(app,turn['id']))==''
    assert not app.state.conversations.turn(turn['id'])['playback_complete']
    client.portal.call(engine.release.set);drain(ctx)
    final=app.state.conversations.turn(turn['id']);assert len(final['audio_chunks'])>=2
    assert len(engine.calls)==1 and engine.calls[0].text==final['assistant_text']
    assert final['audio_chunks'][1]['stream_final'] and final['audio_chunks'][1]['text']
    assert ''.join(c['text'] for c in final['audio_chunks'])==final['assistant_text']
    for clip in final['audio_chunks'][1:]:ack(client,active,turn,clip)
    assert heard_text(rows(app,turn['id']))==final['assistant_text'] and app.state.conversations.turn(turn['id'])['playback_complete']
    package=Portability(app.state.library,app.state.settings.data_dir);raw=package.export(active['config']['campaign_id'] if 'campaign_id' in active['config'] else ctx[2][0]['campaign_id'],include_audio=True)
    assert package.apply_import(raw,digest(raw))['campaign_id']

def test_final_piece_receipt_cannot_confirm_missing_earlier_audio(ctx):
    client,app,*_=ctx;qwen(ctx);engine=streamer(ctx);client.portal.call(engine.release.set)
    active=activate(ctx);turn=submit(ctx,active);drain(ctx);output=app.state.conversations.turn(turn['id'])
    # A final marker can arrive first because browser receipt requests are asynchronous.
    for clip in reversed(output['audio_chunks']):
        if clip['stream_final']:ack(client,active,turn,clip)
    assert heard_text(rows(app,turn['id']))=='' and not app.state.conversations.turn(turn['id'])['playback_complete']
    with app.state.db.connect() as db:assert db.execute('SELECT count(*) FROM reply_delivery_events WHERE reply_turn_id=?',(turn['id'],)).fetchone()[0]==0
    for clip in output['audio_chunks']:
        if not clip['stream_final']:ack(client,active,turn,clip)
    assert app.state.conversations.turn(turn['id'])['playback_complete']

def test_interrupt_keeps_all_unanswered_input_and_cancels_stream(ctx):
    client,app,*_=ctx;qwen(ctx);engine=streamer(ctx);active=activate(ctx);first=submit(ctx,active,'First request.')
    client.portal.call(engine.first.wait)
    checked(client.post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':uid()}))
    second=submit(ctx,active,'Second request.');drain(ctx)
    assert engine.cancelled and len(app.state.conversations.turn(first['id'])['audio_chunks'])==1
    assert 'First request.' in ctx[-3].calls[-1][2] and 'Second request.' in ctx[-3].calls[-1][2]
    assert app.state.conversations.turn(second['id'])['state']=='completed'

def test_switch_rejects_late_streamed_audio_from_previous_npc(ctx):
    client,app,*_=ctx;qwen(ctx);engine=streamer(ctx);owner=uid();active=activate(ctx,client_id=owner);first=submit(ctx,active)
    client.portal.call(engine.first.wait);other=activate(ctx,1,owner,2);submit(ctx,other);drain(ctx)
    assert engine.cancelled and len(app.state.conversations.turn(first['id'])['audio_chunks'])==1
    assert app.state.conversations.turn(first['id'])['state']=='obsolete'

def test_incomplete_stream_groups_cannot_prove_heard_text():
    def row(index,final,played=True):return {'envelope_json':json.dumps({'stream_segment_id':'sentence','stream_piece':index,'stream_final':final,'text':'Entire sentence.' if final else ''}),'playback_complete':played}
    assert heard_text([row(1,True)])=='' and not streams_complete([row(1,True)])
    assert heard_text([row(0,False),row(1,True,False)])==''
    assert heard_text([row(0,False),row(1,True)])=='Entire sentence.'


def test_streaming_is_enabled_by_default_and_retains_one_multisentence_generation(ctx):
    client,app,*_=ctx;qwen(ctx);assert app.state.settings.qwen_streaming
    engine=streamer(ctx);client.portal.call(engine.release.set)
    async def language(config,history,text):yield 'The wagon is ready. We leave at dawn. Will you take the job?'
    ctx[4].stream=language
    active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    output=app.state.conversations.turn(turn['id'])
    assert output['state']=='completed' and len(engine.calls)==1
    assert engine.calls[0].text==output['assistant_text']
    assert ''.join(c['text'] for c in output['audio_chunks'])==output['assistant_text']
