"""Cache public multilingual speech weights; inference remains fully offline."""
from huggingface_hub import snapshot_download
from faster_whisper.utils import download_model


def main():
    print('Caching multilingual Whisper Turbo for Portuguese recognition…', flush=True)
    path = download_model('large-v3-turbo')
    print(f'Whisper cached: {path}', flush=True)
    print('Caching Chatterbox Multilingual for Portuguese speech…', flush=True)
    path = snapshot_download(repo_id='ResembleAI/chatterbox', allow_patterns=[
        've.pt', 't3_mtl23ls_v2.safetensors', 's3gen.pt',
        'grapheme_mtl_merged_expanded_v1.json', 'conds.pt', 'Cangjie5_TC.json',
    ])
    print(f'Chatterbox Multilingual cached: {path}', flush=True)


if __name__ == '__main__':
    main()
