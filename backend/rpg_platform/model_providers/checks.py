"""Metadata checks and explicitly authorized, campaign-independent test replies."""
from dataclasses import asdict
from typing import Annotated,Literal
from pydantic import Field
from ..library import LibraryError
from ..library_models import Input
from .contracts import NpcRequest,ProviderError
from .streams import closing_stream,completed_text


class ConnectionCheck(Input):
    expected_version:Annotated[int,Field(ge=1)]
    model:Annotated[str,Field(min_length=1,max_length=200)]|None=None


class TestReply(ConnectionCheck):
    allow_billable:bool=False
    language:Literal['en','pt-BR']='pt-BR'
    sample:Literal['connection','roleplay']='connection'


def checked_selection(state,cid,body):
    if not hasattr(state.coordinator.language,'selection') or not hasattr(state.coordinator.language,'adapters'):raise ProviderError('unsupported_provider','Model configuration checks are unavailable for this language engine.')
    with state.db.connect() as db:row=state.models.connection_row(db,cid)
    state.models.cas(row,body.expected_version)
    snapshot={'connection_id':cid,'connection_revision_id':row['active_revision_id'],'provider':row['provider'],'mode':row['mode'],'endpoint':row['endpoint'],'model':body.model.strip() if body.model else 'catalogue','options':{}}
    return state.coordinator.language.selection({'model':snapshot['model'],'model_selection':snapshot})


def failure(exc):
    return {'state':'unavailable','code':exc.code,'detail':str(exc),'retry_after_seconds':exc.retry_after,
            'result':asdict(exc.completion) if exc.completion else None}


async def check_connection(state,cid,body):
    try:
        choice=checked_selection(state,cid,body);engine=state.coordinator.language;adapter=engine.adapters[choice.provider]
        if body.model:
            status=await adapter.check(choice)
            if status.state!='ready':raise ProviderError('unavailable',status.detail,provider=choice.provider)
        else:await adapter.discover_models(choice)
        return {'state':'ready','detail':'Metadata available. No campaign content was sent; this does not verify paid generation access.',
                'generation_verified':False,'authentication_verified':choice.mode=='cloud' and choice.provider!='ollama'}
    except ProviderError as exc:return failure(exc)


async def test_reply(state,cid,body):
    # Validate acknowledgement before resolving credentials or any network I/O.
    if not body.model or not body.model.strip():raise LibraryError(422,'Choose an exact model ID for Test reply.')
    if not body.allow_billable:
        with state.db.connect() as db:row=state.models.connection_row(db,cid)
        if row['mode']=='cloud':raise LibraryError(422,'Test reply can incur API charges. Explicitly acknowledge this test request first.')
    completion=None
    def completed(value):
        nonlocal completion
        completion=value
    try:
        choice=checked_selection(state,cid,body)
        evidence_choice={'connection_id':choice.connection_id,'connection_revision_id':choice.connection_revision_id,'provider':choice.provider,'mode':choice.mode,'endpoint':choice.endpoint,'model':choice.model}
        evidence_identity=state.models.availability.identity(evidence_choice) if choice.mode=='cloud' else None
        request=NpcRequest(('You are a neutral connection test. Reply with one short complete sentence. ',
                            'Use Brazilian Portuguese.' if body.language=='pt-BR' else 'Use English.'),
                           'Diga que a conexão está funcionando.' if body.language=='pt-BR' else 'Say that the connection is working.',body.language,24,1,512,.5)
        if body.sample=='roleplay':
            request=NpcRequest(('You are a fictional quartermaster in a neutral roleplay benchmark, unrelated to any saved campaign. ',
                                'Use Brazilian Portuguese. Answer both questions in at most two complete spoken sentences and 55 words, ending with a natural question.' if body.language=='pt-BR' else 'Use English. Answer both questions in at most two complete spoken sentences and 55 words, ending with a natural question.'),
                               'Quanto paga para escoltar a carroça e para onde ela vai?' if body.language=='pt-BR' else 'What do you pay to escort the wagon, and where does it go?',body.language,55,2,512,.5)
        events=state.coordinator.language.adapters[choice.provider].stream(request,choice)
        async with closing_stream(completed_text(events,completed)) as iterator:text=''.join([part async for part in iterator])
        if choice.mode=='cloud':
            state.models.availability.record_test(evidence_choice,identity=evidence_identity)
        return {'state':'ready','text':text,'result':asdict(completion),'sample':body.sample,'detail':'Neutral test only. No campaign, character, history or audio was used.'}
    except ProviderError as exc:return failure(exc)
