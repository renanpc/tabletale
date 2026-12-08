from dataclasses import replace
from pathlib import Path
import os
from .config import ROOT
from .speaker_catalog import MODELS,VAD,model_identity,model_paths,segmentation_paths
from .speech import ProcessSpeechEngine


class ProcessSpeakerEngine(ProcessSpeechEngine):
    def __init__(self,settings,segmentation_variant='int8'):
        python=Path(os.getenv('RPG_ECAPA_PYTHON',str(ROOT/'.ecapa-venv/Scripts/python.exe'))) if settings.speaker_model=='ecapa' else settings.speaker_python
        super().__init__(replace(settings,speech_python=python,speech_timeout=settings.speaker_timeout))
        model,vad=model_paths(ROOT,settings.speaker_model)
        self.runtime_path=Path(__file__).with_name('speaker_runtime.py')
        self.runtime_args=['--root',str(settings.data_dir),'--model',str(model),'--model-hash',MODELS[settings.speaker_model]['sha256'],'--vad',str(vad),'--vad-hash',VAD['sha256'],'--identity',model_identity(settings.speaker_model),'--threads',str(settings.speaker_threads)]
        if settings.speaker_model=='ecapa':
            clustering,_=model_paths(ROOT,'resnet34')
            self.runtime_args+=['--backend','speechbrain','--diarization-model',str(clustering),'--diarization-model-hash',MODELS['resnet34']['sha256']]
        segmentation,sha=segmentation_paths(ROOT,segmentation_variant)
        self.runtime_args+=['--segmentation',str(segmentation),'--segmentation-hash',sha]
        self.detail='CPU speaker model is not loaded. Prepare it or run setup-speaker.ps1.'

    async def embed(self,path,min_voiced_seconds=1.5,*,start_sample=None,end_sample=None):
        async def progress(phase):pass
        command={'op':'embed','path':str(path),'min_voiced_seconds':min_voiced_seconds}
        if start_sample is not None or end_sample is not None:command.update(start_sample=start_sample,end_sample=end_sample)
        return await self._execute(command,progress)

    async def diarize(self,path):
        async def progress(phase):pass
        return await self._execute({'op':'diarize','path':str(path)},progress)

    async def short_references(self,path):
        async def progress(phase):pass
        return await self._execute({'op':'short_references','path':str(path),'min_voiced_seconds':3.},progress)
