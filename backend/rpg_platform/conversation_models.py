from typing import Annotated,Literal
from uuid import UUID
from pydantic import Field,model_validator
from .library_models import Input, Version
from .table_models import AttributionSelection

class ConversationCreate(Input):
    title: Annotated[str, Field(min_length=1, max_length=160)]

class ConversationEdit(ConversationCreate):
    expected_version: Version
    archived: bool = False

class Activate(Input):
    client_id: UUID
    command_id: UUID
    selection_sequence: Annotated[int, Field(ge=1, le=9007199254740991)]
    character_id: UUID
    conversation_id: UUID

class Scope(Input):
    client_id: UUID

class Deactivate(Scope):
    draft: Annotated[str, Field(max_length=8000)] | None = None

class ConversationDelete(Input):
    expected_version:Annotated[int,Field(ge=1)]
    identity_policy:Literal['keep','retcon']|None=None
    expected_identity_etag:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]|None=None


class DeliveryInput(Input):
    audible:bool=True
    listening_npc_ids:Annotated[list[UUID],Field(max_length=20)]=[]
    introduction_subject:AttributionSelection|None=None

    def delivery(self):
        from .table_models import selection_values
        if self.audible and not self.listening_npc_ids and self.introduction_subject is None:return None
        return {'audible':self.audible,'listeners':sorted({str(value) for value in self.listening_npc_ids}),'introduction_subject':selection_values(self.introduction_subject)}


class SubmitTurn(Scope,DeliveryInput):
    command_id: UUID
    text: Annotated[str, Field(min_length=1, max_length=8000)]
    attribution: AttributionSelection | None = None
    close_now:bool=True

class Draft(Scope):
    text: Annotated[str, Field(max_length=8000)]

class Playback(Scope):
    chunk_id: UUID
    seconds: Annotated[float, Field(ge=0, le=90)]
    complete: bool = False

class Command(Scope):
    command_id: UUID


class SourceWords(Input):
    recording_id:UUID
    analysis_id:UUID
    word_ids:Annotated[list[Annotated[int,Field(ge=0,le=1999)]],Field(min_length=1,max_length=2000)]
    review_confirmed:bool
    automatic:bool=Field(default=False,exclude_if=lambda value:value is False)
    capture_confirmed:bool=Field(default=False,exclude_if=lambda value:value is False)
    recovery_event_id:UUID|None=None
    frame_review_event_id:UUID|None=None

    @model_validator(mode='after')
    def ordered_words(self):
        if self.automatic and self.capture_confirmed:raise ValueError('Use one source confirmation method.')
        if not self.review_confirmed and not self.automatic and not self.capture_confirmed:raise ValueError('Review the source words or use a qualified captured speaker choice.')
        if self.word_ids!=list(range(self.word_ids[0],self.word_ids[-1]+1)):raise ValueError('Each contribution owns one contiguous source-word span.')
        return self


class GroupMember(DeliveryInput):
    id:UUID
    text:Annotated[str,Field(min_length=1,max_length=8000)]
    attribution:AttributionSelection|None=None
    role:Literal['gm_narration','out_of_character']|None=None
    source:SourceWords|None=None

    @model_validator(mode='after')
    def valid_member(self):
        if not self.text.strip():raise ValueError('Enter the complete contribution.')
        if self.role and self.attribution:raise ValueError('Set the role in the attribution selection when a participant is selected.')
        return self


class SubmitGroup(Command):
    members:Annotated[list[GroupMember],Field(min_length=1,max_length=32)]
    close_now:bool=True

    @model_validator(mode='after')
    def bounded_group(self):
        if len({m.id for m in self.members})!=len(self.members):raise ValueError('Each contribution requires a distinct stable ID.')
        if sum(len(m.text)+1 for m in self.members)>8000:raise ValueError('A group may contain at most 8000 characters.')
        return self


class CorrectGroup(SubmitGroup):
    expected_attempt:Annotated[int,Field(ge=1)]
    expected_group_revision:Annotated[int,Field(ge=1)]
    reason:Annotated[str,Field(min_length=1,max_length=2000)]
    later_turns:Literal['keep_heard','invalidate_replies']='keep_heard'
    confirm_retcon:Literal[True]


class ReplaceOverlap(CorrectGroup):
    original_turn_id:UUID
    superseded_contribution_ids:Annotated[list[UUID],Field(min_length=1,max_length=32)]

    @model_validator(mode='after')
    def replacement_sources(self):
        if len(set(self.superseded_contribution_ids))!=len(self.superseded_contribution_ids):raise ValueError('Select each original contribution once.')
        if any(not m.source for m in self.members):raise ValueError('Linked repetition requires reviewed recording words for every replacement contribution.')
        return self

