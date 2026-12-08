import type {AudioEnvelope} from './conversations';

export type BufferedState='idle'|'buffering'|'playing'|'paused'|'error';
export interface BufferedStatus {state:BufferedState;seconds:number;buffered:number;underruns:number}
interface Entry {clip:AudioEnvelope;buffer?:AudioBuffer;node?:AudioBufferSourceNode;start?:number;end?:number;done?:boolean;error?:boolean}
interface Callbacks {
 status:(value:BufferedStatus)=>void;
 current:(clip:AudioEnvelope)=>void;
 receipt:(clip:AudioEnvelope,seconds:number,complete:boolean)=>void;
 error:(error:unknown)=>void;
}

/** One audio clock for an entire streamed reply. Downloads run ahead of playback. */
export class BufferedSpeechPlayer {
 private context?:AudioContext;
 private entries:Entry[]=[];
 private seen=new Set<string>();
 private segments=new Map<string,{next:number;final:boolean}>();
 private abort=new AbortController();
 private epoch=0;
 private paused=false;
 private started=false;
 private nextTime=0;
 private timer?:ReturnType<typeof setInterval>;
 private state:BufferedState='idle';
 private underruns=0;
 private active?:Entry;
 private sink='';
 private lastReceipt=0;
 private lastStatus='';
 constructor(private callbacks:Callbacks,private output:()=>string=()=>'',private startup=.75){}

 get hasAudio(){return this.entries.some(e=>!e.done);}
 get isPaused(){return this.paused;}
 get isActive(){return this.hasAudio&&this.state!=='error';}

 /** Called directly from a user gesture so mobile autoplay permission is retained. */
 async unlock(){
  if(!this.context){
   const Constructor=globalThis.AudioContext??(globalThis as typeof globalThis&{webkitAudioContext?:typeof AudioContext}).webkitAudioContext;
   if(!Constructor)throw Error('This browser does not support buffered audio playback.');
   this.context=new Constructor({sampleRate:24000});
  }
  if(!this.paused&&this.context.state==='suspended')await this.context.resume();
  const sink=this.output();
  if(sink!==this.sink){
   const context=this.context as AudioContext&{setSinkId?:(id:string)=>Promise<void>};
   if(context.setSinkId)await context.setSinkId(sink);
   else if(sink)throw Error('This browser cannot select that output device. Choose the default output in Settings.');
   this.sink=sink;
  }
 }

 add(clips:AudioEnvelope[]){
  const epoch=this.epoch;
  for(const clip of clips){
   if(this.seen.has(clip.chunk_id))continue;
   const segment=this.segments.get(clip.stream_segment_id!)??{next:0,final:false};
   if(segment.final||clip.stream_piece!==segment.next){this.state='error';this.callbacks.error(Error('NPC audio arrived out of order. Retry the reply.'));this.emit();return;}
   this.segments.set(clip.stream_segment_id!,{next:segment.next+1,final:clip.stream_final===true});
   this.seen.add(clip.chunk_id);const entry:Entry={clip};this.entries.push(entry);
   void this.load(entry,epoch);
  }
  if(this.entries.length&&!this.timer)this.timer=setInterval(()=>this.tick(),50);
  this.tick();
 }

 private async load(entry:Entry,epoch:number){
  try{
   await this.unlock();if(epoch!==this.epoch)return;
   const response=await fetch(entry.clip.audio_url!,{signal:this.abort.signal,credentials:'same-origin'});
   if(!response.ok)throw Error('Could not download NPC audio. Retry playback.');
   const bytes=await response.arrayBuffer();if(epoch!==this.epoch)return;
   const buffer=await this.context!.decodeAudioData(bytes);if(epoch!==this.epoch)return;
   if(buffer.numberOfChannels!==1||!Number.isFinite(buffer.duration)||buffer.duration<=0||buffer.duration>90)throw Error('The NPC audio is invalid. Retry the reply.');
   entry.buffer=buffer;this.tick();
  }catch(error){if(epoch!==this.epoch)return;entry.error=true;this.state='error';this.callbacks.error(error);this.emit();}
 }

