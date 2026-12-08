from test_conversations import ctx,activate,submit,drain,uid
from test_streamed_speech import qwen
from rpg_platform.workspace_store import continuous_speech_parts

def test_qwen_generates_multisentence_reply_once_and_plays_one_complete_clip(ctx):
    client,app,*_=ctx;qwen(ctx)
    from dataclasses import replace
    app.state.coordinator.settings=replace(app.state.coordinator.settings,qwen_streaming=False)
    async def language(config,history,text):
        yield 'The wagon is ready. '
        yield 'We leave at dawn. '
        yield 'Are you coming with us?'
    ctx[4].stream=language
    async def fragmented(*args):raise AssertionError('Normal replies must not use fragmented playback.')
    ctx[-1].synthesize_stream=fragmented
    active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    output=app.state.conversations.turn(turn['id'])
    assert output['state']=='completed' and len(ctx[-1].calls)==1 and len(output['audio_chunks'])==1
    assert ctx[-1].calls[0].text==output['assistant_text']=='The wagon is ready. We leave at dawn. Are you coming with us?'
    clip=output['audio_chunks'][0];assert clip['text']==output['assistant_text'] and not clip.get('stream_segment_id')
    assert not output['playback_complete']
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':.4,'complete':False}).status_code==200
    assert not app.state.conversations.turn(turn['id'])['playback_complete']
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':1.,'complete':True}).status_code==200
    assert app.state.conversations.turn(turn['id'])['playback_complete']

def test_long_replies_are_bounded_without_losing_or_reordering_text():
    text=('The wagon is ready. We leave at dawn. Bring your weapons. '*80).strip()
    parts=list(continuous_speech_parts(text));assert ''.join(p[2] for p in parts)==text
    assert all(0<len(p[2])<=900 for p in parts)
    assert all(a[1]==b[0] for a,b in zip(parts,parts[1:]))
    short='Aye. The wagon is ready! Will you take the job?'
    assert list(continuous_speech_parts(short))==[(0,len(short),short)]
