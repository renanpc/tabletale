from types import SimpleNamespace
import pytest
from rpg_platform.qwen_english import EnglishDecodeCache,fits_english_cache,codec_chunk_size


@pytest.mark.parametrize('language,prefill,budget,fits',[
    ('en',300,1080,True),('en',967,1080,True),('en',968,1080,False),
    ('en',1400,1080,False),('pt-BR',300,1080,False),('pt-BR',967,1080,False),
    ('en',300,1800,False),('en',0,1080,False),
])
def test_english_capacity_preserves_the_full_generation_budget(language,prefill,budget,fits):
    assert fits_english_cache(language,prefill,budget) is fits


def test_portuguese_and_large_english_requests_keep_original_graph_without_allocating():
    def forbidden(model):raise AssertionError('No extra graph should be allocated.')
    model=SimpleNamespace(talker_graph=object());cache=EnglishDecodeCache(forbidden)
    assert cache.select(model,'pt-BR',300) is model.talker_graph
    assert cache.select(model,'en',968) is model.talker_graph


def test_one_graph_is_reused_across_english_voices_and_original_is_retained():
    builds=[]
    def builder(model):builds.append(model);return object()
    model=SimpleNamespace(talker_graph=object());cache=EnglishDecodeCache(builder)
    graph=cache.prepare(model)
    assert cache.select(model,'en',300) is graph
    assert cache.select(model,'en',650) is graph
    assert cache.select(model,'pt-BR',300) is model.talker_graph
    assert builds==[model]


def test_model_recovery_releases_cached_model_and_builds_for_the_new_owner():
    cache=EnglishDecodeCache(lambda model:object());one=SimpleNamespace(talker_graph=object());two=SimpleNamespace(talker_graph=object())
    old=cache.prepare(one);cache.reset();assert cache.graph is None and cache.owner is None
    assert cache.prepare(two) is not old and cache.owner is two


def test_failed_build_does_not_publish_a_partial_graph():
    def broken(model):raise RuntimeError('capture failed')
    cache=EnglishDecodeCache(broken)
    with pytest.raises(RuntimeError):cache.prepare(object())
    assert cache.owner is None and cache.graph is None


def test_english_cadence_reduces_decodes_without_changing_portuguese():
    assert codec_chunk_size('en')==24
    assert codec_chunk_size('pt-BR')==12
