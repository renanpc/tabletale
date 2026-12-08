from typing import Annotated,Literal
from pydantic import Field
from .library_models import Input
from .conversation_models import Command


class ReplySettings(Input):
    expected_version:Annotated[int,Field(ge=0)]
    mode:Literal['immediate','window','paused']
    close_ms:Annotated[int,Field(ge=0,le=2500)]=600


class ResolveInput(Command):
    expected_source_revision:Annotated[int,Field(ge=1)]
    action:Literal['dismissed','reopened']
    reason:Annotated[str,Field(min_length=1,max_length=2000)]
    confirm:Literal[True]
