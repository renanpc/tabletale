import json
import pytest
from test_cloud_models import PROVIDERS,MODELS,Server,SECRET,install
from test_model_settings import configured,connection,pc
from test_conversations import ctx,assign_voice
from test_table import checked
from tools.provider_live_probe import run_probe


@pytest.mark.parametrize('provider',PROVIDERS)
def test_release_probe_is_metadata_only_without_generation_scope(configured,provider):
    ctx,_=configured;c=connection(ctx,provider,'cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':SECRET}));server=Server(provider);http=install(ctx,server)
    try:
        report=run_probe(ctx[0],c['id'],MODELS[provider]);assert report['state']=='metadata_only' and report['generation_verified'] is False
        assert not server.payloads() and all(v is None for v in report['measurements'].values())
    finally:ctx[0].portal.call(http.aclose)


@pytest.mark.parametrize('provider',PROVIDERS)
def test_authorized_roleplay_probe_keeps_campaigns_out_of_cloud_and_missing_phases_unknown(configured,provider):
    ctx,_=configured;c=connection(ctx,provider,'cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':SECRET}));server=Server(provider);http=install(ctx,server)
    try:
        report=run_probe(ctx[0],c['id'],MODELS[provider],allow_billable=True)
        assert report['generation_verified'] and report['api_mode'] and report['measurements']['first_text_seconds'] is not None
        assert report['measurements']['local_tts_seconds'] is None and report['measurements']['first_playback_seconds'] is None
        payload=json.dumps(server.payloads()[0]);assert 'neutral roleplay benchmark' in payload and 'Gundren' not in payload and SECRET not in json.dumps(report)
        with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM conversation_turns').fetchone()[0]==0
    finally:ctx[0].portal.call(http.aclose)


def test_roleplay_probe_can_use_an_existing_voice_locally_without_adding_conversation(configured):
    ctx,_=configured;assign_voice(ctx);c=connection(ctx,'openai','cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':SECRET}));server=Server('openai');http=install(ctx,server)
    try:
        report=run_probe(ctx[0],c['id'],MODELS['openai'],allow_billable=True,speech_character=ctx[2][0]['id'])
        assert report['local_speech']['state']=='completed' and report['measurements']['local_tts_seconds'] is not None and report['measurements']['first_playback_seconds'] is None
        assert len(ctx[6].calls)==1
        with ctx[1].state.db.connect() as db:assert db.execute('SELECT count(*) FROM conversation_turns').fetchone()[0]==0
    finally:ctx[0].portal.call(http.aclose)
