import asyncio
import json
import sqlite3
from test_conversations import ctx,activate,submit,drain,assign_voice,uid
from rpg_platform.workspace_store import speech_parts

def finish_recordings(context):
    async def wait():
        tasks=list(context[1].state.coordinator.recording_tasks.values())
        if tasks:await asyncio.gather(*tasks)
    context[0].portal.call(wait)

def record(context,active):
    response=context[0].post(f"/api/activations/{active['id']}/recordings?client_id={active['client_id']}&command_id={uid()}",content=b'complete audio')
    assert response.status_code==202,response.text
    finish_recordings(context)
    return context[1].state.conversations.recording(response.json()['id'])

def test_review_correct_before_single_generation_preserves_original(ctx):
    client,app,_,_,language,*_=ctx;active=activate(ctx);capture=record(ctx,active)
    assert capture['state']=='review' and not language.calls
    assert capture['original_text']=='First sentence. Second sentence.'
    endpoint=f"/api/activations/{active['id']}/recordings/{capture['id']}/submit"
    body={'client_id':active['client_id'],'command_id':uid(),'text':'First corrected sentence. Second complete sentence.'}
    result=client.post(endpoint,json=body);assert result.status_code==202,result.text
    drain(ctx)
    again=client.post(endpoint,json={**body,'command_id':uid()})
    assert again.json()['id']==result.json()['id'] and len(language.calls)==1
    turn=app.state.conversations.turn(result.json()['id'])
    assert turn['original_transcript']==capture['original_text'] and turn['user_text']==body['text']

