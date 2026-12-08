"""Version-one domain contracts. No persistence or inference implementation here."""
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def new_id() -> UUID:
    return uuid4()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EngineState(StrEnum):
    unavailable = "unavailable"
    loading = "loading"
    ready = "ready"
    failed = "failed"


class EngineStatus(Contract):
    name: str
    state: EngineState
    detail: str
    checked_at: datetime = Field(default_factory=utc_now)


class JobState(StrEnum):
    queued = "queued"
    running = "running"
    obsolete = "obsolete"
    completed = "completed"
    failed = "failed"


class Character(Contract):
    id: UUID = Field(default_factory=new_id)
    campaign_id: UUID
    name: Annotated[str, Field(min_length=1, max_length=120)]
    profile_revision_id: UUID
    voice_revision_id: UUID | None = None
    archived: bool = False


class ProfileRevision(Contract):
    id: UUID = Field(default_factory=new_id)
    character_id: UUID
    revision: Annotated[int, Field(ge=1)]
    text: Annotated[str, Field(min_length=1, max_length=16000)]
    created_at: datetime = Field(default_factory=utc_now)


class VoiceRevision(Contract):
    id: UUID = Field(default_factory=new_id)
    reference_asset_id: UUID
    engine: Literal["chatterbox-turbo"] = "chatterbox-turbo"
    gain: Annotated[float, Field(ge=0, le=2)] = 1
    playback_speed: Annotated[float, Field(ge=0.5, le=2)] = 1


class Conversation(Contract):
    id: UUID = Field(default_factory=new_id)
    character_id: UUID
    title: Annotated[str, Field(min_length=1, max_length=160)]
    created_at: datetime = Field(default_factory=utc_now)


class TurnContext(Contract):
    character_id: UUID
    conversation_id: UUID
    activation_id: UUID
    turn_id: UUID = Field(default_factory=new_id)
    profile_revision_id: UUID
    voice_revision_id: UUID


class AudioChunk(Contract):
    id: UUID = Field(default_factory=new_id)
    context: TurnContext
    sequence: Annotated[int, Field(ge=0)]
    text: str
    asset_id: UUID
    duration_seconds: Annotated[float, Field(gt=0)]


class EventEnvelope(Contract):
    protocol_version: Literal[1] = 1
    context: TurnContext
    sequence: Annotated[int, Field(ge=0)]
    kind: Literal["status", "text.delta", "audio.chunk", "turn.complete", "turn.error"]
    text: str | None = None
    audio: AudioChunk | None = None

    @model_validator(mode="after")
    def validate_audio_scope(self):
        if self.kind == "audio.chunk" and (self.audio is None or self.audio.context != self.context):
            raise ValueError("Audio must carry the same immutable turn context as its envelope.")
        if self.kind != "audio.chunk" and self.audio is not None:
            raise ValueError("Audio payload is only allowed on audio.chunk events.")
        return self


class Job(Contract):
    id: UUID = Field(default_factory=new_id)
    context: TurnContext
    kind: Literal["transcribe", "generate", "synthesize"]
    state: JobState = JobState.queued


CONTRACTS = (Character, ProfileRevision, VoiceRevision, Conversation, TurnContext, AudioChunk, EventEnvelope, Job, EngineStatus)

