import asyncio
import json

import httpx
import pytest

from rpg_platform.config import Settings
from rpg_platform.speech_runtime import engine_for_language
from rpg_platform.transcription_runtime import model_for_language
from rpg_platform.turn_engines import LocalLanguageModel
from test_conversations import ctx, activate, assign_voice, drain, uid


def change_language(client, char, language):
    campaign=next(c for c in client.get('/api/campaigns').json() if c['id']==char['campaign_id'])
    result=client.put(f"/api/campaigns/{campaign['id']}",json={'expected_version':campaign['version'],'name':campaign['name'],'description':campaign['description'],'archived':campaign['archived'],'language':language})
    return client.get(f"/api/characters/{char['id']}") if result.status_code==200 else result


def test_campaign_language_controls_all_npcs_and_global_default_only_seeds_new_campaigns(ctx):
    client,app,chars,*_=ctx
    defaults=client.get('/api/settings/response-defaults').json();defaults['preferences']['language']='pt-BR'
    assert client.put('/api/settings/response-defaults',json={'expected_version':defaults['version'],'preferences':defaults['preferences']}).status_code==200
    assert client.get(f"/api/characters/{chars[1]['id']}").json()['effective_preferences']['language']=='en'
    assert client.post('/api/campaigns',json={'name':'New Portuguese campaign'}).json()['language']=='pt-BR'
    char=change_language(client,chars[0],'pt-BR').json()
    assert all(c['effective_preferences']['language']=='pt-BR' for c in client.get(f"/api/campaigns/{char['campaign_id']}/characters").json())
    # Old clients may still send this field; it cannot override the campaign.
    body={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')}
    body.update(expected_version=char['version'],response_overrides={'language':'en'})
    assert client.put(f"/api/characters/{char['id']}",json=body).json()['effective_preferences']['language']=='pt-BR'
    assert change_language(client,char,'pt-PT').status_code==422
    assert change_language(client,char,None).json()['effective_preferences']['language']=='pt-BR'


def test_language_is_frozen_in_history_and_changing_campaign_requires_new_activation(ctx):
    client,app,chars,_,_,transcriber,speech=ctx
    assign_voice(ctx);chars[0]=change_language(client,chars[0],'pt-BR').json();active=activate(ctx)
    assert active['config']['preferences']['language']=='pt-BR'
    endpoint=f"/api/activations/{active['id']}/recordings?client_id={active['client_id']}&command_id={uid()}"
    capture=client.post(endpoint,content=b'Portuguese speech').json()
    async def finish():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
    client.portal.call(finish)
    result=client.post(f"/api/activations/{active['id']}/recordings/{capture['id']}/submit",json={'client_id':active['client_id'],'command_id':uid(),'text':'Quanto voce paga pelo trabalho?'})
    assert result.status_code==202;drain(ctx)
    assert transcriber.languages==['pt-BR'] and speech.calls and all(call.language=='pt-BR' for call in speech.calls)
    chars[0]=change_language(client,chars[0],'en').json()
    assert client.post(endpoint.split('&command_id=')[0]+f'&command_id={uid()}',content=b'Obsolete capture').status_code==409
    with app.state.db.connect() as db:
        frozen=app.state.conversations._activation(db,active['id'])
        assert frozen['config']['voice']['language']=='pt-BR' and frozen['state']=='obsolete'
    renewed=activate(ctx,client_id=active['client_id'],sequence=2)
    assert renewed['config']['preferences']['language']=='en'
    assert app.state.voice_store.snapshot(chars[0]['id'],chars[0]['version'],chars[0]['voice_revision_id']).language=='en'


@pytest.mark.parametrize('language,phrase', [('pt-BR','natural Brazilian Portuguese'), ('en','Respond in English')])
def test_language_instruction_is_explicit_with_an_english_profile(language,phrase):
    payloads=[]
    async def run():
        def respond(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'São dez moedas de ouro por pessoa.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            llm=LocalLanguageModel(Settings(),http)
            config={'profile':'You are a dwarf hiring escorts.','model':'local','preferences':{'max_words':55,'max_sentences':3,'temperature':.65,'language':language}}
            return ''.join([p async for p in llm.stream(config,[],'Quanto você paga?')])
    assert 'São dez' in asyncio.run(run())
    assert phrase in payloads[0]['messages'][0]['content']
    assert payloads[0]['messages'][-1]['content'] == 'Quanto você paga?'


def test_local_runtime_selects_multilingual_models_without_silent_english_fallback():
    assert model_for_language('distil-large-v3','pt-BR') == 'large-v3-turbo'
    assert model_for_language('tiny.en','pt-BR') == 'large-v3-turbo'
    assert model_for_language('large-v3','pt-BR') == 'large-v3'
    assert model_for_language('distil-large-v3','en') == 'distil-large-v3'
    assert engine_for_language('pt-BR') == 'chatterbox-multilingual'
    assert engine_for_language('en') == 'chatterbox-turbo'
    with pytest.raises(ValueError): engine_for_language('pt-PT')
    with pytest.raises(ValueError): model_for_language('large-v3','xx')
