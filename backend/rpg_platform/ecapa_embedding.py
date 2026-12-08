"""Pinned SpeechBrain ECAPA encoder; local CPU tensors, no hub or YAML loading."""
import os
from pathlib import Path


class EcapaExtractor:
    dim=192

    def __init__(self,path,threads=2):
        os.environ['HF_HUB_OFFLINE']='1'
        os.environ['TRANSFORMERS_OFFLINE']='1'
        import torch,torchaudio
        # SpeechBrain 1.0.3 still queries this removed discovery API on import.
        # This runtime reads PCM with soundfile; no torchaudio decoder is used.
        if not hasattr(torchaudio,'list_audio_backends'):torchaudio.list_audio_backends=lambda:['soundfile']
        from speechbrain.lobes.features import Fbank
        from speechbrain.processing.features import InputNormalization
        from speechbrain.lobes.models.ECAPA_TDNN import ECAPA_TDNN
        torch.set_num_threads(threads)
        self.torch=torch
        self.features=Fbank(n_mels=80).eval()
        self.normalize=InputNormalization(norm_type='sentence',std_norm=False).eval()
        # The pinned model's published hyperparams, excluding its classifier:
        # EncoderClassifier.encode_batch(normalize=False) uses these modules.
        self.model=ECAPA_TDNN(input_size=80,channels=[1024,1024,1024,1024,3072],kernel_sizes=[5,3,3,3,1],dilations=[1,2,3,4,1],attention_channels=128,lin_neurons=192).eval()
        self.model.load_state_dict(torch.load(Path(path),map_location='cpu',weights_only=True))

    def compute_samples(self,samples):
        torch=self.torch
        with torch.inference_mode():
            audio=torch.from_numpy(samples.copy()).unsqueeze(0)
            lengths=torch.ones(1)
            features=self.normalize(self.features(audio),lengths)
            return self.model(features,lengths).reshape(-1).cpu().numpy()
