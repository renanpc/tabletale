import pytest

from rpg_platform.qwen_runtime import generation_options, QUESTION_INSTRUCTION


@pytest.mark.parametrize('text', [
    'Vocês aceitam o trabalho?',
    'A carroça está pronta. Vocês aceitam o trabalho?',
    'Quanto cobram? A carga precisa chegar inteira.',
    'Vocês aceitam o trabalho？',
])
def test_portuguese_questions_use_preferred_delivery_without_rewriting_dialogue(text):
    options = generation_options(text, 'pt-BR', 'cuda')
    assert options == {'non_streaming_mode': False, 'instruct': QUESTION_INSTRUCTION}
    assert 'inquisitive intonation' in options['instruct']
    assert 'text' not in options and 'voice_clone_prompt' not in options


@pytest.mark.parametrize('text,language,device', [
    ('A carroça está pronta. Podemos partir.', 'pt-BR', 'cuda'),
    ('Olá!', 'pt-BR', 'cuda'),
    ('Do you accept the job?', 'en', 'cuda'),
    ('Vocês aceitam o trabalho?', 'pt-BR', 'cpu'),
])
def test_other_delivery_keeps_previous_conditioning(text, language, device):
    assert generation_options(text, language, device) == {'non_streaming_mode': True}
