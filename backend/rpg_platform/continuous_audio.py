"""Publish stable PCM prefixes with right context, without dropping the tail."""
import numpy as np


class StableAudioPrefix:
    def __init__(self,guard_samples=7680,blend_samples=240):
        self.guard_samples=guard_samples
        self.blend_samples=blend_samples
        self.emitted=0
        self.previous=None
        self.closed=False

    def take(self,prefix,*,final=False):
        prefix=np.asarray(prefix,dtype=np.float32)
        if self.closed or prefix.ndim!=1 or not np.isfinite(prefix).all() or len(prefix)<self.emitted:
            raise ValueError('Invalid continuous audio prefix.')
        end=len(prefix) if final else max(0,len(prefix)-self.guard_samples)
        start=self.emitted
        result=prefix[start:end].copy() if end>start else np.empty(0,dtype=np.float32)
        # Blend predictions of the same sample positions. This never repeats,
        # removes or stretches samples, unlike crossfading adjacent chunks.
        if len(result) and self.previous is not None:
            count=min(self.blend_samples,len(result),len(self.previous)-start)
            if count>0:
                weight=np.linspace(0,1,count,dtype=np.float32)
                result[:count]=self.previous[start:start+count]*(1-weight)+result[:count]*weight
        self.previous=prefix
        if len(result):self.emitted=end
        self.closed=final
        return result
