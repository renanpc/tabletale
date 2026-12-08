from typing import Annotated,Literal
from uuid import UUID
from pydantic import Field,model_validator
from .library_models import Input,Version
from .table_models import AttributionSelection


class IdentityCommand(Input):
    command_id:UUID
    reason:Annotated[str,Field(min_length=1,max_length=2000)]


class PriorAcquaintance(IdentityCommand):
    selection:AttributionSelection
    name:Annotated[str,Field(min_length=1,max_length=120)]
    position:Annotated[int,Field(ge=0,le=1000000)]


class RetconIdentity(IdentityCommand):
    replacement:Annotated[str,Field(min_length=1,max_length=120)]|None=None


class PerceptionChange(IdentityCommand):
    selection:AttributionSelection
    expected_version:Annotated[int,Field(ge=0)]
    mode:Literal['separate','recognize']
    description:Annotated[str,Field(max_length=1000)]=''


class ApproveIntroduction(IdentityCommand):
    selection:AttributionSelection


class ContactRelationship(Input):
    action:Literal['link','unlink']
    source_contact_id:UUID
    target_contact_id:UUID
    position:Annotated[int,Field(ge=0,le=1000000)]
    link_event_id:UUID|None=None

    @model_validator(mode='after')
    def split_has_source(self):
        if (self.action=='unlink')!=(self.link_event_id is not None):raise ValueError('A split requires its original link event; a merge has no link event.')
        return self


class ApplyContactRelationship(ContactRelationship,IdentityCommand):
    expected_etag:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
    confirm:Literal[True]
