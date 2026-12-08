"""Immutable provider-neutral requests, selections and text-only stream events."""
from dataclasses import dataclass
from typing import AsyncIterator,Protocol
from ..domain import EngineStatus


@dataclass(frozen=True,slots=True)
class NpcRequest:
    instructions:tuple[str,str]
    user_text:str
    language:str
    max_words:int
    max_sentences:int
    max_output_tokens:int
    temperature:float

    @property
    def system(self):return ''.join(self.instructions)


@dataclass(frozen=True,slots=True)
class ModelSelection:
    provider:str
    model:str
    endpoint:str
    connection_id:str|None=None
    connection_revision_id:str|None=None
    options:tuple[tuple[str,float|int],...]=()
    mode:str='local'


@dataclass(frozen=True,slots=True)
class ModelCapabilities:
    provider:str
    model:str
    api_mode:str
    temperature:bool=False
    system_directive:str=''
    enable_thinking:bool|None=None
    reasoning_effort:str|None=None
    thinking:bool|str|None=None
    context_tokens:int|None=None
    provenance:str='unknown'
    text_generation:bool=True


@dataclass(frozen=True,slots=True)
class ModelInfo:
    id:str
    loaded:bool|None
    provenance:str='unknown'
    usable:bool=True
    capabilities:tuple[str,...]=()
    context_tokens:int|None=None
    thinking_control:bool|str|None=None
    detail:str|None=None


@dataclass(frozen=True,slots=True)
class ModelCatalogue:
    provider:str
    models:tuple[ModelInfo,...]


@dataclass(frozen=True,slots=True)
class TextDelta:
    text:str


@dataclass(frozen=True,slots=True)
class ModelUsage:
    input_tokens:int|None=None
    output_tokens:int|None=None
    cached_input_tokens:int|None=None
    reasoning_tokens:int|None=None
    cache_creation_input_tokens:int|None=None


@dataclass(frozen=True,slots=True)
class NativeTimings:
    total_seconds:float|None=None
    load_seconds:float|None=None
    prompt_eval_seconds:float|None=None
    eval_seconds:float|None=None


@dataclass(frozen=True,slots=True)
class ModelCompleted:
    provider:str
    model:str
    finish_reason:str
    usage:ModelUsage|None=None
    request_id:str|None=None
    first_text_seconds:float|None=None
    total_seconds:float|None=None
    native_timings:NativeTimings|None=None
    model_digest:str|None=None
    provenance:str|None=None
    api_mode:str|None=None
    effective_options:tuple[tuple[str,str|int|float|bool],...]|None=None


ModelEvent=TextDelta|ModelCompleted


class ProviderError(RuntimeError):
    """Safe user-facing error; never retain raw provider body or request data."""
    def __init__(self,code,message,*,provider='model',status=None,retry_after=None,completion=None):
        super().__init__(message);self.code=code;self.provider=provider;self.status=status
        self.retry_after,self.completion=retry_after,completion


class ModelAdapter(Protocol):
    async def discover_models(self,selection:ModelSelection)->ModelCatalogue:...
    async def check(self,selection:ModelSelection)->EngineStatus:...
    def capabilities(self,selection:ModelSelection)->ModelCapabilities:...
    def stream(self,request:NpcRequest,selection:ModelSelection)->AsyncIterator[ModelEvent]:...
