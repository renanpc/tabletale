from pathlib import Path
from .speech import ProcessSpeechEngine
from .model_providers.router import LanguageModelRouter

class LocalTranscriber(ProcessSpeechEngine):
    def __init__(self,settings):
        super().__init__(settings)
        self.runtime_path=Path(__file__).with_name("transcription_runtime.py")
        self.runtime_args=["--root",str(settings.data_dir),"--model",settings.transcription_model,"--device",settings.transcription_device]
        self.detail="Local Whisper is not loaded; it loads on the first recording."

    async def prepare(self,language='en'):
        result=await super().prepare(language);self.detail=f'Local Whisper is prepared ({language}, {self.settings.transcription_device}).';return result

    async def transcribe(self,path,language='en'):
        async def progress(phase): pass
        result=await self._execute({"op":"transcribe","path":str(path),"language":language},progress)
        self.detail=f'Local Whisper is ready ({language}, {self.settings.transcription_device}).'
        return result["text"]

    async def transcribe_detailed(self,path,language='en'):
        async def progress(phase):pass
        result=await self._execute({'op':'transcribe','path':str(path),'language':language,'word_timestamps':True},progress)
        self.detail=f'Local Whisper is ready with word timestamps ({language}, {self.settings.transcription_device}).'
        return result

    async def transcribe_reference(self,path,language,sha256):
        async def progress(phase):pass
        result=await self._execute({'op':'transcribe_reference','path':str(path),'language':language,'sha256':sha256},progress)
        return result['text']

class LocalLanguageModel(LanguageModelRouter):
    """Compatibility name for the original validated LM Studio text interface."""
