import {microphoneConstraints} from './devices';
export interface EndpointOptions {threshold:number;silenceMs:number;preRollMs:number;maxMs:number}
export interface CaptureClock {stream_id:string;sample_rate:number;start_frame:number;end_frame:number;interrupted?:boolean}
interface FrameInterval {start_frame:number;end_frame:number;interrupted?:boolean}
interface WorkletFrame {frames:Float32Array;startFrame:number;sampleRate:number}
export const defaultEndpoint:EndpointOptions={threshold:.018,silenceMs:1800,preRollMs:400,maxMs:59000};
/** Pure PCM endpointing; every frame during sentence pauses remains in the utterance. */
export class SpeechEndpoint {
 private lead:Float32Array[]=[];private leadMs=0;private frames:Float32Array[]=[];private onset=0;private silence=0;private speech=0;private duration=0;active=false;
 private nextFrame=0;private leadStart=0;private activeStart=0;
 constructor(public options:EndpointOptions,private rate:number,private onStart:()=>void,private onComplete:(frames:Float32Array[],rate:number,clock:FrameInterval)=>void){}
 feed(input:Float32Array,startFrame=this.nextFrame){
  if(!Number.isSafeInteger(startFrame)||startFrame<0)throw Error('Invalid microphone frame clock.');
  if(startFrame!==this.nextFrame){if(this.active)this.finish(true);else this.reset();}
  this.nextFrame=startFrame+input.length;
  const frame=input.slice(),ms=frame.length/this.rate*1000,rms=Math.sqrt(frame.reduce((v,n)=>v+n*n,0)/Math.max(1,frame.length));
  if(!this.active){
   if(!this.lead.length)this.leadStart=startFrame;
   this.lead.push(frame);this.leadMs+=ms;while(this.leadMs>this.options.preRollMs+ms&&this.lead.length>1){const removed=this.lead.shift()!;this.leadMs-=removed.length/this.rate*1000;this.leadStart+=removed.length;}
   this.onset=rms>=this.options.threshold?this.onset+ms:0;
   if(this.onset>=120){this.active=true;this.activeStart=this.leadStart;this.frames=this.lead;this.duration=this.leadMs;this.lead=[];this.leadMs=0;this.speech=this.onset;this.silence=0;this.onStart();}
  }else{
   this.frames.push(frame);this.duration+=ms;
   if(rms>=this.options.threshold){this.speech+=ms;this.silence=0;}else this.silence+=ms;
   if(this.silence>=this.options.silenceMs||this.duration>=this.options.maxMs)this.finish();
  }
  return rms;
 }
 finish(interrupted=false){const frames=this.frames,valid=this.active&&this.speech>=250,clock={start_frame:this.activeStart,end_frame:this.activeStart+frames.reduce((n,f)=>n+f.length,0),...(interrupted?{interrupted:true}:{})};this.reset();if(valid)this.onComplete(frames,this.rate,clock);}
 reset(){this.active=false;this.frames=[];this.lead=[];this.leadMs=0;this.onset=0;this.silence=0;this.speech=0;this.duration=0;}
}
export function pcmWav(frames:Float32Array[],rate:number):Blob{
 const count=frames.reduce((s,f)=>s+f.length,0),bytes=new ArrayBuffer(44+count*2),view=new DataView(bytes);
 const word=(offset:number,value:string)=>{for(let i=0;i<value.length;i++)view.setUint8(offset+i,value.charCodeAt(i));};
 word(0,'RIFF');view.setUint32(4,36+count*2,true);word(8,'WAVE');word(12,'fmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,rate,true);view.setUint32(28,rate*2,true);view.setUint16(32,2,true);view.setUint16(34,16,true);word(36,'data');view.setUint32(40,count*2,true);
 let offset=44;for(const frame of frames)for(const value of frame){const n=Math.max(-1,Math.min(1,value));view.setInt16(offset,n<0?n*32768:n*32767,true);offset+=2;}
 return new Blob([bytes],{type:'audio/wav'});
}
export class AutomaticMicrophone {
 private stream?:MediaStream;private context?:AudioContext;private source?:MediaStreamAudioSourceNode;private node?:AudioWorkletNode;private gain?:GainNode;private stopped=false;private endpoint?:SpeechEndpoint;enabled=true;
 finishActiveWhilePaused=false;
 private streamId=crypto.randomUUID();
 constructor(private options:EndpointOptions,private onStart:()=>void,private onAudio:(audio:Blob,clock:CaptureClock)=>void,private onLevel:(level:number)=>void,private onError:(error:Error)=>void=()=>{}){}
 async start(){
  const media=await navigator.mediaDevices.getUserMedia(microphoneConstraints());
  if(this.stopped){media.getTracks().forEach(t=>t.stop());return;}
  this.stream=media;const context=new AudioContext({sampleRate:24000});this.context=context;
  media.getAudioTracks().forEach(track=>track.addEventListener('ended',()=>{if(!this.stopped){this.endpoint?.finish(true);this.onError(new Error('Microphone disconnected. Captured speech is retained for review; reconnect it or use typed input.'));this.stop();}}));
  try{
   await context.audioWorklet.addModule(new URL('./pcm.worklet.js',import.meta.url).href);
   if(this.stopped)return;
   this.endpoint=new SpeechEndpoint(this.options,context.sampleRate,this.onStart,(frames,rate,clock)=>this.onAudio(pcmWav(frames,rate),{stream_id:this.streamId,sample_rate:rate,...clock}));
   this.source=context.createMediaStreamSource(media);this.node=new AudioWorkletNode(context,'rpg-pcm');this.gain=context.createGain();this.gain.gain.value=0;
   this.node.onprocessorerror=()=>{if(!this.stopped){this.endpoint?.finish(true);this.onError(new Error('Microphone audio processing stopped. Restart listening or use typed input.'));this.stop();}};
   let last=0;
   this.node.port.onmessage=event=>{if(this.stopped)return;try{const packet=event.data as WorkletFrame;if(packet.sampleRate!==context.sampleRate)throw Error('Microphone sample clock changed. Restart listening.');if(this.enabled||this.finishActiveWhilePaused&&this.endpoint?.active){const rms=this.endpoint!.feed(packet.frames,packet.startFrame);if(performance.now()-last>100){this.onLevel(rms);last=performance.now();}}else this.endpoint?.reset();}catch(e){this.endpoint?.finish(true);this.onError(e instanceof Error?e:new Error(String(e)));this.stop();}};
   this.source.connect(this.node);this.node.connect(this.gain);this.gain.connect(context.destination);await context.resume();
  }catch(e){this.stop();throw e;}
 }
 send(interrupted=false){this.endpoint?.finish(interrupted);}
 stop(){this.stopped=true;this.endpoint?.reset();this.source?.disconnect();this.node?.disconnect();this.gain?.disconnect();this.stream?.getTracks().forEach(t=>t.stop());if(this.context)void this.context.close().catch(()=>{});}
}

/** A deliberate enrollment recording; pauses do not split the sample. */
export class EnrollmentMicrophone {
 private stream?:MediaStream;private context?:AudioContext;private source?:MediaStreamAudioSourceNode;private node?:AudioWorkletNode;private gain?:GainNode;private frames:Float32Array[]=[];private timer?:ReturnType<typeof setTimeout>;private stopped=false;
 private streamId=crypto.randomUUID();private firstFrame?:number;private nextFrame?:number;
 constructor(private onComplete:(audio:Blob,clock:CaptureClock)=>void,private onError:(error:Error)=>void,private maxMs=29000){}
 async start(){
  try{
   const stream=await navigator.mediaDevices.getUserMedia(microphoneConstraints());
   if(this.stopped){stream.getTracks().forEach(t=>t.stop());return;}
   this.stream=stream;const context=new AudioContext({sampleRate:24000});this.context=context;
   // Start the connected graph together. A running, half-connected graph can
   // emit an initial block then skip input quanta while the worklet is loading.
   await context.suspend();
   if(this.stopped)return;
   stream.getAudioTracks().forEach(track=>track.addEventListener('ended',()=>{if(!this.stopped){this.finish(true);this.onError(new Error('Microphone disconnected. Captured audio is retained; check it and record again if needed.'));}}));
   await context.audioWorklet.addModule(new URL('./pcm.worklet.js',import.meta.url).href);
   if(this.stopped)return;
   this.source=context.createMediaStreamSource(stream);this.node=new AudioWorkletNode(context,'rpg-pcm');this.gain=context.createGain();this.gain.gain.value=0;
   this.node.port.onmessage=event=>{if(this.stopped)return;const packet=event.data as WorkletFrame;if(packet.sampleRate!==context.sampleRate||this.nextFrame!==undefined&&packet.startFrame!==this.nextFrame){this.onError(new Error(`Microphone frame gap (expected ${this.nextFrame}, received ${packet.startFrame}). Retained the captured prefix; record again if words are missing.`));this.finish(true);return;}this.firstFrame??=packet.startFrame;this.nextFrame=packet.startFrame+packet.frames.length;this.frames.push(packet.frames.slice());};
   this.node.onprocessorerror=()=>{this.finish(true);this.onError(new Error('Microphone processing failed. Captured audio is retained; check it and record again if needed.'));};
   this.source.connect(this.node);this.node.connect(this.gain);this.gain.connect(context.destination);await context.resume();
   this.timer=setTimeout(()=>this.finish(),this.maxMs);
  }catch(error){this.cancel();throw error;}
 }
 finish(interrupted=false){if(this.stopped)return;const frames=this.frames,rate=this.context?.sampleRate,start=this.firstFrame??0;this.cancel();if(rate&&frames.length)this.onComplete(pcmWav(frames,rate),{stream_id:this.streamId,sample_rate:rate,start_frame:start,end_frame:start+frames.reduce((n,f)=>n+f.length,0),...(interrupted?{interrupted:true}:{})});else this.onError(new Error('No audio captured. Check microphone permission and try again.'));}
 cancel(){this.stopped=true;clearTimeout(this.timer);this.frames=[];this.source?.disconnect();this.node?.disconnect();this.gain?.disconnect();this.stream?.getTracks().forEach(t=>t.stop());if(this.context)void this.context.close().catch(()=>{});}
}