class Retry(Command):
    expected_attempt: Annotated[int, Field(ge=1)]

from .model_providers.settings import ExpectedSelection

class RetryCurrentModel(Retry):
    expected_selection:ExpectedSelection

class ApplyModel(Command):
    selection_sequence:Annotated[int,Field(ge=1,le=9007199254740991)]
    expected_selection:ExpectedSelection

class AcceptRecording(Command,DeliveryInput):
    text: Annotated[str, Field(min_length=1,max_length=8000)]
    attribution: AttributionSelection | None = None
    use_speaker_suggestion: bool = False
    expected_speaker_version: Annotated[int,Field(ge=1)] | None = None
    close_now:bool=True


class AudioFrameClock(Input):
    stream_id:UUID
    sample_rate:Annotated[int,Field(ge=8000,le=96000)]
    start_frame:Annotated[int,Field(ge=0,le=9007199254740991)]
    end_frame:Annotated[int,Field(ge=1,le=9007199254740991)]
    interrupted:bool=False

    @model_validator(mode='after')
    def interval(self):
        if not 0<self.end_frame-self.start_frame<=self.sample_rate*60:raise ValueError('Frame clock must describe at most 60 seconds of original PCM.')
        return self


class CaptureRepair(Input):
    recording_id:UUID
    reason:Annotated[str,Field(min_length=1,max_length=300)]
    confirm:Literal[True]


class ReplaceCapture(SubmitGroup):
    original_recording_id:UUID
    expected_etag:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
    reason:Annotated[str,Field(min_length=1,max_length=2000)]
    confirm:Literal[True]
    supersedes_reservation_id:UUID|None=None

    @model_validator(mode='after')
    def one_complete_repetition(self):
        if any(not m.source for m in self.members) or len({m.source.recording_id for m in self.members})!=1:raise ValueError('Review every word from one complete replacement recording; typed additions are not part of whole-capture recovery.')
        return self


class RecognitionModes(Input):
    single:bool=True
    multiple:bool=True


class CaptureMetadata(Input):
    table_session_id: UUID
    sequence: Annotated[int,Field(ge=1,le=9007199254740991)]
    source: Annotated[str,Field(pattern='^(automatic|manual|ptt|upload)$')]
    playback_active: bool = False
    playback_chunk_id: UUID | None = None
    playback_seconds: Annotated[float,Field(ge=0,le=90)] | None = None
    multi_speaker:bool=False
    detect_speakers:bool=False
    recognition_modes:RecognitionModes|None=Field(default=None,exclude_if=lambda value:value is None)
    manual_speaker:AttributionSelection|None=Field(default=None,exclude_if=lambda value:value is None)
    manual_role:Literal['gm_narration']|None=Field(default=None,exclude_if=lambda value:value is None)
    chain_id:UUID|None=None
    previous_sequence:Annotated[int,Field(ge=1,le=9007199254740991)]|None=None
    frame_clock:AudioFrameClock|None=None
    repair:CaptureRepair|None=None

    @model_validator(mode='after')
    def predecessor(self):
        if self.manual_speaker and self.manual_role:raise ValueError('Choose a player or GM for the recording.')
        if self.manual_speaker and (not self.manual_speaker.casting_id or self.manual_speaker.table_session_id!=self.table_session_id):raise ValueError('Choose a current player from this campaign.')
        if self.previous_sequence is not None and (self.chain_id is None or self.previous_sequence>=self.sequence):raise ValueError('A capture predecessor requires its chain and an earlier sequence.')
        return self


class RecoverSource(Command):
    action:Literal['gap_acknowledged','late_as_current','legacy_order_confirmed']
    expected_etag:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
    reason:Annotated[str,Field(min_length=1,max_length=2000)]
    confirm:Literal[True]

class ApplyDraft(Scope):
    expected_character_version: Version


class CorrectInput(Command):
    expected_attempt: Annotated[int,Field(ge=1)]
    expected_attribution_version: Annotated[int,Field(ge=1)]
    attribution: AttributionSelection | None = None
    corrected_text: Annotated[str,Field(min_length=1,max_length=8000)] | None = None
    reason: Annotated[str,Field(min_length=1,max_length=2000)]
    later_turns: Literal['keep_heard','invalidate_replies'] = 'keep_heard'
    confirm_retcon: Literal[True]
