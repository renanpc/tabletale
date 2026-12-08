from typing import Annotated,Literal
from uuid import UUID
from pydantic import Field
from .conversation_models import Command


class RecorderHandoff(Command):
    recorder_client_id:UUID
    expected_etag:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
    reason:Annotated[str,Field(min_length=1,max_length=2000)]
    confirm:Literal[True]
