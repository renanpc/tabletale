"""Package/CLI/actual CPU smoke using two generated Windows voices; no room corpus."""
import asyncio
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import httpx
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from rpg_platform.portability import Portability
from rpg_platform.speaker_catalog import model_identity
from rpg_platform.speaker_corpus import sha


def main():
    root=ROOT/'work'/('speaker-corpus-smoke-'+uuid4().hex);root.mkdir();audio=root/'synthetic';audio.mkdir();report={'passed':False,'scope':'Private package/CLI extraction and actual CPU-candidate smoke with generated Windows Hazel/Zira speech. Deterministic vectors only construct isolated fixture profiles; evaluation re-embeds actual files. No third voice/actual guest supplied, so no operating point is expected. No real-player accuracy, corpus acceptance or NPC/LLM/TTS pipeline claim.','source_is_player_corpus':False,'full_feature_qualified':False}
    phrases=[
        'I will take the northern road before sunset and check the bridge along the way. We have packed food and water for the journey, and I shall speak with the wagon driver when we reach the market in the morning.',
        'The old inn has a quiet room beside the kitchen where travellers can rest and share their stories. I would like to hear about the road ahead before choosing a guide, because we must deliver these supplies safely and return before winter.',
        'Please keep the horses near the well while I count the sacks of grain and check the wheels. Our friends are waiting at the gate with their packs, and we should agree on a fair payment before beginning this long journey together.',
        'What will happen if the rain delays the journey? I can help repair the wagon and find a dry place for the supplies, but I need to know who will meet us when we arrive and where we should leave the cargo.',
        'There is a path through the hills that might save us some time. I have not travelled there recently, so we ought to ask a local guide about the weather and any trouble before we decide which road is best for the wagon.',
        'Before we leave this town, I want to buy another rope and a small lantern. We can meet the rest of the party by the stable after breakfast, then speak to the merchant about the route and the payment for our work.',
    ]
    spec=[]
    for who,voice in enumerate(('Microsoft Hazel Desktop','Microsoft Zira Desktop')):
        for i,text in enumerate(phrases):spec.append({'id':f'v{who}-{i}','voice':voice,'text':text})
    (root/'speech.json').write_text(json.dumps(spec),'utf-8')
    script=root/'generate.ps1';script.write_text('''param([string]$Spec,[string]$Output)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voiceWriter=New-Object System.Speech.Synthesis.SpeechSynthesizer
$format=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo -ArgumentList @(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
try {
 $voiceWriter.Rate=-1
 foreach($item in (Get-Content -LiteralPath $Spec -Raw -Encoding UTF8 | ConvertFrom-Json)) {
  $voiceWriter.SelectVoice($item.voice)
  $voiceWriter.SetOutputToWaveFile((Join-Path $Output ($item.id+'.wav')),$format)
  $voiceWriter.Speak($item.text)
  $voiceWriter.SetOutputToNull()
 }
} finally {$voiceWriter.Dispose()}
''','utf-8')
    result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),'-Spec',str(root/'speech.json'),'-Output',str(audio)],capture_output=True,text=True,timeout=120,creationflags=0x08000000);assert result.returncode==0,result.stdout+result.stderr
    class NoEngine:
        state='unavailable';detail='No conversation engine in corpus fixture';metadata={}
        async def stop(self):pass
        async def stream(self,*args):raise AssertionError('Corpus preparation must not call a language model');yield ''
    class FixtureVectors:
        state='ready';detail='Deterministic setup vectors, not recognition';metadata={}
        def __init__(self):self.person=0
        async def stop(self):pass
        async def embed(self,path,min_voiced_seconds=1.5):
            v=[0.]*256;v[self.person]=1.
            return {'eligible':True,'embedding':v,'windows':[v]*3,'quality':{'duration_seconds':sf.info(path).duration,'voiced_seconds':min(8,sf.info(path).duration)},'metadata':{'model_id':model_identity('resnet34'),'provider':'cpu','dimension':256}}
    engine=FixtureVectors();settings=replace(Settings.load(),data_dir=root/'fixture',speaker_model='resnet34');app=create_app(settings,language_engine=NoEngine(),speech_engine=NoEngine(),transcriber=NoEngine(),speaker_engine=engine,transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
    def checked(response):response.raise_for_status();return response.json()
    try:
        with TestClient(app) as client:
            campaign=checked(client.post('/api/campaigns',json={'name':'SYNTHETIC corpus tooling only'}));table=checked(client.post(f"/api/campaigns/{campaign['id']}/table-sessions",json={'title':'Two generated voices; no actual guest'}))
            for who in range(2):
                player=checked(client.post(f"/api/campaigns/{campaign['id']}/players",json={'label':'SYNTHETIC voice '+str(who)}));checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id']}));engine.person=who;ids=[]
                for i in range(6):
                    raw=(audio/f'v{who}-{i}.wav').read_bytes()
                    if i<3:ids.append(checked(client.post(f"/api/players/{player['id']}/speaker-enrollments",content=raw))['id'])
                    else:checked(client.post(f"/api/table-sessions/{table['id']}/speaker-probes",params={'split':'calibration' if i<5 else 'held_out','expected_player_id':player['id']},content=raw))
                checked(client.post(f"/api/players/{player['id']}/speaker-profile",json={'sample_ids':ids,'expected_profile_version':0,'confirm_speaker':True}))
            package=root/'synthetic.rpgcampaign';package.write_bytes(Portability(app.state.library,settings.data_dir).export(campaign['id'],include_biometrics=True));before=sha((settings.data_dir/'platform.sqlite3').read_bytes())
            def cli(arguments,expected):
                call=subprocess.run([sys.executable,'-m','rpg_platform.speaker_corpus_cli',*arguments],cwd=ROOT,capture_output=True,text=True,timeout=300,creationflags=0x08000000);assert call.returncode==expected,call.stdout+call.stderr;return json.loads(call.stdout)
            corpus=root/'corpus';prepared=cli(['prepare',str(package),'--session',table['id'],'--output',str(corpus)],0);assert prepared['recordings']==12
            manifest=corpus/'corpus.json';assert 'Confirm consent' in cli(['check',str(manifest)],2)['error'];data=json.loads(manifest.read_text());data.update(corpus_kind='synthetic_software_fixture',consent_confirmed=True,source_split_confirmed=True)
            for r in data['recordings']:r['annotations'].update(language='en',style='natural',condition='synthetic_quiet',sitting='synthetic-'+r['split'],source_group=r['id'])
            manifest.write_text(json.dumps(data,indent=2),'utf-8');checked_manifest=cli(['check',str(manifest)],0);assert checked_manifest['splits']=={'enrollment':6,'calibration':4,'held_out':2}
            output=root/'evaluation';out=cli(['run',str(manifest),'--output',str(output)],2);evaluation=json.loads((output/'report.json').read_text());assert evaluation['status']=='completed_no_operating_point'
            for key,model in evaluation['models'].items():
                assert model['metadata']['provider']=='cpu' and model['metadata']['model_id']==model_identity(key) and model['status']=='no_operating_point' and len(model['extraction'])==12 and model['owned_worker_stopped'] and model['statistics'] is None
            # Retain an intentionally quiet derivative as a counted stress
            # input. Its original group stays with its held-out source; this
            # is not an independent extra speaker/accuracy trial.
            source=next(r for r in data['recordings'] if r['split']=='held_out')
            quiet=root/'synthetic-quiet.wav';samples,rate=sf.read(corpus/source['audio']);sf.write(quiet,samples*.0001,rate,subtype='PCM_16')
            bad=root/'invalid-audio.bin';bad.write_bytes(b'not an audio file');before_manifest=manifest.read_bytes()
            rejected=cli(['add',str(manifest),str(bad),'--known',source['expected_speaker_id']],2)
            assert 'error' in rejected and manifest.read_bytes()==before_manifest
            added=cli(['add',str(manifest),str(quiet),'--known',source['expected_speaker_id'],'--language','en','--style','stress','--condition','synthetic_quiet','--sitting',source['annotations']['sitting'],'--source-group',source['annotations']['source_group']],0)
            assert added['quality_prefilter_applied'] is False and added['requires_reconfirmation']
            assert 'Confirm consent' in cli(['check',str(manifest)],2)['error']
            before_duplicate=manifest.read_bytes();assert 'Duplicate' in cli(['add',str(manifest),str(quiet),'--known',source['expected_speaker_id']],2)['error'] and manifest.read_bytes()==before_duplicate
            values=json.loads(manifest.read_text());values.update(consent_confirmed=True,source_split_confirmed=True);manifest.write_text(json.dumps(values,indent=2),'utf-8');assert cli(['check',str(manifest)],0)['recordings']==13
            raw_output=root/'evaluation-with-quiet';cli(['run',str(manifest),'--output',str(raw_output)],2);raw_report=json.loads((raw_output/'report.json').read_text())
            for key,model in raw_report['models'].items():
                assert model['owned_worker_stopped'] and model['status']=='no_operating_point' and model['statistics'] is None
                quiet_result=next(r for r in model['extraction'] if r['recording_id']==added['recording_id'])
                assert quiet_result['eligible'] is False and model['quality_by_split']['held_out']['processed']==3 and model['quality_by_split']['held_out']['ineligible']>=1
            assert sha((settings.data_dir/'platform.sqlite3').read_bytes())==before
            with app.state.db.connect() as db:assert db.execute('SELECT count(*) FROM npc_contacts').fetchone()[0]==0 and db.execute('SELECT count(*) FROM conversation_turns').fetchone()[0]==0
            report.update(passed=True,prepared_recordings=12,actual_cpu_candidates=list(evaluation['models']),model_statuses={k:v['status'] for k,v in evaluation['models'].items()},private_reports=str(output),raw_add_reports=str(raw_output),raw_added_quiet_derivative_counted_ineligible_by_both_models=True,raw_invalid_audio_structured_error_without_mutation=True,raw_add_requires_new_consent=True,duplicate_add_preserves_manifest=True,refused_missing_actual_guest_without_inventing_threshold=True,fixture_database_unchanged=True,npc_side_effects=0)
    finally:(root/'report.json').write_text(json.dumps(report,indent=2),'utf-8');print(root,flush=True)


if __name__=='__main__':main()
