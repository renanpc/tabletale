"""Actual local LLM checks; typed private assignments, not voice accuracy trials."""
import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from rpg_platform.turn_engines import LocalLanguageModel


def checked(response):response.raise_for_status();return response.json()


class Transcriber:
    state='ready';detail='Typed verification; ASR not used'
    async def prepare(self,language='en'):pass
    async def stop(self):pass


class AuditedLanguage:
    def __init__(self,settings):self.settings=settings;self.calls=[]
    async def check(self,config):
        async with httpx.AsyncClient(trust_env=False) as http:await LocalLanguageModel(self.settings,http).check(config)
    async def stream(self,config,history,text):
        assert 'FORBIDDEN_' not in json.dumps([config,history,text])
        self.calls.append({'speaker':config.get('speaker_context'),'history_turns':len(history),'language':config['preferences']['language']})
        async with httpx.AsyncClient(trust_env=False) as http:
            async for delta in LocalLanguageModel(self.settings,http).stream(config,history,text):yield delta


def main():
    from dataclasses import replace
    base=Settings.load();root=ROOT/'work'/('input-correction-model-'+uuid4().hex);settings=replace(base,data_dir=root);language=AuditedLanguage(settings)
    report={'scope':'real local LLM; typed private casting; no speaker recognition accuracy claim','model':settings.lm_studio_model,'languages':{},'passed':False}
    with TestClient(create_app(settings,language_engine=language,transcriber=Transcriber())) as client:
        app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated correction model check'}))
        npc=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Gundren','template_id':'gundren'}))
        table=checked(client.post(f"/api/campaigns/{campaign['id']}/table-sessions",json={'title':'Verification'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
        selections=[]
        for suffix in ('A','B'):
            player=checked(client.post(f"/api/campaigns/{campaign['id']}/players",json={'label':'FORBIDDEN_HUMAN_'+suffix}))
            pc=checked(client.post(f"/api/campaigns/{campaign['id']}/player-characters",json={'name':'FORBIDDEN_PC_'+suffix,'notes':'FORBIDDEN_SHEET_'+suffix}))
            cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}))
            selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
        for code,question,corrected,followup in [('en','Hello. What is the escort job?','What payment can you offer us for escorting the wagon?','Do you already know my name?'),('pt-BR','Olá. Qual é o trabalho de escolta?','Que pagamento você oferece para escoltar a carroça?','Você já sabe o meu nome?')]:
            values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':55,'max_sentences':3,'temperature':.65});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values))
            conversation=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':code+' correction'}));owner=str(uuid4())
            active=checked(client.post('/api/coordinator/activate',json={'client_id':owner,'command_id':str(uuid4()),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conversation['id']}))
            def speak(text,selection):
                turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':owner,'command_id':str(uuid4()),'text':text,'attribution':selection}));client.portal.call(app.state.coordinator.queue.join);turn=app.state.conversations.turn(turn['id']);assert turn['state']=='completed',turn['error'];assert 'FORBIDDEN_' not in turn['assistant_text'];return turn
            original=speak(question,selections[0]);calls=len(language.calls)
            response=checked(client.post(f"/api/activations/{active['id']}/turns/{original['id']}/correct-input",json={'client_id':owner,'command_id':str(uuid4()),'expected_attempt':1,'expected_attribution_version':1,'attribution':selections[1],'corrected_text':corrected,'reason':'FORBIDDEN_CORRECTION_REASON','confirm_retcon':True}))
            assert response['turn']['assistant_text']==original['assistant_text'] and len(language.calls)==calls
            checked(client.post(f"/api/activations/{active['id']}/turns/{original['id']}/retry",json={'client_id':owner,'command_id':str(uuid4()),'expected_attempt':1}));client.portal.call(app.state.coordinator.queue.join);revised=app.state.conversations.turn(original['id']);assert revised['state']=='completed',revised['error']
            # The earlier text-only reply was available to the GM. Retrying
            # preserves it as corrected-input evidence, not a second utterance.
            assert language.calls[-1]['history_turns']==1 and 'FORBIDDEN_' not in revised['assistant_text']
            following=speak(followup,selections[1]);assert following['attribution']['public']['name_known_to_npc'] is None
            report['languages'][code]={'original_reply':original['assistant_text'],'corrected_input':corrected,'explicit_retry_reply':revised['assistant_text'],'unknown_name_reply':following['assistant_text'],'correction_did_not_auto_generate':True,'private_canary_absent_from_model_inputs_and_outputs':True}
            print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
    report.update(passed=True,calls=language.calls);(root/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(root,flush=True)


if __name__=='__main__':main()
