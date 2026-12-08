from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .library_models import Input, Version

class Pronunciation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    written: Annotated[str, Field(min_length=1, max_length=60)]
    spoken: Annotated[str, Field(min_length=1, max_length=100)]

    @field_validator("written", "spoken")
    @classmethod
    def trim(cls, value):
        if not value.strip():
            raise ValueError("Pronunciation entries cannot be blank.")
        return value.strip()

class VoiceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    engine: Literal['chatterbox','kokoro','qwen3'] | None = Field(default=None,exclude_if=lambda value:value is None)
    reference_text: Annotated[str, Field(max_length=4000)] | None = Field(default=None,exclude_if=lambda value:value is None)
    reference_text_sha256: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')] | None = Field(default=None,exclude_if=lambda value:value is None)
    builtin_voice: Literal['pm_santa','pm_alex','pf_dora','am_michael','am_adam','af_heart'] | None = Field(default=None,exclude_if=lambda value:value is None)
    # Omit legacy defaults to preserve persisted command/snapshot hashes.
    portuguese_engine: Literal['chatterbox', 'kokoro'] = Field(default='chatterbox', exclude_if=lambda value: value == 'chatterbox')
    portuguese_voice: Literal['pm_santa', 'pm_alex', 'pf_dora'] = Field(default='pm_santa', exclude_if=lambda value: value == 'pm_santa')
    temperature: Annotated[float, Field(ge=0.05, le=1.5)] = 0.8
    top_p: Annotated[float, Field(ge=0.1, le=1)] = 0.95
    top_k: Annotated[int, Field(ge=1, le=5000)] = 1000
    repetition_penalty: Annotated[float, Field(ge=0.8, le=2)] = 1.2
    multilingual_repetition_penalty: Annotated[float, Field(ge=0.8, le=3)] = 2.0
    multilingual_exaggeration: Annotated[float, Field(ge=0, le=1)] = 0.5
    multilingual_cfg_weight: Annotated[float, Field(ge=0, le=1)] = 0.5
    volume: Annotated[float, Field(ge=0, le=1)] = 1
    playback_speed: Annotated[float, Field(ge=0.5, le=2)] = 1
    preview_text: Annotated[str, Field(min_length=1, max_length=400)] = "Aye, there is good work ahead. Can you hear me clearly?"
    pronunciations: tuple[Pronunciation, ...] = ()

    @field_validator("preview_text")
    @classmethod
    def meaningful_text(cls, value):
        if not value.strip(): raise ValueError("Enter a preview sentence.")
        return value.strip()

    @field_validator("pronunciations")
    @classmethod
    def unique_words(cls, values):
        if len(values) > 20 or len({v.written.casefold() for v in values}) != len(values):
            raise ValueError("Use at most 20 distinct pronunciation entries.")
        return values

class PresetCreate(Input):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    asset_id: UUID
    settings: VoiceSettings = Field(default_factory=VoiceSettings)

class PresetSave(PresetCreate):
    expected_version: Version
    confirm_shared: bool = False

class PresetCopy(Input):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    expected_version: Version

class VoiceAssignment(Input):
    preset_id: UUID | None
    expected_version: Version

class VoiceRestore(Input):
    expected_version: Version
    confirm_shared: bool = False

class TrimReference(Input):
    start_seconds: Annotated[float, Field(ge=0)]
    end_seconds: Annotated[float, Field(gt=0)]

class PreviewRequest(Input):
    expected_character_version: Version
    voice_revision_id: UUID
    text: Annotated[str, Field(min_length=1, max_length=400)] | None = None

class SimpleVoiceRequest(Input):
    expected_character_version: Version
    automatic_expression: bool | None = None
    expected_voice_revision_id: UUID | None = None
    source: Literal['builtin','recording']
    engine: Literal['chatterbox','kokoro','qwen3'] | None = None
    reference_text: Annotated[str, Field(max_length=4000)] | None = None
    builtin_voice: Literal['pm_santa','pm_alex','pf_dora','am_michael','am_adam','af_heart'] | None = None
    asset_id: UUID | None = None
    volume: Annotated[float, Field(ge=0,le=1)] = 1
    playback_speed: Annotated[float, Field(ge=.5,le=2)] = 1
    text: Annotated[str, Field(min_length=1,max_length=400)] | None = None

class ReferenceTranscriptRequest(Input):
    asset_id: UUID

class SpeechScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    client_id: UUID
    activation_id: UUID
    conversation_id: UUID
    turn_id: UUID
    attempt: Annotated[int, Field(ge=1)] = 1

class SpeechExpression(BaseModel):
    model_config = ConfigDict(extra='forbid',frozen=True)
    policy: Literal['npc-expression-v1'] = 'npc-expression-v1'
    tone: Literal['neutral','warm','curious','impatient','worried','whispered'] = 'neutral'
    source: Literal['automatic','preview'] = 'automatic'

class SpeechSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    job_id: UUID
    character_id: UUID
    preset_id: UUID | None
    voice_revision_id: UUID | None
    asset_id: UUID | None
    reference_sha256: str | None
    reference_path: str | None
    text: str
    spoken_text: str
    settings: VoiceSettings
    language: Literal['en', 'pt-BR'] = 'en'
    context: SpeechScope | None = None
    expression: SpeechExpression | None = Field(default=None,exclude_if=lambda value:value is None)

