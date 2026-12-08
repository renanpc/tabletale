"""Completion validation and deterministic closure at the coordinator boundary."""
from contextlib import asynccontextmanager
from ..speaker_context import complete_utterance
from .contracts import ModelCompleted,ProviderError,TextDelta


@asynccontextmanager
async def closing_stream(iterator):
    try:yield iterator
    finally:
        close=getattr(iterator,'aclose',None)
        if close:await close()


async def completed_text(events,on_completed=None,*,structured=False):
    answer='';completion=None
    async with closing_stream(events):
        async for event in events:
            if completion is not None:raise ProviderError('invalid_response','The model sent data after completion. Retry the turn.')
            if isinstance(event,TextDelta):
                if not isinstance(event.text,str):raise ProviderError('invalid_response','The model returned invalid text.')
                answer+=event.text
                if len(answer)>12000:raise ProviderError('output_limit','Model reply exceeded the conversation limit.')
                if event.text:yield event.text
            elif isinstance(event,ModelCompleted):
                if event.finish_reason!='stop':raise ProviderError('incomplete','The model ended the reply early. Retry with a shorter request.',provider=event.provider)
                completion=event
            else:raise ProviderError('unsupported_output','The model returned unsupported output. Only spoken text is accepted.')
    if completion is None or not answer.strip() or not structured and not complete_utterance(answer):raise ProviderError('incomplete','The model returned an empty or incomplete reply. Retry the turn; incomplete text was not sent to speech.')
    if on_completed:on_completed(completion)


async def model_text_stream(engine,config,history,text,on_completed=None):
    """New engines require a terminal event; retain existing injected string engines.

    Legacy engines own their original completion validation. New provider adapters
    must use stream_events, never this compatibility path to bypass validation.
    """
    if hasattr(engine,'stream_events'):
        from ..voice_expression import automatic
        iterator=completed_text(engine.stream_events(config,history,text),on_completed,structured=automatic(config))
    else:iterator=engine.stream(config,history,text)
    async with closing_stream(iterator):
        async for delta in iterator:
            if not isinstance(delta,str):raise ProviderError('invalid_response','The language engine returned invalid text.')
            yield delta
