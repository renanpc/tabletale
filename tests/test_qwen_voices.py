import hashlib
import json
from pathlib import Path
import pytest
from test_conversations import ctx,assign_voice,activate,submit,drain
from test_simple_voices import form
from test_languages import change_language
from test_table import checked
from rpg_platform.config import Settings
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.qwen_runtime import validate_snapshot
from rpg_platform.voice_models import VoiceSettings
from rpg_platform.portability import Portability,digest

def test_qwen_transcript_snapshot_is_frozen_per_npc_and_survives_model_switch_and_export(ctx):
    client,app,chars,*_=ctx;old=assign_voice(ctx);char=change_language(client,chars[0],'pt-BR').json()
    body=form(char,engine='qwen3',source='recording',asset_id=old['asset_id'],reference_text='Olá, meus amigos.')
    draft=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json=body))
    client.portal.call(app.state.speech.queue.join)
    assert app.state.voice_store.get(old['id'])['revision_id']==old['revision_id']
    char=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=body));chars[0]=char
    saved=app.state.voice_store.snapshot(char['id'],char['version'],char['voice_revision_id'])
    reference,text=validate_snapshot(saved.model_dump(mode='json'),app.state.settings.data_dir)
    assert reference.is_file() and text=='Olá, meus amigos.' and saved.language=='pt-BR'
    active=activate(ctx);submit(ctx,active);drain(ctx)
    assert ctx[-1].calls[-1].settings.engine=='qwen3' and ctx[-1].calls[-1].settings.reference_text==text
    char=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=form(char,engine='kokoro',reference_text=text)))
    char=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=form(char,engine='qwen3',source='recording')))
    setup=checked(client.get(f"/api/characters/{char['id']}/voice-settings"));assert setup['reference_text']==text and setup['engine']=='qwen3'
    job=checked(client.get(f"/api/speech/jobs/{draft['id']}"));assert job['snapshot']['settings']['reference_text']==text
    package=Portability(app.state.library,app.state.settings.data_dir);raw=package.export(char['campaign_id'],include_audio=True)
    result=package.apply_import(raw,digest(raw));copied=next(c for c in client.get(f"/api/campaigns/{result['campaign_id']}/characters").json() if c['name']==char['name'])
    snapshot=app.state.voice_store.snapshot(copied['id'],copied['version'],copied['voice_revision_id'])
    assert snapshot.settings.reference_text==text and snapshot.settings.reference_text_sha256==saved.reference_sha256

def test_qwen_requires_correct_reference_and_does_not_change_shared_preset(ctx):
    client,app,chars,*_=ctx;old=assign_voice(ctx);char=chars[0]
    other=checked(client.put(f"/api/characters/{chars[1]['id']}/voice",json={'expected_version':chars[1]['version'],'preset_id':old['id']}))
    url=f"/api/characters/{char['id']}/voice-settings"
    assert client.put(url,json=form(char,engine='qwen3',source='recording')).status_code==422
    assert client.put(url,json=form(char,engine='qwen3')).status_code==422
    saved=checked(client.put(url,json=form(char,engine='qwen3',source='recording',reference_text='Hello, friends.')))
    assert saved['voice_preset_id']!=old['id']
    assert checked(client.get(f"/api/characters/{other['id']}"))['voice_revision_id']==old['revision_id']
    snapshot=app.state.voice_store.snapshot(saved['id'],saved['version'],saved['voice_revision_id']).model_dump(mode='json')
    snapshot['settings']['reference_text_sha256']='0'*64
    with pytest.raises(ValueError,match='sample changed'):validate_snapshot(snapshot,app.state.settings.data_dir)
    assert client.post(f"/api/characters/{char['id']}/voice-draft-preview",json=form(char,engine='qwen3',source='recording',reference_text='stale')).status_code==409

def test_local_reference_transcription_is_scoped_to_campaign_and_never_saved_implicitly(ctx):
    client,app,chars,*_=ctx;preset=assign_voice(ctx);char=chars[0];calls=[]
    async def transcribe(path,language,sha):calls.append((path,language,sha));return 'Exact sample words.'
    app.state.coordinator.transcriber.transcribe_reference=transcribe
    before=app.state.voice_store.get(preset['id'])
    result=checked(client.post(f"/api/characters/{char['id']}/reference-transcript",json={'asset_id':preset['asset_id']}))
    assert result['text']=='Exact sample words.' and len(calls)==1
    assert calls[0][2]==hashlib.sha256(calls[0][0].read_bytes()).hexdigest()
    assert app.state.voice_store.get(preset['id'])==before
    campaign=checked(client.post('/api/campaigns',json={'name':'Other'}));other=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Other NPC'}))
    assert client.post(f"/api/characters/{other['id']}/reference-transcript",json={'asset_id':preset['asset_id']}).status_code==422
    assert len(calls)==1

def test_legacy_serialization_unchanged_and_qwen_selects_isolated_worker():
    assert 'reference_text' not in VoiceSettings().model_dump(mode='json')
    assert 'reference_text_sha256' not in VoiceSettings().model_dump(mode='json')
    engine=ProcessSpeechEngine(Settings())
    kind,python,runtime,args=engine.runtime_for({'snapshot':{'settings':{'engine':'qwen3'},'language':'pt-BR'}})
    assert kind=='qwen3' and python.parent.parent.name=='.qwen-fast-venv' and runtime.name=='qwen_runtime.py'
    assert '--device' in args

def test_upstream_fallback_is_explicit_and_uses_unchanged_environment():
    engine=ProcessSpeechEngine(Settings(qwen_backend='upstream'))
    kind,python,runtime,_=engine.runtime_for({'snapshot':{'settings':{'engine':'qwen3'},'language':'pt-BR'}})
    assert kind=='qwen3' and python.parent.parent.name=='.qwen-tts-venv' and runtime.name=='qwen_legacy_runtime.py'
    with pytest.raises(ValueError):Settings(qwen_backend='automatic')

def test_setup_reports_missing_again_if_previously_ready_weights_disappear(monkeypatch):
    from rpg_platform.voice_setup import VoiceSetup
    import rpg_platform.voice_setup as module
    monkeypatch.setattr(module,'ready',lambda:False)
    setup=VoiceSetup();setup.state='ready'
    assert setup.status()['state']=='missing' and not setup.status()['ready']
    assert 'missing' in setup.status()['detail']

def test_setup_failure_can_retry_and_shutdown_cancels_only_its_task(monkeypatch,tmp_path):
    import asyncio
    import rpg_platform.voice_setup as module
    monkeypatch.setattr(module,'ready',lambda:False)
    monkeypatch.setattr(module,'ROOT',tmp_path)
    class Process:
        returncode=1
        async def wait(self):return 1
    calls=[]
    async def create(*args,**kwargs):calls.append(args);return Process()
    monkeypatch.setattr(module.asyncio,'create_subprocess_exec',create)
    async def check():
        setup=module.VoiceSetup()
        assert (await setup.start())['state']=='installing'
        await setup.task
        assert setup.status()['state']=='failed'
        await setup.start();await setup.task
        assert len(calls)==2 and all('setup-qwen-tts.ps1' in str(args) for args in calls)
        await setup.close()
    asyncio.run(check())
