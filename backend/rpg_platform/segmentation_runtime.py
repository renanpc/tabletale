"""Local timestamp/overlap evidence. Imported lazily by the CPU speaker worker."""
import hashlib
import importlib.metadata
from pathlib import Path
from time import perf_counter

import numpy as np


def union_spans(spans,limit):
    result=[]
    for start,end in sorted((max(0,int(a)),min(limit,int(b))) for a,b in spans):
        if end<=start:continue
        if result and start<=result[-1][1]:result[-1][1]=max(result[-1][1],end)
        else:result.append([start,end])
    return result


def frame_risks(logits,offset,limit,shift=270,receptive_field=991):
    """Powerset pair classes are evidence of possible overlap, not identities."""
    values=np.asarray(logits,dtype=np.float32)
    if values.ndim!=2 or values.shape[1]!=7 or not np.isfinite(values).all():raise ValueError('Invalid segmentation frame output.')
    probabilities=np.exp(values-values.max(axis=1,keepdims=True));probabilities/=probabilities.sum(axis=1,keepdims=True)
    overlap=(probabilities[:,4:].sum(axis=1)>=.35)|(np.argmax(probabilities,axis=1)>=4)
    uncertain=(probabilities.max(axis=1)<.55)&((1-probabilities[:,0])>=.5)
    def spans(mask):
        ranges=union_spans([(offset+i*shift,offset+i*shift+receptive_field) for i in np.flatnonzero(mask)],limit)
        return [r for r in ranges if r[1]-r[0]>=1280] # at least 80 ms of evidence
    return spans(overlap),spans(uncertain)


def partition_segments(segments,overlap,uncertain,limit):
    """Cover the complete source timeline; do not erase unassigned/silent spans."""
    normalized=[]
    for segment in segments:
        a,b=int(segment['start_sample']),int(segment['end_sample'])
        if not 0<=a<b<=limit:raise ValueError('Diarization segment is outside the capture.')
        normalized.append({**segment,'start_sample':a,'end_sample':b})
    boundaries=sorted({0,limit,*[v for s in normalized for v in (s['start_sample'],s['end_sample'])],*[v for ranges in (overlap,uncertain) for r in ranges for v in r]})
    result=[]
    for a,b in zip(boundaries,boundaries[1:]):
        if a==b:continue
        active=sorted({s['speaker'] for s in normalized if s['start_sample']<b and s['end_sample']>a})
        crosses=lambda spans:any(x<b and y>a for x,y in spans)
        state='possible_overlap' if len(active)>1 or crosses(overlap) else 'uncertain_speech' if crosses(uncertain) else 'clean' if len(active)==1 else 'unassigned'
        speaker=active[0] if state=='clean' else None
        value={'start_sample':a,'end_sample':b,'speaker':speaker,'state':state,'candidate_speakers':active}
        if result and all(result[-1][key]==value[key] for key in ('speaker','state','candidate_speakers')):result[-1]['end_sample']=b
        else:result.append(value)
    if len(result)>256:raise ValueError('Too many uncertain speaker boundaries. Review the original recording manually.')
    return result


class LocalDiarizer:
    def __init__(self,model,model_hash,embedding_model,threads=2):
        if importlib.metadata.version('onnxruntime')!='1.32.0':raise ValueError('Run setup-speaker.ps1 -Segmentation for the pinned CPU segmentation runtime.')
        model=Path(model)
        if not model.is_file() or hashlib.sha256(model.read_bytes()).hexdigest()!=model_hash:raise ValueError('Segmentation weights are missing or changed. Run setup-speaker.ps1 -Segmentation.')
        import onnxruntime as ort
        import sherpa_onnx as sherpa
        options=ort.SessionOptions();options.intra_op_num_threads=threads;options.inter_op_num_threads=1
        self.frames=ort.InferenceSession(str(model),sess_options=options,providers=['CPUExecutionProvider'])
        metadata=self.frames.get_modelmeta().custom_metadata_map
        expected={'model_type':'pyannote-segmentation-3.0','num_classes':'7','num_speakers':'3','powerset_max_classes':'2','sample_rate':'16000','window_size':'160000','receptive_field_size':'991','receptive_field_shift':'270'}
        if any(metadata.get(key)!=value for key,value in expected.items()):raise ValueError('Unexpected segmentation model contract.')
        config=sherpa.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(model)),num_threads=threads,provider='cpu'),
            embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=str(embedding_model),num_threads=threads,provider='cpu'),
            clustering=sherpa.FastClusteringConfig(num_clusters=-1,threshold=.5),min_duration_on=.3,min_duration_off=.3)
        if not config.validate():raise ValueError('Local diarization configuration is invalid.')
        self.diarizer=sherpa.OfflineSpeakerDiarization(config);self.model_hash=model_hash

    def analyze(self,audio):
        audio=np.ascontiguousarray(audio,dtype=np.float32)
        if audio.ndim!=1 or not 3200<=len(audio)<=960000 or not np.isfinite(audio).all():raise ValueError('Diarization needs 0.2–60 seconds of finite mono 16 kHz audio.')
        start=perf_counter();limit=len(audio)
        raw=self.diarizer.process(audio).sort_by_start_time()
        segments=[{'start_sample':max(0,round(s.start*16000)),'end_sample':min(limit,round(s.end*16000)),'speaker':int(s.speaker)} for s in raw]
        segments=[s for s in segments if s['end_sample']>s['start_sample']]
        overlap=[];uncertain=[]
        for offset in range(0,limit,80000):
            part=audio[offset:offset+160000];window=np.zeros((1,1,160000),dtype=np.float32);window[0,0,:len(part)]=part
            logits=self.frames.run(None,{'x':window})[0]
            if logits.shape!=(1,589,7):raise ValueError('Unexpected powerset frame shape.')
            a,b=frame_risks(logits[0],offset,limit);overlap+=a;uncertain+=b
            if offset+160000>=limit:break
        overlap=union_spans(overlap,limit);uncertain=union_spans(uncertain,limit)
        return {'sample_rate':16000,'sample_count':limit,'segments':partition_segments(segments,overlap,uncertain,limit),'overlap_spans':overlap,'uncertain_spans':uncertain,
                'elapsed_seconds':perf_counter()-start,'segmentation_model_id':'pyannote-3.0:'+self.model_hash+':ort-1.32.0:sherpa-2.0.3:16k-v1',
                'policy':'Overlap/uncertainty is model evidence for review. Intra-capture labels are not enrolled player identities.'}