def test_same_activation_interruption_retains_complete_new_utterance_and_busy_gpu(ctx):
    client,app,_,_,language,_,speech=ctx;assign_voice(ctx);active=activate(ctx)
    async def gate():speech.gate=asyncio.Event();speech.started=asyncio.Event()
    client.portal.call(gate);old=submit(ctx,active);client.portal.call(speech.started.wait)
    command=uid();endpoint=f"/api/activations/{active['id']}/interrupt";body={'client_id':active['client_id'],'command_id':command}
    assert client.post(endpoint,json=body).status_code==200
    assert client.post(endpoint,json=body).status_code==200
    assert app.state.conversations.turn(old['id'])['state']=='interrupted' and speech.active==1
    capture=record(ctx,active)
    result=client.post(f"/api/activations/{active['id']}/recordings/{capture['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':'First point: guard the wagon. Second point: protect the supplies.'})
    assert result.status_code==202,result.text
    client.portal.call(speech.gate.set);drain(ctx)
    assert speech.maximum==1 and language.calls[-1][2].endswith('Second point: protect the supplies.')
    assert app.state.conversations.turn(old['id'])['audio'] is None

def test_reply_retry_reuses_user_turn_and_keeps_prior_attempt(ctx):
    client,app,_,_,language,*_=ctx;active=activate(ctx);language.failure='LM Studio disconnected.'
    turn=submit(ctx,active);drain(ctx)
    assert app.state.conversations.turn(turn['id'])['state']=='failed'
    language.failure=None;command=uid();body={'client_id':active['client_id'],'command_id':command,'expected_attempt':1}
    endpoint=f"/api/activations/{active['id']}/turns/{turn['id']}/retry"
    assert client.post(endpoint,json=body).status_code==202;drain(ctx)
    assert client.post(endpoint,json=body).status_code==202;drain(ctx)
    current=app.state.conversations.turn(turn['id'])
    assert current['attempt']==2 and current['state']=='completed'
    assert len(app.state.conversations.history(active['conversation_id']))==1
    attempts=client.get(f"/api/turns/{turn['id']}/attempts").json()
    assert len(attempts)==1 and attempts[0]['error']=='LM Studio disconnected.'

def test_ordered_speech_chunks_cover_all_text_and_require_each_receipt(ctx):
    client,app,_,_,language,_,speech=ctx;assign_voice(ctx);active=activate(ctx)
    answer=('I will guard the wagon beside the old road. '*25).strip()
    async def stream(*args):yield answer
    language.stream=stream
    turn=submit(ctx,active);drain(ctx);turn=app.state.conversations.turn(turn['id'])
    chunks=turn['audio_chunks'];assert len(chunks)>2
    assert ''.join(c['text'] for c in chunks)==answer
    assert [c['sequence'] for c in chunks]==list(range(len(chunks)))
    for chunk in chunks[:-1]:
        assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':chunk['chunk_id'],'seconds':1,'complete':True}).status_code==200
    assert not app.state.conversations.turn(turn['id'])['playback_complete']
    last=chunks[-1];client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/playback",json={'client_id':active['client_id'],'chunk_id':last['chunk_id'],'seconds':1,'complete':True})
    assert app.state.conversations.turn(turn['id'])['playback_complete']

def test_context_recaps_bounded_grounded_and_originals_preserved(ctx):
    client,app,_,_,language,*_=ctx;active=activate(ctx)
    originals=[]
    for index in range(15):
        text=('Our first private code is amber. ' if index==0 else f'Scene {index}: ')+('Keep this complete original statement. '*25)
        originals.append(text.strip());submit(ctx,active,text);drain(ctx)
    turns=app.state.conversations.history(active['conversation_id'])
    assert [t['user_text'] for t in turns]==originals
    last=turns[-1]['context'];assert last['summary_id'] and last['summary_characters']<4000 and last['history_characters']<=8000
    summaries=client.get(f"/api/conversations/{active['conversation_id']}/summaries").json()
    assert 'amber' in summaries[-1]['text'] and summaries[-1]['source_ids']
    assert language.calls[-1][0]['context_summary']

def test_apply_draft_safe_boundary_retains_prior_turn_revision(ctx):
    client,app,chars,_,*_=ctx;active=activate(ctx);old=submit(ctx,active);drain(ctx)
    char=chars[0];body={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};body.update(expected_version=char['version'],draft_profile='New intentions: protect the bridge.')
    saved=client.put(f"/api/characters/{char['id']}",json=body).json()
    result=client.post(f"/api/activations/{active['id']}/apply-profile-draft",json={'client_id':active['client_id'],'expected_character_version':saved['version']})
    assert result.status_code==200,result.text
    new=result.json()['activation'];assert new['id']!=active['id'] and new['config']['profile_revision_id']!=active['config']['profile_revision_id']
    assert app.state.conversations.turn(old['id'])['config']['profile_revision_id']==active['config']['profile_revision_id']

def test_speech_parts_contiguous_even_long_words_unicode_and_short_sentences():
    for text in ['One. Two! Three?',('A'*600)+' élan.',('First sentence. '*40)]:
        parts=list(speech_parts(text));assert ''.join(p[2] for p in parts)==text
        assert all(end-start<=280 for start,end,_ in parts)

def test_speech_parts_deliver_first_sentence_early_without_splitting_titles():
    text='I need reliable guards. Deliver the wagon safely. Payment awaits at Barthen’s.'
    parts=list(speech_parts(text));assert parts[0][2]=='I need reliable guards. ' and len(parts)==3
    assert ''.join(p[2] for p in parts)==text
    text='Aye. I will visit Mr. Barthen. Then I will return.'
    parts=list(speech_parts(text));assert parts[0][2]=='Aye. I will visit Mr. Barthen. '
    assert ''.join(p[2] for p in parts)==text

def test_qwen_summary_uses_one_initial_system_message():
    import httpx
    from rpg_platform.turn_engines import LocalLanguageModel
    from rpg_platform.config import Settings
    payloads=[]
    def transport(request):
        payloads.append(json.loads(request.content));return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Aye.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            config={'profile':'NPC profile','context_summary':'Earlier GM code word: amber.','model':'local','preferences':{'max_words':40,'max_sentences':2,'temperature':.5}}
            assert ''.join([delta async for delta in LocalLanguageModel(Settings(),client).stream(config,[],'Remember?')])=='Aye.'
    asyncio.run(run());assert [m['role'] for m in payloads[0]['messages']]==['system','user'];assert 'amber' in payloads[0]['messages'][0]['content']

def test_missing_audio_is_retryable_without_a_second_user_turn(ctx):
    client,app,_,_,*_=ctx;assign_voice(ctx);active=activate(ctx);turn=submit(ctx,active);drain(ctx)
    current=app.state.conversations.turn(turn['id']);clip=current['audio_chunks'][0];job=app.state.voice_store.job(clip['speech_job_id'],internal=True)
    (app.state.settings.data_dir/job['artifact_path']).unlink()
    assert client.get(f"/api/activations/{active['id']}/turns/{turn['id']}/audio?client_id={active['client_id']}&chunk_id={clip['chunk_id']}").status_code==410
    assert app.state.conversations.turn(turn['id'])['state']=='failed'
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}).status_code==202
    drain(ctx);assert len(app.state.conversations.history(active['conversation_id']))==1
    assert app.state.conversations.turn(turn['id'])['state']=='completed'

