"""Local-engine boundary/queued-correction smoke; real-player gates stay open."""
import asyncio,copy,json,re
from dataclasses import replace
from time import perf_counter
from uuid import uuid4
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from verify_input_corrections import checked,AuditedLanguage

def uid():return str(uuid4())
def main():
    settings=replace(Settings.load(),data_dir=ROOT/'work'/('boundary-runtime-'+uuid4().hex));language=AuditedLanguage(settings)
    fixture=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav'
    report={'scope':'actual local Qwen; English actual CUDA Whisper/CPU segmentation on synthetic Hazel/Zira speech with manually corrected source boundary; Brazilian Portuguese typed queued name correction. No actual player, Portuguese ASR, TTS, room echo or recognition accuracy claim.','languages':{},'passed':False}
    try:
        with TestClient(create_app(settings,language_engine=language)) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated boundary verification'}));cid=campaign['id'];table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Fixture'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_PC_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            for code in ('en','pt-BR'):
                npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren '+code,'template_id':'gundren'}));values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':75,'max_sentences':4,'temperature':.4});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values));conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':code+' source correction'}));active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}));checked(client.put(f"/api/conversations/{conv['id']}/reply-settings",json={'expected_version':0,'mode':'paused','close_ms':600}));before_calls=len(language.calls)
                if code=='en':
                    count=sf.info(fixture).frames;metadata={'table_session_id':table['id'],'sequence':1,'source':'upload','multi_speaker':True,'chain_id':uid(),'previous_sequence':None,'frame_clock':{'stream_id':uid(),'sample_rate':16000,'start_frame':0,'end_frame':count}}
                    started=perf_counter();recording=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=fixture.read_bytes()))
                    async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
                    client.portal.call(wait);recording=app.state.conversations.recording(recording['id']);assert recording['state']=='review',recording['error'];analysis_seconds=perf_counter()-started;analysis=recording['analysis'];words=analysis['transcript']['words'];boundary=next(i for i,w in enumerate(words) if re.search(r'\bwhere\b',w['text'],re.I))
                    original=[{'id':uid(),'text':analysis['transcript']['text'],'attribution':selections[0],'source':{'recording_id':recording['id'],'analysis_id':analysis['id'],'word_ids':list(range(len(words))),'review_confirmed':True}}]
                    turn=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':original}));revised=[]
                    for index,ids in enumerate([list(range(boundary)),list(range(boundary,len(words)))]):revised.append({'id':original[0]['id'] if index==0 else uid(),'text':''.join(words[i]['text'] for i in ids).strip(),'attribution':selections[index],'source':{**original[0]['source'],'word_ids':ids}})
                    endpoint='revise-boundaries';source_evidence={'original_words':len(words),'all_word_ids':list(range(len(words))),'analysis_seconds_including_cold_load':analysis_seconds,'manually_chosen_boundary':boundary}
                else:
                    original=[{'id':uid(),'text':'Meu nome é Alaric. Quanto você paga para escoltar a carga?','attribution':selections[0]},{'id':uid(),'text':'Meu nome é Brisa. Para onde vai a carroça? Cumprimente nós dois pelos nomes.','attribution':selections[1]}]
                    turn=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':original}));revised=copy.deepcopy(original);revised[0]['text']='Meu nome é João. Quanto você paga para escoltar a carga?';endpoint='correct';source_evidence={'typed_input':True,'original_mistaken_name':'Alaric','corrected_reported_name':'João'}
                changed=checked(client.post(f"/api/activations/{active['id']}/input-groups/{turn['id']}/{endpoint}",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1,'expected_group_revision':1,'members':revised,'reason':'FORBIDDEN_CORRECTION_REASON','confirm_retcon':True}))['turn']
                assert changed['state']=='queued' and changed['context']['input_correction']['mode']=='queued_replace' and len(language.calls)==before_calls
                started=perf_counter();reply=checked(client.post(f"/api/activations/{active['id']}/answer-pending",json={'client_id':active['client_id'],'command_id':uid()}));client.portal.call(app.state.coordinator.queue.join);reply=app.state.conversations.turn(reply['id']);elapsed=perf_counter()-started;assert reply['state']=='completed',reply['error'];text=reply['assistant_text']
                report['languages'][code]={**source_evidence,'reply':text,'reply_seconds':elapsed,'no_model_call_before_explicit_close':True,'private_canaries_absent':True,'correction_mode':changed['context']['input_correction']['mode']}
                assert re.search(r'\b(?:10|ten|dez)\b',text,re.I) and re.search(r'Phandalin',text,re.I),text
                if code=='pt-BR':assert 'João' in text and 'Brisa' in text and 'Alaric' not in text,text
                print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
        report['passed']=True
    finally:
        settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)

if __name__=='__main__':main()
