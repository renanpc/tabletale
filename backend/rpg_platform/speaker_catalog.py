"""Pinned public CPU artifacts. Downloads are an explicit setup action only."""
from pathlib import Path

RUNTIME_VERSION='2.0.3'
MODELS={
    'resnet34':{'filename':'wespeaker_en_voxceleb_resnet34.onnx','sha256':'5ef208a9da1453335308a6b6f4e6dfbd7e183a38b604de0a57664f45d257fe94','dimension':256,'license':'CC-BY-4.0 (VoxCeleb pretrained model; see WeSpeaker model license)'},
    'campp':{'filename':'wespeaker_en_voxceleb_CAM++.onnx','sha256':'7acd352a0372de23ce49379b02864833b7f3f501b4ea25248fc977389f08e5fc','dimension':512,'license':'CC-BY-4.0 (VoxCeleb pretrained model; see WeSpeaker model license)'},
    'ecapa':{'filename':'ecapa/embedding_model.ckpt','sha256':'0575cb64845e6b9a10db9bcb74d5ac32b326b8dc90352671d345e2ee3d0126a2','dimension':192,'license':'Apache-2.0 (SpeechBrain spkrec-ecapa-voxceleb)','backend':'speechbrain','revision':'0f99f2d0ebe89ac095bcc5903c4dd8f72b367286'},
}
VAD={'filename':'silero_vad.onnx','sha256':'9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6','license':'MIT (Silero VAD)'}
MODEL_RELEASE='https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/'
VAD_RELEASE='https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/'
SEGMENTATION_ARCHIVE={'filename':'sherpa-onnx-pyannote-segmentation-3-0.tar.bz2','bytes':6958444,'sha256':'24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488','release':'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/'}
SEGMENTATION_FILES={
    'model.int8.onnx':'d582f4b4c6b48205de7e0643c57df0df5615a3c176189be3fc461e9d18827b5d',
    'model.onnx':'220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079',
    'LICENSE':'14d7016ad68e7394d6e6b78d96cc2ae431c905287b89674cfdf021e79e62b8ba',
    'README.md':'0380ed76a50efcc421dc62f251ed06e8349688466beac3177bee6e00dc336bfc',
}
SEGMENTATION_RUNTIME='1.32.0'


def segmentation_paths(root,variant='int8'):
    if variant not in {'int8','fp32'}:raise ValueError('Unknown segmentation variant.')
    name='model.int8.onnx' if variant=='int8' else 'model.onnx'
    return Path(root)/'models/speaker/segmentation'/name,SEGMENTATION_FILES[name]


def model_identity(key):
    model=MODELS[key]
    if key=='ecapa':return f"speechbrain-1.0.3:{model['revision']}:{model['sha256']}:silero-{VAD['sha256']}:16k-v1"
    return f"sherpa-{RUNTIME_VERSION}:{model['sha256']}:silero-{VAD['sha256']}:16k-v1"


def model_paths(root,key):
    directory=Path(root)/'models/speaker'
    return directory/MODELS[key]['filename'],directory/VAD['filename']
