"""Bounded local overlap recovery process using the owned-worker protocol."""
from dataclasses import replace
from pathlib import Path
from .config import ROOT
from .speech import ProcessSpeechEngine

class SeparationEngine(ProcessSpeechEngine):
    def __init__(self,settings,model_dir=None):
        super().__init__(replace(settings,speech_timeout=120))
        self.python=ROOT/'.separation-venv/Scripts/python.exe'
        self.model=Path(model_dir) if model_dir else ROOT/'models/sepformer-whamr16k'

    def runtime_for(self,command):
        return 'separation',self.python,Path(__file__).with_name('separation_runtime.py'),['--root',str(self.settings.data_dir),'--model',str(self.model)]

    async def separate(self,path,start_sample,end_sample,group_id):
        if not self.python.is_file() or not (self.model/'verified.json').is_file():raise RuntimeError('Local overlap recovery is not installed. Run setup-separation.ps1, or review the saved overlap manually.')
        async def progress(phase):pass
        return await self._execute({'op':'separate','path':str(path),'start_sample':start_sample,'end_sample':end_sample,'group_id':group_id},progress)
