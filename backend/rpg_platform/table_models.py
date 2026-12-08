"""Private GM inputs; NPC context is constructed by TableStore, never the client."""
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field,model_validator
from .library_models import Input, Version, Name

InputRole = Literal['player_character', 'gm_narration', 'out_of_character']


class PlayerCreate(Input):
    label: Name


class PlayerEdit(PlayerCreate):
    expected_version: Version
    archived: bool = False


class PCCreate(Input):
    name: Name
    notes: Annotated[str, Field(max_length=8000)] = ''


class PCEdit(PCCreate):
    expected_version: Version
    archived: bool = False


class TableCreate(Input):
    title: Name


class TableEdit(TableCreate):
    expected_version: Version
    enabled: bool = False


class CastingCreate(Input):
    player_id: UUID
    player_character_id: UUID | None = None
    role: InputRole = 'player_character'


class CastingEdit(Input):
    expected_version: Version
    player_character_id: UUID | None = None
    role: InputRole


class UnidentifiedWords(Input):
    analysis_id: UUID
    word_ids: Annotated[list[Annotated[int,Field(ge=0)]],Field(min_length=1,max_length=4096)]

    @model_validator(mode='after')
    def contiguous(self):
        if self.word_ids!=list(range(self.word_ids[0],self.word_ids[-1]+1)):raise ValueError('Keep unidentified source words contiguous and in order.')
        return self


class AttributionSelection(Input):
    table_session_id: UUID
    casting_id: UUID | None = None
    expected_casting_version: Version | None = None
    anonymous_id: UUID | None = None
    # Omit the new unused field in nested legacy commands as well as direct
    # selections, preserving their pre-existing idempotency request hashes.
    unidentified_id: UUID | None = Field(default=None,exclude_if=lambda value:value is None)
    unidentified_span_id: UUID | None = Field(default=None,exclude_if=lambda value:value is None)
    unidentified_source: UnidentifiedWords | None = Field(default=None,exclude_if=lambda value:value is None)
    role: InputRole | None = None

    @model_validator(mode='after')
    def one_participant(self):
        if self.unidentified_span_id and not self.unidentified_id:raise ValueError('An unidentified span requires its original recording.')
        if self.unidentified_source and not self.unidentified_span_id:raise ValueError('Reviewed unidentified words require their contribution identifier.')
        if sum(bool(value) for value in (self.casting_id,self.anonymous_id,self.unidentified_id))!=1:raise ValueError('Choose one casting, anonymous speaker or explicitly unidentified recording.')
        if bool(self.casting_id)!=(self.expected_casting_version is not None):raise ValueError('A casting requires its current version; an anonymous speaker does not.')
        return self


def selection_values(value):
    """Preserve pre-automatic request hashes by omitting new unused fields."""
    if value is None:return None
    result=value.model_dump(mode='json') if hasattr(value,'model_dump') else dict(value)
    if result.get('anonymous_id') is None:result.pop('anonymous_id',None)
    else:
        result.pop('casting_id',None);result.pop('expected_casting_version',None)
    if result.get('unidentified_id') is None:result.pop('unidentified_id',None)
    else:
        result.pop('casting_id',None);result.pop('expected_casting_version',None)
    return result


class AttributionPreview(Input):
    npc_id: UUID
    selection: AttributionSelection