def test_preparation_failure_exposes_recovery_state(ctx):
    client,app,_,_,language,*_=ctx
    async def unavailable(config):raise RuntimeError('LM Studio is offline. Start its local server.')
    language.check=unavailable;active=activate(ctx)
    async def finish():await asyncio.gather(*list(app.state.coordinator.preparation_tasks))
    client.portal.call(finish)
    state=client.get(f"/api/coordinator/state?client_id={active['client_id']}").json()
    assert state['worker']['preparations'][active['id']]['state']=='failed'
    async def available(config):pass
    language.check=available
    assert client.post(f"/api/activations/{active['id']}/prepare",json={'client_id':active['client_id']}).status_code==202
    client.portal.call(finish)
    assert app.state.coordinator.preparations[active['id']]['state']=='ready'

def test_partial_model_disconnect_retry_preserves_original_attempt(ctx):
    client,app,_,_,language,*_=ctx;active=activate(ctx)
    async def broken(*args):yield 'An unfinished reply';raise RuntimeError('LM Studio disconnected during streaming.')
    original=language.stream;language.stream=broken;turn=submit(ctx,active);drain(ctx)
    assert app.state.conversations.turn(turn['id'])['state']=='failed'
    language.stream=original
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}).status_code==202
    drain(ctx);previous=client.get(f"/api/turns/{turn['id']}/attempts").json()
    assert previous[0]['assistant_text']=='An unfinished reply' and len(app.state.conversations.history(active['conversation_id']))==1

def test_transcription_timeout_is_terminal_and_recording_can_be_discarded(ctx):
    client,app,_,_,_,transcriber,_=ctx;active=activate(ctx)
    async def timed_out(path,language='en'):raise TimeoutError()
    transcriber.transcribe=timed_out;capture=record(ctx,active)
    assert capture['state']=='failed' and 'timed out' in capture['error']
    assert not app.state.coordinator.recording_tasks
    assert client.post(f"/api/activations/{active['id']}/recordings/{capture['id']}/discard",json={'client_id':active['client_id']}).status_code==200

def test_dead_local_worker_is_observable_and_restarts_cleanly(tmp_path):
    import sys
    from rpg_platform.speech import ProcessSpeechEngine
    from rpg_platform.config import Settings
    runtime=tmp_path/'worker.py';runtime.write_text("import os,sys,json\nline=sys.stdin.readline()\nprint('RPG_SPEECH:'+json.dumps({'done':True,'metadata':{'pid':os.getpid()}}),flush=True)\n",encoding='utf-8')
    async def run():
        engine=ProcessSpeechEngine(Settings(data_dir=tmp_path,speech_python=sys.executable));engine.runtime_path=runtime;engine.runtime_args=[]
        first=await engine.prepare();await engine.process.wait();engine.refresh_state();assert engine.state=='failed'
        second=await engine.prepare();assert first['metadata']['pid']!=second['metadata']['pid'];await engine.process.wait();await engine.stop();assert engine.state=='unavailable'
    asyncio.run(run())

