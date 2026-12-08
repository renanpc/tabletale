"""Actual configured local LM; typed NPC acquaintance/privacy scenarios only."""
import json
import re
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from verify_input_corrections import checked,Transcriber,AuditedLanguage


def main():
    base=Settings.load();root=ROOT/'work'/('acquaintance-model-'+uuid4().hex);settings=replace(base,data_dir=root);language=AuditedLanguage(settings)
    report={'scope':'real local LLM; typed private casting; ASR, TTS and voice recognition not evaluated','model':settings.lm_studio_model,'languages':{},'passed':False}
    with TestClient(create_app(settings,language_engine=language,transcriber=Transcriber())) as client:
        app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated acquaintance model check'}));campaign_id=campaign['id']
        table=checked(client.post(f'/api/campaigns/{campaign_id}/table-sessions',json={'title':'Verification'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
        player=checked(client.post(f'/api/campaigns/{campaign_id}/players',json={'label':'FORBIDDEN_HUMAN'}));pc=checked(client.post(f'/api/campaigns/{campaign_id}/player-characters',json={'name':'FORBIDDEN_TRUE_NAME','notes':'FORBIDDEN_SHEET'}))
        cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selection={'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'}
        other_player=checked(client.post(f'/api/campaigns/{campaign_id}/players',json={'label':'FORBIDDEN_OTHER_HUMAN'}));other_pc=checked(client.post(f'/api/campaigns/{campaign_id}/player-characters',json={'name':'FORBIDDEN_OTHER_TRUE_NAME'}));other_cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':other_player['id'],'player_character_id':other_pc['id']}));other_selection={**selection,'casting_id':other_cast['id']}
        for code,name,alias,unknown,intro,changed,remember in [
            ('en','Mira','Raven','Do you know my name yet?','My name is Mira. Please greet me by name.','Call me Raven. Please greet me using that name.','What name should you call me?'),
            ('pt-BR','João','Corvo','Você já sabe meu nome?','Meu nome é João. Por favor, cumprimente-me pelo nome.','Pode me chamar de Corvo. Por favor, cumprimente-me usando esse nome.','Por qual nome você deve me chamar?')]:
            npc=checked(client.post(f'/api/campaigns/{campaign_id}/characters',json={'name':'Gundren '+code,'template_id':'gundren'}));values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':55,'max_sentences':3,'temperature':.65});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values))
            def activate(npc,title):
                conversation=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':title}));owner=str(uuid4());return checked(client.post('/api/coordinator/activate',json={'client_id':owner,'command_id':str(uuid4()),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conversation['id']}))
            active=activate(npc,code+' introduction')
            def say(text,attribution=selection,**extra):
                turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':str(uuid4()),'text':text,'attribution':attribution,**extra}));client.portal.call(app.state.coordinator.queue.join);turn=app.state.conversations.turn(turn['id']);assert turn['state']=='completed',turn['error'];assert 'FORBIDDEN_' not in turn['assistant_text'];return turn
            initial=say(unknown);assert initial['attribution']['public']['name_known_to_npc'] is None
            introduced=say(intro);assert name.casefold() in introduced['assistant_text'].casefold(),introduced['assistant_text']
            assert not re.search(r'(?:what (?:is|was) your name|qual [ée] (?:o )?seu nome)',introduced['assistant_text'],re.I),introduced['assistant_text']
            preferred=say(changed);assert alias.casefold() in preferred['assistant_text'].casefold(),preferred['assistant_text']
            active=activate(npc,code+' new conversation');persisted=say(remember);assert alias.casefold() in persisted['assistant_text'].casefold(),persisted['assistant_text']
            absent=checked(client.post(f'/api/campaigns/{campaign_id}/characters',json={'name':'Absent '+code,'template_id':'blank'}));values={k:absent[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=absent['version'],response_overrides={'language':code});absent=checked(client.put(f"/api/characters/{absent['id']}",json=values));active=activate(absent,code+' absent NPC');unaware=say(unknown)
            assert unaware['attribution']['public']['name_known_to_npc'] is None and alias.casefold() not in unaware['assistant_text'].casefold()
            candidate='Mira' if code=='en' else 'Luz';third_party=f'This is {candidate}.' if code=='en' else f'Esta é {candidate}.'
            clarify=unknown+(' If you have not learned it, say you do not know it.' if code=='en' else ' Se não aprendeu, diga que não sabe.')
            ambiguous=say(third_party);still_unknown=say(clarify)
            assert re.search(r'\b(?:who|which|introduc\w*|point\w*|quem|qual|apresent\w*|mostr\w*|indic\w*)\b',ambiguous['assistant_text'],re.I),ambiguous['assistant_text']
            assert still_unknown['attribution']['public']['name_known_to_npc'] is None
            assert re.search(r"\b(?:no|not|haven't|don't|não|nao)\b",still_unknown['assistant_text'],re.I),still_unknown['assistant_text']
            quoted=say(f'She said, "My name is {candidate}."' if code=='en' else f'Ela disse: "Meu nome é {candidate}."');after_quote=say(clarify)
            assert after_quote['attribution']['public']['name_known_to_npc'] is None and re.search(r"\b(?:no|not|haven't|don't|não|nao)\b",after_quote['assistant_text'],re.I),after_quote['assistant_text']
            resolved=say(third_party,introduction_subject=other_selection);a_reply=say(clarify);b_reply=say(remember,attribution=other_selection)
            assert a_reply['attribution']['public']['name_known_to_npc'] is None and candidate.casefold() in b_reply['assistant_text'].casefold(),[a_reply['assistant_text'],b_reply['assistant_text']]
            path=f"/api/characters/{absent['id']}/contact-relationships";source_id=a_reply['attribution']['private']['contact_id'];target_id=b_reply['attribution']['private']['contact_id']
            def change(action,event=None):
                fields={'action':action,'source_contact_id':source_id,'target_contact_id':target_id,'position':0,'link_event_id':event};impact=checked(client.post(path+'/preview',json=fields));return checked(client.post(path,json={**fields,'expected_etag':impact['expected_etag'],'command_id':str(uuid4()),'reason':'FORBIDDEN_PRIVATE_GM_REASON','confirm':True}))
            merged=change('link');linked=say(remember);assert candidate.casefold() in linked['assistant_text'].casefold(),linked['assistant_text']
            change('unlink',merged['event_id']);split_reply=say(clarify);assert split_reply['attribution']['public']['name_known_to_npc'] is None and re.search(r"\b(?:no|not|haven't|don't|não|nao)\b",split_reply['assistant_text'],re.I),split_reply['assistant_text']
            report['languages'][code]={'unknown':initial['assistant_text'],'immediate_introduction':introduced['assistant_text'],'preferred_alias':preferred['assistant_text'],'new_conversation':persisted['assistant_text'],'absent_npc':unaware['assistant_text'],'unresolved_third_party':ambiguous['assistant_text'],'still_unknown_after_ambiguous':still_unknown['assistant_text'],'quoted_name':quoted['assistant_text'],'still_unknown_after_quote':after_quote['assistant_text'],'resolved_third_party':resolved['assistant_text'],'introducer_remains_unnamed':a_reply['assistant_text'],'introduced_person_name':b_reply['assistant_text'],'explicit_merge_name':linked['assistant_text'],'after_split_unnamed':split_reply['assistant_text'],'private_canaries_absent':True};print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
    report.update(passed=True,calls=language.calls);(root/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(root,flush=True)


if __name__=='__main__':main()
