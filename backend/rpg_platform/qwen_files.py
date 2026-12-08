"""Pinned, project-owned Qwen assets shared by setup, API and isolated worker."""
import json
from pathlib import Path

REPOSITORY = 'Qwen/Qwen3-TTS-12Hz-0.6B-Base'
REVISION = '5d83992436eae1d760afd27aff78a71d676296fc'
MODEL_DIR = Path(__file__).resolve().parents[2] / 'models/qwen3-tts-0.6b-base'
PYTHON = Path(__file__).resolve().parents[2] / '.qwen-fast-venv/Scripts/python.exe'
LEGACY_PYTHON = Path(__file__).resolve().parents[2] / '.qwen-tts-venv/Scripts/python.exe'
FILES = ('config.json','generation_config.json','merges.txt','model.safetensors','preprocessor_config.json',
         'speech_tokenizer/config.json','speech_tokenizer/configuration.json','speech_tokenizer/model.safetensors',
         'speech_tokenizer/preprocessor_config.json','tokenizer_config.json','vocab.json')

def ready():
    try:
        marker=json.loads((MODEL_DIR/'ready-fast.json').read_text('utf-8'))
        return PYTHON.is_file() and marker.get('runtime')=='faster-qwen3-tts-0.5.4' and marker['revision']==REVISION and all(
            (MODEL_DIR/name).is_file() and (MODEL_DIR/name).stat().st_size==marker['sizes'][name] for name in FILES)
    except (OSError,ValueError,KeyError,TypeError):return False
