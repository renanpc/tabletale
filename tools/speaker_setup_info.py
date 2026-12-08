"""File-based setup protocol, including Windows PowerShell 5 argument handling."""
import json
import sys


def main():
    if len(sys.argv)==2 and sys.argv[1]=='catalog':
        from rpg_platform.speaker_catalog import MODELS,VAD,MODEL_RELEASE,VAD_RELEASE,SEGMENTATION_ARCHIVE,RUNTIME_VERSION
        print(json.dumps({'models':MODELS,'vad':VAD,'model_release':MODEL_RELEASE,'vad_release':VAD_RELEASE,'segmentation':SEGMENTATION_ARCHIVE,'runtime_version':RUNTIME_VERSION}))
    elif len(sys.argv)==3 and sys.argv[1]=='runtime':
        import sherpa_onnx
        if sherpa_onnx.__version__!=sys.argv[2]:raise RuntimeError('The installed speaker runtime differs from its pinned catalog version.')
        print('CPU speaker runtime ready: '+sherpa_onnx.__version__)
    else:raise SystemExit('Use catalog, or runtime EXPECTED_VERSION.')


if __name__=='__main__':main()
