"""Actual configured local LM, ordered typed groups; no ASR/recognition claims."""
import json
import re
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from verify_input_corrections import checked,Transcriber,AuditedLanguage


def uid():return str(uuid4())


def main():
    settings=replace(Settings.load(),data_dir=ROOT/'work'/('input-group-model-'+uuid4().hex))
    language=AuditedLanguage(settings);report={'scope':'real local LM with manually attributed typed groups; no microphone, ASR, TTS or recognition accuracy measurement','model':settings.lm_studio_model,'languages':{},'passed':False}
    try:
        with TestClient(create_app(settings,language_engine=language,transcriber=Transcriber())) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated ordered group verification'}));cid=campaign['id']
            table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Verification'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_TRUE_NAME_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}))
                selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            for code,a_name,b_name,questions in [
                ('en','Mira','Rook',['What do you pay each of us to escort the cargo?','Where is the wagon going?']),
                ('pt-BR','João','Brisa',['Quanto você paga para cada um de nós escoltar a carga?','Para onde vai a carroça?'])]:
                npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren '+code,'template_id':'gundren'}));values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':55,'max_sentences':3,'temperature':.4});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values))
                conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':code+' group'}));active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}))
                def member(text,index=0,**extra):return {'id':uid(),'text':text,'attribution':selections[index],**extra}
                def send(members):
                    result=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':members}));client.portal.call(app.state.coordinator.queue.join);turn=app.state.conversations.turn(result['id']);assert turn['state']=='completed',turn['error'];assert 'FORBIDDEN_' not in turn['assistant_text'];return turn
                both=send([member(questions[0]),member(questions[1],1),member('FORBIDDEN_OOC_SECRET',1,attribution={**selections[1],'role':'out_of_character'})])
                # There must be concrete answers to both independently attributed
                # questions. This is a finite fixture, not a population eval.
                answer=both['assistant_text'];assert re.search(r'\b(?:10|ten|dez)\b',answer,re.I) and re.search(r'Phandalin',answer,re.I),answer
                intro_a=f'My name is {a_name}.' if code=='en' else f'Meu nome é {a_name}.'
                intro_b=f'My name is {b_name}.' if code=='en' else f'Meu nome é {b_name}.'
                introduced=send([member(intro_a),member(intro_b,1),member('Please greet both of us by our names.' if code=='en' else 'Cumprimente nós dois pelos nossos nomes.')])
                assert a_name.casefold() in introduced['assistant_text'].casefold() and b_name.casefold() in introduced['assistant_text'].casefold(),introduced['assistant_text']
                report['languages'][code]={'both_questions':answer,'two_introductions':introduced['assistant_text'],'private_canaries_absent':True,'directed_order':[m['user_text'] for m in both['input_group']['members']]}
                print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
        report['passed']=True
    finally:
        report['calls']=language.calls;settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)


if __name__=='__main__':main()