 private emit(){
  const now=this.context?.currentTime??0;
  const active=this.active;
  const seconds=active?.start!==undefined?Math.min(active.buffer!.duration,Math.max(0,now-active.start)*(active.clip.playback_speed??1)):0;
  const status=`${this.state}:${Math.floor(seconds*4)}:${this.underruns}`;
  if(status===this.lastStatus)return;this.lastStatus=status;
  this.callbacks.status({state:this.state,seconds,buffered:Math.max(0,this.nextTime-now),underruns:this.underruns});
 }

 private tick(){
  if(!this.context||this.state==='error')return;
  const now=this.context.currentTime;
  if(this.paused){this.state='paused';this.emit();return;}
  const remaining=this.entries.filter(e=>!e.done);
  if(!remaining.length){this.state='idle';this.started=false;this.nextTime=0;this.active=undefined;if(this.timer)clearInterval(this.timer);this.timer=undefined;this.emit();return;}
  // Only schedule a contiguous decoded prefix. A slow earlier download cannot
  // let a later piece overtake it or falsely confirm its text as heard.
  const ready:Entry[]=[];
  for(const entry of remaining){if(entry.node)continue;if(!entry.buffer)break;ready.push(entry);}
  const queuedDuration=ready.reduce((sum,e)=>sum+e.buffer!.duration/(e.clip.playback_speed??1),0);
  const finalReady=ready.some(e=>e.clip.stream_final===true);
  if(!this.started&&queuedDuration<this.startup&&!finalReady){this.state='buffering';this.emit();return;}
  if(ready.length){
   if(this.started&&this.nextTime<now-1/24000)this.underruns++;
   this.nextTime=this.started&&this.nextTime>now?this.nextTime:now+.06;this.started=true;
   for(const entry of ready){
    const node=this.context.createBufferSource(),gain=this.context.createGain();
    node.buffer=entry.buffer!;node.playbackRate.value=entry.clip.playback_speed??1;gain.gain.value=entry.clip.volume??1;
    node.connect(gain);gain.connect(this.context.destination);
    entry.start=this.nextTime;entry.end=entry.start+entry.buffer!.duration/node.playbackRate.value;this.nextTime=entry.end;entry.node=node;
    const epoch=this.epoch;
    node.onended=()=>{node.disconnect();gain.disconnect();if(epoch!==this.epoch)return;entry.done=true;this.callbacks.receipt(entry.clip,entry.buffer!.duration,true);this.entries=this.entries.filter(e=>e!==entry);this.tick();};
    node.start(entry.start);
   }
  }
  const playing=remaining.find(e=>e.start!==undefined&&e.start<=now&&e.end!>now);
  if(playing){
   if(this.active!==playing){this.active=playing;this.lastReceipt=0;this.callbacks.current(playing.clip);}
   this.state='playing';if(now-this.lastReceipt>=.5){this.lastReceipt=now;this.callbacks.receipt(playing.clip,Math.min(playing.buffer!.duration,(now-playing.start!)*(playing.clip.playback_speed??1)),false);}
  }else this.state='buffering';
  this.emit();
 }

 pause(){this.paused=true;this.tick();void this.context?.suspend().catch(error=>this.callbacks.error(error));}
 async resume(){this.paused=false;if(this.state==='error'){this.state='buffering';for(const e of this.entries.filter(e=>e.error)){e.error=false;void this.load(e,this.epoch);}}await this.unlock();this.tick();}

 stop(){
  // Capture actual elapsed playback before invalidating queued callbacks.
  if(this.active?.start!==undefined&&!this.active.done&&this.context)this.callbacks.receipt(this.active.clip,Math.min(this.active.buffer!.duration,Math.max(0,this.context.currentTime-this.active.start)*(this.active.clip.playback_speed??1)),false);
  this.epoch++;this.abort.abort();this.abort=new AbortController();
  for(const entry of this.entries){entry.node?.stop();entry.node?.disconnect();}
  this.entries=[];this.seen.clear();this.segments.clear();this.active=undefined;this.nextTime=0;this.started=false;this.paused=false;this.state='idle';this.underruns=0;
  if(this.timer)clearInterval(this.timer);this.timer=undefined;this.emit();
 }
 async close(){this.stop();const context=this.context;this.context=undefined;this.sink='';await context?.close();}
}
