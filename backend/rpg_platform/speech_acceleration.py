"""Scoped acceleration for the pinned Chatterbox 0.1.7 multilingual worker."""
from contextlib import contextmanager

@contextmanager
def multilingual_generation(model):
    """Discard per-utterance alignment hooks without changing inference.

    Upstream constructs an alignment analyzer on every T3 inference and leaves
    its three attention hooks installed. Retaining those hooks makes each later
    utterance copy the same attention maps to the CPU again for every old job.
    """
    t3=model.t3;transformer=t3.tfmr;config=transformer.config
    before=[(layer.self_attn,set(layer.self_attn._forward_hooks)) for layer in transformer.layers]
    original_attention=getattr(config,'_attn_implementation',None)
    original_output=getattr(config,'output_attentions',False)
    try:
        yield
    finally:
        for attention,existing in before:
            for key in set(attention._forward_hooks)-existing:
                hook=attention._forward_hooks[key]
                if 'AlignmentStreamAnalyzer._add_attention_spy.' in getattr(hook,'__qualname__',''):
                    del attention._forward_hooks[key]
        config._attn_implementation=original_attention
        config.output_attentions=original_output
        t3.compiled=False
