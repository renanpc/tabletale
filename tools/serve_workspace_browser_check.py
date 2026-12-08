"""Isolated browser fixture: real Web Audio, PCM worklet, VAD, STT, LM and TTS.

The synthetic microphone replaces only getUserMedia in this test-only host.
It is never mounted by the production application.
"""
from pathlib import Path
import sys
import uvicorn
import os
from fastapi.responses import FileResponse,HTMLResponse
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary
from rpg_platform.voice_assets import VoiceAssets
from rpg_platform.voice_store import VoiceStore
from rpg_platform.voice_models import VoiceSettings
from rpg_platform.workspace_store import WorkspaceStore

def main():
    data=Path(os.getenv('RPG_BROWSER_CHECK_ROOT',str(ROOT/'work/browser-milestone-04')));settings=Settings(data_dir=data,settings_path=data/'settings.toml',port=3004);db=Database(data/'platform.sqlite3');db.migrate();lib=SQLiteLibrary(db)
    if not lib.campaigns():
        camp=lib.create_campaign('Voice workspace browser check');assets=VoiceAssets(lib,data);voices=VoiceStore(lib,assets);conversations=WorkspaceStore(lib,voices,settings)
        for index,name in enumerate(['Gundren','Sildar','Innkeeper']):
            char=lib.create(camp['id'],name,'gundren' if index==0 else 'blank')
            if index:
                values={k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=char['version'],draft_profile=f'You are {name}, a helpful NPC in Phandalin. Answer briefly in one or two sentences. Only know this conversation. The GM resolves your intentions.')
                char=lib.save(char['id'],values,publish=True)
            paths=[ROOT.parent/'gundren-qwen-voice-npc/voices/gundren.wav',ROOT/'work/voice-references/Microsoft-Hazel-Desktop.wav',ROOT/'work/voice-references/Microsoft-Zira-Desktop.wav']
            asset=assets.upload(camp['id'],paths[index].read_bytes(),name+'.wav');preset=voices.create(camp['id'],name+' voice',asset['id'],VoiceSettings().model_dump(mode='json'));voices.assign(char['id'],preset['id'],char['version'])
            conversations.create(char['id'],name+' tavern scene')
    app=create_app(settings)
    app.router.routes[:]=[route for route in app.router.routes if getattr(route,'path',None)!='/']
    @app.get('/')
    def page():return HTMLResponse((settings.frontend_dir/'index.html').read_text(encoding='utf-8').replace('</head>','<script src="/test-fixtures/microphone.js"></script></head>'))
    @app.get('/test-fixtures/microphone.js')
    def fixture():return FileResponse(Path(__file__).parent/'browser_fixtures/microphone.js',media_type='text/javascript')
    @app.get('/test-fixtures/gm.wav')
    def speech():return FileResponse(ROOT/'work/voice-references/gm-turn.wav',media_type='audio/wav')
    uvicorn.run(app,host='127.0.0.1',port=3004)

if __name__=='__main__':main()
