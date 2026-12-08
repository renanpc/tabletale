"""Readiness follows the selected frozen model; catalogue caches stay separate."""
import asyncio
from dataclasses import asdict
import json
from time import monotonic
from ..domain import EngineStatus
from ..library import LibraryError
from .contracts import ProviderError


class SelectedModelProbe:
    def __init__(self,models,engine):self.models,self.engine=models,engine

    def fingerprint(self):
        config=self.models.readiness_config();selection=config.get('model_selection');version=None
        if selection:
            with self.models.library.db.connect() as db:version=self.models.connection_row(db,selection['connection_id'])['version']
        return json.dumps([config.get('model'),selection,version],sort_keys=True)

    async def check(self):
        try:
            config=self.models.readiness_config()
            if config.get('model_selection'):self.models.check_frozen(config['model_selection'])
            if hasattr(self.engine,'check'):await self.engine.check(config)
            return EngineStatus(name='language_model',state='ready',detail=f"Selected model: {config['model']}")
        except (LibraryError,ProviderError) as exc:return EngineStatus(name='language_model',state='unavailable',detail=str(exc))
        except Exception:return EngineStatus(name='language_model',state='failed',detail='Selected model readiness failed. Check its connection and retry.')


class CatalogueCache:
    def __init__(self,models,engine):self.models,self.engine=models,engine;self.cache={};self.running={}

    async def get(self,cid,refresh=False):
        with self.models.library.db.connect() as db:row=self.models.connection_row(db,cid)
        key=(cid,row['version']);cached=self.cache.get(key)
        if not refresh and cached and monotonic()-cached[0]<120:return cached[1]|{'cached':True}
        if key not in self.running:self.running[key]=asyncio.create_task(self._load(row))
        try:value=await asyncio.shield(self.running[key])
        finally:
            if key in self.running and self.running[key].done():self.running.pop(key)
        self.cache[key]=(monotonic(),value)
        if len(self.cache)>64:self.cache.pop(next(iter(self.cache)))
        return value|{'cached':False}

    async def _load(self,row):
        selection={'connection_id':row['id'],'connection_revision_id':row['active_revision_id'],'provider':row['provider'],'mode':row['mode'],'endpoint':row['endpoint'],'model':'catalogue','options':{}}
        try:
            self.models.check_frozen(selection)
            if not hasattr(self.engine,'discover_models'):raise ProviderError('unsupported_provider','Model discovery is unavailable for this language engine.')
            catalogue=await self.engine.discover_models({'model':'catalogue','model_selection':selection})
            return {'state':'ready','models':[asdict(m) for m in catalogue.models],'detail':'Discovery only; no model was loaded or asked to generate text.'}
        except (LibraryError,ProviderError) as exc:return {'state':'unavailable','models':[],'detail':str(exc),'code':getattr(exc,'code','connection_unavailable'),'retry_after_seconds':getattr(exc,'retry_after',None)}

    async def close(self):
        for task in self.running.values():task.cancel()
        await asyncio.gather(*self.running.values(),return_exceptions=True)
