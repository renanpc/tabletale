import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {BufferedSpeechPlayer} from './bufferedSpeech';
import type {AudioEnvelope} from './conversations';

let context:FakeContext,receipts:any[],states:any[],errors:any[],player:BufferedSpeechPlayer;
class FakeContext {
 currentTime=0;state='running';destination={};nodes:any[]=[];
 constructor(){context=this;}
 async resume(){this.state='running';}async suspend(){this.state='suspended';}async close(){this.state='closed';}
 async decodeAudioData(bytes:ArrayBuffer){return {duration:new Float64Array(bytes)[0],numberOfChannels:1} as AudioBuffer;}
 createGain(){return {gain:{value:1},connect:vi.fn(),disconnect:vi.fn()};}
 createBufferSource(){
  const node:any={buffer:null,playbackRate:{value:1},connect:vi.fn(),disconnect:vi.fn(),stop:vi.fn(()=>{node.stopped=true;node.onended?.();}),start:(time:number)=>{node.at=time;this.nodes.push(node);}};
  return node as AudioBufferSourceNode;
 }
 advance(seconds:number){
  if(this.state==='running')this.currentTime+=seconds;
  for(const node of [...this.nodes])if(!node.stopped&&!node.ended&&this.currentTime>=node.at+node.buffer.duration/node.playbackRate.value){node.ended=true;node.onended?.();}
 }
}
const clip=(index:number,final=false,segment='reply'):AudioEnvelope=>({chunk_id:segment+index,stream_segment_id:segment,stream_piece:index,stream_final:final,character_id:'npc',conversation_id:'conv',activation_id:'active',turn_id:segment,sequence:index,text:final?'A complete reply.':'',speech_job_id:'job',duration_seconds:.64,volume:1,playback_speed:1,audio_url:'/audio/'+index});
const flush=async()=>{for(let n=0;n<12;n++)await Promise.resolve();await vi.advanceTimersByTimeAsync(1);};
async function advance(seconds:number){context.advance(seconds);await vi.advanceTimersByTimeAsync(50);}
beforeEach(()=>{
 vi.useFakeTimers();receipts=[];states=[];errors=[];
 vi.stubGlobal('AudioContext',FakeContext);
 vi.stubGlobal('fetch',vi.fn(async()=>({ok:true,arrayBuffer:async()=>new Float64Array([.64]).buffer})));
 player=new BufferedSpeechPlayer({status:s=>states.push(s),current:vi.fn(),receipt:(...args)=>receipts.push(args),error:e=>errors.push(String(e))});
});
afterEach(async()=>{await player.close();vi.useRealTimers();vi.unstubAllGlobals();});

it('buffers first, then schedules all pieces without inserting sample gaps',async()=>{
 player.add([clip(0)]);await flush();expect(context.nodes).toHaveLength(0);
 player.add([clip(1),clip(2,true)]);await flush();expect(context.nodes).toHaveLength(3);
 for(let i=1;i<3;i++)expect(context.nodes[i].at).toBeCloseTo(context.nodes[i-1].at+.64,12);
 await advance(2);expect(receipts.filter(r=>r[2]).map(r=>r[0].stream_piece)).toEqual([0,1,2]);expect(errors).toEqual([]);
});
it('plays a short final tail even when it is below the startup buffer',async()=>{
 player.add([clip(0,true)]);await flush();expect(context.nodes).toHaveLength(1);
 await advance(.8);expect(receipts.find(r=>r[2])?.[1]).toBe(.64);expect(player.hasAudio).toBe(false);
});
it('prefetches later pieces while the current piece is still playing',async()=>{
 player.add([clip(0),clip(1)]);await flush();await advance(.2);
 player.add([clip(2,true)]);await flush();expect(fetch).toHaveBeenCalledTimes(3);expect(context.nodes[2].at).toBeCloseTo(context.nodes[1].at+.64,12);
});
it('holds decode completion order rather than playing a later download first',async()=>{
 let release!:(v:any)=>void;
 vi.mocked(fetch).mockImplementationOnce(()=>new Promise(r=>release=r));
 player.add([clip(0),clip(1,true)]);await flush();expect(context.nodes).toHaveLength(0);
 release({ok:true,arrayBuffer:async()=>new Float64Array([.64]).buffer});await flush();expect(context.nodes.map(n=>n.at)).toHaveLength(2);
});
it('pauses the same audio clock and resumes without restarting a piece',async()=>{
 player.add([clip(0),clip(1,true)]);await flush();await advance(.25);player.pause();await flush();const at=context.currentTime;
 await advance(1);expect(context.currentTime).toBe(at);expect(receipts.some(r=>r[2])).toBe(false);
 await player.resume();await advance(1.2);expect(receipts.filter(r=>r[2])).toHaveLength(2);expect(context.nodes).toHaveLength(2);
});
it('interruption cancels scheduled audio and never confirms unplayed pieces',async()=>{
 player.add([clip(0),clip(1,true)]);await flush();await advance(.2);player.stop();await advance(3);
 expect(context.nodes.every(n=>n.stopped)).toBe(true);expect(receipts.some(r=>r[2])).toBe(false);expect(receipts.some(r=>r[1]>0&&r[1]<.64)).toBe(true);
});
it('an old download cannot play after the NPC changes',async()=>{
 let release!:(v:any)=>void;vi.mocked(fetch).mockImplementationOnce(()=>new Promise(r=>release=r));
 player.add([clip(0,true)]);await flush();player.stop();
 release({ok:true,arrayBuffer:async()=>new Float64Array([.64]).buffer});await flush();expect(context.nodes).toHaveLength(0);expect(receipts).toEqual([]);
 player.add([clip(0,true,'other')]);await flush();expect(context.nodes).toHaveLength(1);
});
it('rejects a missing earlier piece instead of playing an incomplete final marker',async()=>{
 await player.unlock();player.add([clip(1,true)]);await flush();expect(context.nodes).toHaveLength(0);expect(errors[0]).toContain('out of order');expect(receipts).toEqual([]);
});
it('does not duplicate pieces received again during polling',async()=>{
 player.add([clip(0,true)]);await flush();player.add([clip(0,true)]);await flush();expect(context.nodes).toHaveLength(1);expect(fetch).toHaveBeenCalledTimes(1);
});
it('absorbs delayed downloads while prefetched audio is playing',async()=>{
 player.add([clip(0),clip(1)]);await flush();
 let release!:(v:any)=>void;vi.mocked(fetch).mockImplementationOnce(()=>new Promise(r=>release=r));
 player.add([clip(2,true)]);await flush();await advance(.9);
 release({ok:true,arrayBuffer:async()=>new Float64Array([.64]).buffer});await flush();
 expect(context.nodes[2].at).toBeCloseTo(context.nodes[1].at+.64,12);expect(states.some(s=>s.underruns>0)).toBe(false);
});
it('does not add a lead-in gap when the next piece arrives just before its deadline',async()=>{
 player.add([clip(0),clip(1)]);await flush();await advance(1.32);
 player.add([clip(2,true)]);await flush();expect(context.nodes[2].at).toBeCloseTo(context.nodes[1].at+.64,12);
});
it('keeps failed downloads unconfirmed and supports an explicit retry',async()=>{
 vi.mocked(fetch).mockResolvedValueOnce({ok:false} as Response);
 player.add([clip(0,true)]);await flush();expect(receipts).toEqual([]);expect(errors).toHaveLength(1);
 await player.resume();await flush();await advance(1);expect(receipts.filter(r=>r[2])).toHaveLength(1);
});
