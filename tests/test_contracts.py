from uuid import uuid4
import pytest
from pydantic import ValidationError
from rpg_platform.domain import AudioChunk, EventEnvelope, ProfileRevision, TurnContext, VoiceRevision


def context():
    return TurnContext(**{key: uuid4() for key in ("character_id", "conversation_id", "activation_id", "profile_revision_id", "voice_revision_id")})


def test_context_is_immutable_and_round_trips():
    ctx = context()
    assert TurnContext.model_validate_json(ctx.model_dump_json()) == ctx
    with pytest.raises(ValidationError):
        ctx.character_id = uuid4()


def test_audio_cannot_cross_turn_or_character_scope():
    ctx = context()
    chunk = AudioChunk(context=ctx, sequence=0, text="Aye.", asset_id=uuid4(), duration_seconds=1)
    event = EventEnvelope(context=ctx, sequence=0, kind="audio.chunk", audio=chunk)
    assert event.audio.context == ctx
    with pytest.raises(ValidationError, match="immutable turn context"):
        EventEnvelope(context=context(), sequence=0, kind="audio.chunk", audio=chunk)
    with pytest.raises(ValidationError):
        EventEnvelope(context=ctx, sequence=0, kind="audio.chunk")


def test_invalid_profiles_voice_settings_and_unknown_fields():
    with pytest.raises(ValidationError):
        ProfileRevision(character_id=uuid4(), revision=1, text="")
    with pytest.raises(ValidationError):
        VoiceRevision(reference_asset_id=uuid4(), gain=99)
    with pytest.raises(ValidationError):
        TurnContext(**context().model_dump(), unexpected="value")