def test_preparation_retains_only_occupied_and_latest_pending_selection(ctx):
    client,app,_,_,language,*_=ctx;owner=uid()
    async def configure():
        language.prepare_gate=asyncio.Event();language.prepare_started=asyncio.Event()
        async def check(config):language.prepare_started.set();await language.prepare_gate.wait()
        language.check=check
    client.portal.call(configure);activate(ctx,0,owner,1);client.portal.call(language.prepare_started.wait)
    latest=None
    for sequence in range(2,10):latest=activate(ctx,sequence%3,owner,sequence)
    async def verify():
        await asyncio.sleep(0)
        assert len(app.state.coordinator.preparation_tasks)<=2
        language.prepare_gate.set();await asyncio.gather(*list(app.state.coordinator.preparation_tasks))
    client.portal.call(verify)
    assert app.state.coordinator.preparations[latest['id']]['state']=='ready'

def test_real_http_adapter_recovers_after_lm_server_connection_loss(ctx):
    import httpx
    from rpg_platform.turn_engines import LocalLanguageModel
    client,app,_,_,*_=ctx;calls=[]
    def transport(request):
        if request.url.path.endswith('/models'):return httpx.Response(200,json={'models':[{'type':'llm','loaded_instances':[{'id':app.state.settings.lm_studio_model}]}]})
        calls.append(request)
        if len(calls)==1:raise httpx.ConnectError('LM Studio restarted; connection refused.',request=request)
        return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Aye, I remember.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
    async def install():
        http=httpx.AsyncClient(transport=httpx.MockTransport(transport));app.state.coordinator.language=LocalLanguageModel(app.state.settings,http);return http
    http=client.portal.call(install)
    try:
        active=activate(ctx);turn=submit(ctx,active);drain(ctx);assert app.state.conversations.turn(turn['id'])['state']=='failed'
        assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}).status_code==202
        drain(ctx);assert app.state.conversations.turn(turn['id'])['assistant_text']=='Aye, I remember.';assert len(app.state.conversations.history(active['conversation_id']))==1
    finally:client.portal.call(http.aclose)

def test_late_transcription_cannot_write_into_a_retried_attempt(ctx):
    client,app,_,_,language,transcriber,_=ctx;active=activate(ctx);calls=[]
    async def configure():
        transcriber.gate=asyncio.Event();transcriber.started=asyncio.Event()
        async def recognize(path,language='en'):
            calls.append(path);index=len(calls);transcriber.started.set();await transcriber.gate.wait()
            return 'Obsolete first recognition.' if index==1 else 'Current second recognition. Complete utterance.'
        transcriber.transcribe=recognize
    client.portal.call(configure)
    response=client.post(f"/api/activations/{active['id']}/audio-turns?client_id={active['client_id']}&command_id={uid()}",content=b'complete recording');assert response.status_code==202;turn=response.json();client.portal.call(transcriber.started.wait)
    client.post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':uid()})
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}).status_code==202
    client.portal.call(transcriber.gate.set);drain(ctx)
    assert len(calls)==2 and len(language.calls)==1 and language.calls[0][2]=='Current second recognition. Complete utterance.'
    assert app.state.conversations.turn(turn['id'])['attempt']==2

def test_superseded_speech_snapshot_rejected_when_same_turn_is_retried(ctx):
    client,app,_,_,_,_,speech=ctx;assign_voice(ctx);active=activate(ctx)
    async def configure():speech.gate=asyncio.Event();speech.started=asyncio.Event()
    client.portal.call(configure);turn=submit(ctx,active);client.portal.call(speech.started.wait);old=speech.calls[0]
    client.post(f"/api/activations/{active['id']}/interrupt",json={'client_id':active['client_id'],'command_id':uid()})
    assert client.post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1}).status_code==202
    assert not app.state.speech.scope_current(old)
    client.portal.call(speech.gate.set);drain(ctx)
    current=app.state.conversations.turn(turn['id']);assert current['state']=='completed' and current['attempt']==2
    assert all(c['attempt']==2 for c in current['audio_chunks']) and speech.maximum==1
