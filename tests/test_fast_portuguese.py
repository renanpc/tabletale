import asyncio
import hashlib
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from rpg_platform.config import ROOT, Settings
from rpg_platform.kokoro_runtime import validate_snapshot
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.speech_acceleration import multilingual_generation
from rpg_platform.voice_models import VoiceSettings
from test_conversations import ctx, activate, assign_voice, submit, drain
from test_languages import change_language


def test_engine_selection_is_language_and_preset_specific(tmp_path):
    engine = ProcessSpeechEngine(Settings(data_dir=tmp_path))
    command = {'op': 'synthesize', 'snapshot': {'language': 'pt-BR', 'settings': {'portuguese_engine': 'kokoro'}}}
    assert engine.runtime_for(command)[:2] == ('kokoro', ROOT / '.kokoro-venv/Scripts/python.exe')
    command['snapshot']['language'] = 'en'
    assert engine.runtime_for(command)[0] == 'chatterbox'
    command['snapshot'].update(language='pt-BR', settings={})
    assert engine.runtime_for(command)[0] == 'chatterbox'
    assert engine.runtime_for({'op': 'embed'})[0] == 'chatterbox'  # shared speaker process base


def test_legacy_voice_serialization_and_preset_validation():
    old = VoiceSettings().model_dump(mode='json')
    assert 'portuguese_engine' not in old and 'portuguese_voice' not in old
    assert VoiceSettings.model_validate(old).model_dump(mode='json') == old
    with pytest.raises(ValidationError): VoiceSettings(portuguese_voice='af_heart')
    with pytest.raises(ValidationError): VoiceSettings(portuguese_engine='remote')


def test_fast_worker_rejects_mismatched_and_outside_reference(tmp_path):
    reference = tmp_path / 'assets/voice-references/ref.wav'
    reference.parent.mkdir(parents=True)
    reference.write_bytes(b'saved preset reference')
    snapshot = {'language': 'pt-BR', 'settings': {'portuguese_engine': 'kokoro'},
                'reference_path': str(reference), 'reference_sha256': hashlib.sha256(reference.read_bytes()).hexdigest()}
    assert validate_snapshot(snapshot, tmp_path) == 'pm_santa'
    with pytest.raises(ValueError, match='supported'): validate_snapshot({**snapshot, 'settings': {'portuguese_engine': 'kokoro', 'portuguese_voice': 'af_heart'}}, tmp_path)
    with pytest.raises(ValueError, match='integrity'): validate_snapshot({**snapshot, 'reference_sha256': 'changed'}, tmp_path)
    with pytest.raises(ValueError, match='unavailable'): validate_snapshot({**snapshot, 'reference_path': str(tmp_path / '../outside.wav')}, tmp_path)
    with pytest.raises(ValueError, match='campaign'): validate_snapshot({**snapshot, 'language': 'en'}, tmp_path)


@pytest.mark.parametrize('fails', [False, True])
def test_cleanup_preserves_transformer_hooks_and_alignment_checks(fails):
    def previous(*args): pass
    def hf_capture(*args): pass
    def alignment(*args): pass
    alignment.__qualname__ = 'AlignmentStreamAnalyzer._add_attention_spy.<locals>.attention_forward_hook'
    attention = SimpleNamespace(_forward_hooks={1: previous})
    config = SimpleNamespace(_attn_implementation='sdpa', output_attentions=False)
    model = SimpleNamespace(t3=SimpleNamespace(tfmr=SimpleNamespace(config=config, layers=[SimpleNamespace(self_attn=attention)]), compiled=False))
    def generate():
        with multilingual_generation(model):
            attention._forward_hooks.update({2: alignment, 3: hf_capture})
            config._attn_implementation='eager'; config.output_attentions=True
            assert 2 in attention._forward_hooks  # present throughout generation
            if fails: raise RuntimeError('failed generation')
    if fails:
        with pytest.raises(RuntimeError): generate()
    else: generate()
    assert attention._forward_hooks == {1: previous, 3: hf_capture}
    assert config._attn_implementation == 'sdpa' and config.output_attentions is False


def test_preparation_and_speech_freeze_selected_fast_voice(ctx):
    client, app, chars, _, _, _, engine = ctx
    assign_voice(ctx)
    chars[0] = change_language(client, chars[0], 'pt-BR').json()
    preset = next(p for p in client.get(f"/api/campaigns/{chars[0]['campaign_id']}/voice-presets").json() if p['id'] == chars[0]['voice_preset_id'])
    def save(voice):
        nonlocal preset
        response = client.put(f"/api/voice-presets/{preset['id']}", json={
            'expected_version': preset['version'], 'confirm_shared': False, 'name': preset['name'], 'asset_id': preset['asset_id'],
            'settings': {**preset['settings'], 'portuguese_engine': 'kokoro', 'portuguese_voice': voice}})
        assert response.status_code == 200, response.text
        preset = response.json()
    save('pm_alex')
    prepared = []
    async def prepare_voice(snapshot):
        prepared.append(snapshot)
        engine.state = 'ready'
    engine.prepare_voice = prepare_voice
    active = activate(ctx)
    async def wait_preparation(): await asyncio.gather(*list(app.state.coordinator.preparation_tasks))
    client.portal.call(wait_preparation)
    assert prepared[-1].settings.portuguese_voice == 'pm_alex'
    save('pf_dora')
    submit(ctx, active); drain(ctx)
    assert engine.calls and all(s.settings.portuguese_voice == 'pm_alex' for s in engine.calls)
    renewed = activate(ctx, client_id=active['client_id'], sequence=2)
    client.portal.call(wait_preparation)
    assert renewed['config']['voice']['settings']['portuguese_voice'] == 'pf_dora'
    assert prepared[-1].settings.portuguese_voice == 'pf_dora'
    response = client.post(f"/api/speech/prepare?character_id={chars[0]['id']}")
    assert response.status_code == 202
    client.portal.call(lambda: app.state.speech.preparation)
    assert prepared[-1].settings.portuguese_voice == 'pf_dora'
