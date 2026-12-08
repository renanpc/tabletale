import asyncio
import json

import httpx
import pytest

from rpg_platform.config import Settings
from rpg_platform.turn_engines import LocalLanguageModel


@pytest.mark.parametrize('reply',['There','No','I need reliable escorts','.', 'A reply cut mid-sentence'])
def test_fragments_with_stop_finish_reason_are_not_treated_as_complete_speech(reply):
    async def run():
        def respond(request):
            return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':reply},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            config={'profile':'You are an NPC.','model':'local','preferences':{'max_words':55,'max_sentences':3,'temperature':.65}}
            with pytest.raises(RuntimeError,match='incomplete'):
                _=''.join([p async for p in LocalLanguageModel(Settings(),http).stream(config,[],'What is the catch?')])
    asyncio.run(run())


def test_interrupted_history_uses_only_heard_evidence_as_data_and_allowlists_speaker_fields():
    payloads=[]
    async def run():
        def respond(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'The road can be dangerous, friend.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            config={'profile':'You are an NPC.','model':'local','preferences':{'max_words':55,'max_sentences':3,'temperature':.65},'speaker_context':{'role':'player_character','contact_ref':'opaque-contact','private_name':'PRIVATE_CANARY'},'accepted_introductions':[{'name':'Corvo','subject':'self','contact_ref':'opaque-contact','private_name':'INTRO_CANARY'}],'unresolved_introductions':[{'name_candidate':'Mira','subject':'other','player_name':'PENDING_CANARY'}]}
            history=[{'user_text':'What work?','assistant_text':'','reply_status':'interrupted_or_incomplete','attribution':{'private':'FORBIDDEN_CANARY'}},
                     {'user_text':'What is the catch?','assistant_text':'There','private_name':'OTHER_CANARY'}]
            return ''.join([p async for p in LocalLanguageModel(Settings(),http).stream(config,history,'Could you explain?')])
    assert asyncio.run(run()).endswith('friend.')
    messages=payloads[0]['messages'];assert [m['role'] for m in messages]==['system','user']
    data=json.dumps(messages)
    assert 'CANARY' not in data and 'CHRONOLOGICAL CONVERSATION DATA' in data
    assert 'interrupted_or_incomplete' in data
    assert json.loads(messages[-1]['content'])['speaker']['contact_ref']=='opaque-contact'
