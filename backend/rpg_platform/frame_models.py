from typing import Annotated,Literal
from pydantic import Field
from .conversation_models import Command

class FrameReview(Command):
    expected_etag:Annotated[str,Field(pattern='^[a-f0-9]{64}$')]
    reason:Annotated[str,Field(min_length=1,max_length=2000)]
    confirm:Literal[True]
