from typing import Annotated,Literal
from uuid import UUID
from pydantic import Field
from .library_models import Input


class ConfirmEnrollment(Input):
    sample_ids:Annotated[list[UUID],Field(min_length=3,max_length=20)]
    expected_profile_version:Annotated[int,Field(ge=0)] = 0
    confirm_speaker:Literal[True]


class DeleteProfile(Input):
    expected_version:Annotated[int,Field(ge=0)]
    confirm_delete:Literal[True]


class DeleteEnrollmentDraft(Input):
    sample_ids:Annotated[list[UUID],Field(min_length=1,max_length=20)]
    confirm_delete:Literal[True]


class CalibrationRequest(Input):
    probe_ids:Annotated[list[UUID],Field(min_length=6,max_length=2000)]


class IdentificationRequest(Input):
    probe_id:UUID
    allow_anonymous:bool=True


class SpeakerModelSelection(Input):
    model:Literal['resnet34','campp','ecapa']
    expected_model_id:Annotated[str,Field(min_length=1,max_length=512)]
