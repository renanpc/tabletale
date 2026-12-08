"""Short-lived cloud access evidence, bound to connection, credential and model.

No billing dashboards, browser cookies, admin credentials or implicit generation.
"""
import asyncio
import hashlib
import math
from threading import RLock
from time import monotonic
from ..library import LibraryError,timestamp
from .contracts import ProviderError
from .credentials import CredentialUnavailable


class CloudAvailability:
    def __init__(self,models):
        self.models=models;self.cache={};self.lock=RLock();self.requests={}

    def identity(self,choice):
        row=self.models.check_frozen(choice)
        if row['active_revision_id']!=choice['connection_revision_id']:raise LibraryError(409,'Connection changed. Reload before checking usage.')
        try:key=self.models.credentials.get(row)
        except CredentialUnavailable:raise LibraryError(503,'Cloud credential storage is unavailable. Check the key on the PC.') from None
        return (row['id'],row['active_revision_id'],hashlib.sha256((key or '').encode()).hexdigest())

    def put(self,identity,model,value,seconds):
        with self.lock:
            self.cache[(identity,model)]=(monotonic()+seconds,{**value,'checked_at':timestamp()})
            if len(self.cache)>256:
                for key in list(self.cache)[:64]:self.cache.pop(key,None)

    def cached(self,identity,model):
        with self.lock:
            item=self.cache.get((identity,model))
            if not item or item[0]<=monotonic():return None
            return {**item[1],'valid_for_seconds':max(0,item[0]-monotonic())}

    @staticmethod
    def unknown():
        return {'state':'unknown','can_select':False,'detail':'Usage is not verified. Approve a small access test before saving this cloud model.','source':'unverified','valid_for_seconds':0}

    def status(self,choice):
        if choice['mode']!='cloud':return {'state':'local','can_select':True,'detail':'Local model: no cloud usage required.','source':'local'}
        identity=self.identity(choice)
        return self.cached(identity,'*') or self.cached(identity,choice['model']) or self.unknown()

    def require(self,choice):
        value=self.status(choice)
        if not value['can_select']:raise LibraryError(409,value['detail'])

    def record_test(self,choice,error=None,identity=None):
        if choice['mode']!='cloud':return
        current=self.identity(choice)
        if identity is not None and current!=identity:return
        identity=current
        if error is not None:
            if error.code not in {'quota','authentication','permission','credentials_unavailable'}:return
            with self.lock:
                for key in list(self.cache):
                    if key[0]==identity:self.cache.pop(key,None)
            self.put(identity,'*',{'state':'exhausted' if error.code=='quota' else 'unavailable','can_select':False,'code':error.code,'detail':'No cloud usage available. Check billing or quota, then check access again.' if error.code=='quota' else str(error),'source':'provider_error'},60)
        else:
            # A completed test proves present access, not an amount of credits.
            # Do not let a test overwrite authoritative zero-balance evidence.
            value=self.cached(identity,'*')
            if value and value['source']=='balance' and not value['can_select']:return
            with self.lock:self.cache.pop((identity,'*'),None)
            self.put(identity,choice['model'],{'state':'available','can_select':True,'detail':'Access test passed. Remaining credit amount is not exposed by this check.','source':'generation_test'},300)

    async def check(self,state,choice):
        if choice['mode']!='cloud':return self.status(choice)
        identity=self.identity(choice)
        if choice['provider']!='ollama':return self.status(choice)
        cached=self.cached(identity,'*')
        if cached and cached['source']=='balance':return cached
        # Share concurrent checks across model IDs, campaigns and phone tabs.
        if identity not in self.requests:self.requests[identity]=asyncio.create_task(self._balance(state,choice,identity))
        task=self.requests[identity]
        try:return await asyncio.shield(task)
        finally:
            if task.done() and self.requests.get(identity) is task:self.requests.pop(identity,None)

    async def _balance(self,state,choice,identity):
        try:
            selection=state.coordinator.language.selection({'model':choice['model'],'model_selection':choice})
            adapter=state.coordinator.language.adapters['ollama']
            adapter=adapter.adapter(selection) if hasattr(adapter,'adapter') else adapter
            data=await adapter.metadata(selection,'/api/balance')
            included=data['included'];purchased=number(data['purchased']['balance_usd'])
            if 'balance_usd' in included:
                remaining=max(0,number(included['balance_usd']))+max(0,purchased)
                available=remaining>0;extra={'balance_usd':remaining}
            else:
                session=number(included['session']['remaining_percent']);weekly=number(included['weekly']['remaining_percent'])
                if not 0<=session<=100 or not 0<=weekly<=100:raise ValueError()
                available=purchased>0 or session>0 and weekly>0;extra={'session_remaining_percent':session,'weekly_remaining_percent':weekly,'purchased_balance_usd':max(0,purchased)}
            value={'state':'available' if available else 'exhausted','can_select':available,'source':'balance','detail':'Usage available. Balance checked with the provider; later requests may consume it.' if available else 'No cloud usage available. Add credits or wait for your plan to reset, then check usage again.',**extra}
        except ProviderError as exc:
            value={'state':'exhausted' if exc.code=='quota' else 'unavailable','can_select':False,'source':'balance','detail':str(exc),'code':exc.code,'retry_after_seconds':exc.retry_after}
        except (ValueError,TypeError,KeyError,AttributeError):
            value={'state':'unknown','can_select':False,'source':'balance','detail':'The provider did not return a usable balance. Usage remains unverified.'}
        # Never turn a network/schema failure into a permission to select.
        self.put(identity,'*',value,60)
        return self.cached(identity,'*')

    async def close(self):
        for task in self.requests.values():task.cancel()
        await asyncio.gather(*self.requests.values(),return_exceptions=True)
        self.requests.clear()


def number(value):
    if type(value) not in {int,float} or not math.isfinite(value) or abs(value)>1e15:raise ValueError()
    return value
