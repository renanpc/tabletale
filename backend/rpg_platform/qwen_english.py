"""A bounded English-only CUDA cache; no voice or sampling-policy changes."""

ENGLISH_CACHE_TOKENS=2048


def codec_chunk_size(language):
    # English uses fewer cumulative waveform decodes while retaining the same
    # codec-token sequence, right-context guard and complete final flush.
    return 24 if language=='en' else 12


def fits_english_cache(language,prefill,max_new_tokens=1080):
    # Keep the original output budget and its strict spare-position guard.
    return language=='en' and 0<prefill and prefill+max_new_tokens<ENGLISH_CACHE_TOKENS


def build_english_graph(model):
    from faster_qwen3_tts.talker_graph import TalkerGraph
    talker=model.model.model.talker
    graph=TalkerGraph(talker.model,model.model.model.config.talker_config,device=model.device,dtype=model.dtype,max_seq_len=ENGLISH_CACHE_TOKENS)
    graph.capture(prefill_len=100,num_warmup=3)
    return graph


class EnglishDecodeCache:
    def __init__(self,builder=build_english_graph):
        self.builder=builder
        self.owner=None
        self.graph=None

    def reset(self):
        self.graph=None
        self.owner=None

    def prepare(self,model):
        if self.owner is not model:self.reset()
        if self.graph is None:
            graph=self.builder(model)
            self.owner=model
            self.graph=graph
        return self.graph

    def select(self,model,language,prefill,max_new_tokens=1080):
        if fits_english_cache(language,prefill,max_new_tokens):return self.prepare(model)
        return model.talker_graph
