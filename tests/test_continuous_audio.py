import numpy as np
import pytest
from rpg_platform.continuous_audio import StableAudioPrefix


@pytest.mark.parametrize('size',[1,3,8,24,64,96,101,192])
def test_stable_prefix_preserves_every_sample_and_final_tail(size):
    samples=np.sin(np.arange(size)*.37).astype(np.float32)
    stream=StableAudioPrefix(guard_samples=8,blend_samples=3);pieces=[]
    for end in range(12,size+1,12):pieces.append(stream.take(samples[:end]))
    pieces.append(stream.take(samples,final=True))
    actual=np.concatenate(pieces)
    np.testing.assert_allclose(actual,samples,atol=1e-7)
    assert stream.closed and len(actual)==size


def test_uncertain_decoder_edge_is_withheld_until_future_context():
    stream=StableAudioPrefix(guard_samples=8,blend_samples=0)
    first=np.r_[np.ones(8),np.zeros(8)].astype(np.float32)
    np.testing.assert_array_equal(stream.take(first),np.ones(8))
    # A later decode corrects the former edge. None of that provisional
    # silence was published, and the final eight samples are flushed.
    second=np.ones(24,dtype=np.float32)
    np.testing.assert_array_equal(stream.take(second),np.ones(8))
    np.testing.assert_array_equal(stream.take(second,final=True),np.ones(8))


def test_blending_uses_same_positions_without_shortening_audio():
    stream=StableAudioPrefix(guard_samples=4,blend_samples=2)
    a=stream.take(np.arange(8,dtype=np.float32))
    b=stream.take(np.arange(12,dtype=np.float32)+1)
    c=stream.take(np.arange(12,dtype=np.float32)+1,final=True)
    assert len(a)+len(b)+len(c)==12
    np.testing.assert_allclose(b[:2],[4,6])


@pytest.mark.parametrize('bad',[np.array([np.nan]),np.zeros((2,2))])
def test_invalid_prefix_cannot_be_published(bad):
    with pytest.raises(ValueError):StableAudioPrefix().take(bad)


def test_ended_stream_cannot_publish_again():
    stream=StableAudioPrefix();stream.take(np.ones(4),final=True)
    with pytest.raises(ValueError):stream.take(np.ones(8))
