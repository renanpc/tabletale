import {describe,it,expect} from 'vitest';
import {SpeechEndpoint,defaultEndpoint,pcmWav} from './audioCapture';
describe('complete utterance endpointing',()=>{
 it('keeps pre-roll and two sentences across short pauses, and interrupts once',()=>{
  let starts=0;const utterances:Float32Array[][]=[];const detector=new SpeechEndpoint(defaultEndpoint,1000,()=>starts++,frames=>utterances.push(frames));
  const feed=(level:number,frames:number)=>{for(let i=0;i<frames;i++)detector.feed(new Float32Array(100).fill(level));};
  feed(0,6);feed(.1,8);feed(0,8);expect(utterances).toHaveLength(0);feed(.2,9);feed(0,18);
  expect(starts).toBe(1);expect(utterances).toHaveLength(1);
  const samples=utterances[0].flatMap(f=>Array.from(f));expect(samples.filter(n=>n>.15).length).toBe(900);expect(samples.filter(n=>n>.05&&n<.15).length).toBe(800);expect(samples[0]).toBe(0);
 });
 it('ignores short clicks and sends speech explicitly before the silence timeout',()=>{
  const out:Float32Array[][]=[];const detector=new SpeechEndpoint(defaultEndpoint,1000,()=>{},f=>out.push(f));
  detector.feed(new Float32Array(100).fill(.3));detector.feed(new Float32Array(100));detector.finish();expect(out).toHaveLength(0);
  for(let i=0;i<8;i++)detector.feed(new Float32Array(100).fill(.1));detector.finish();expect(out).toHaveLength(1);
 });
 it('respects configured pause length and reset discards abandoned NPC capture',()=>{
  const out:Float32Array[][]=[];const detector=new SpeechEndpoint({...defaultEndpoint,silenceMs:2500},1000,()=>{},f=>out.push(f));
  for(let i=0;i<8;i++)detector.feed(new Float32Array(100).fill(.1));for(let i=0;i<20;i++)detector.feed(new Float32Array(100));expect(out).toHaveLength(0);detector.reset();detector.finish();expect(out).toHaveLength(0);
 });
 it('encodes all frames as mono PCM WAV without losing sentence boundaries',async()=>{
  const blob=pcmWav([new Float32Array([.5,-.5]),new Float32Array([.1,.2])],24000);const bytes=await blob.arrayBuffer();const view=new DataView(bytes);
  expect(bytes.byteLength).toBe(52);expect(view.getUint32(24,true)).toBe(24000);expect(view.getUint16(22,true)).toBe(1);expect(view.getUint32(40,true)).toBe(8);
 });
 it('keeps original worklet intervals across resets without reusing pre-roll',()=>{
  const out:{start_frame:number;end_frame:number}[]=[];
  const detector=new SpeechEndpoint(defaultEndpoint,1000,()=>{},(_frames,_rate,clock)=>out.push(clock));
  for(let i=0;i<8;i++)detector.feed(new Float32Array(100).fill(.1),10000+i*100);detector.finish();
  for(let i=0;i<8;i++)detector.feed(new Float32Array(100).fill(.1),10800+i*100);detector.finish();
  expect(out).toEqual([{start_frame:10000,end_frame:10800},{start_frame:10800,end_frame:11600}]);
 });
 it('retains the captured prefix on a frame gap and starts a separate interval',()=>{
  const out:{start_frame:number;end_frame:number;interrupted?:boolean}[]=[];
  const detector=new SpeechEndpoint(defaultEndpoint,1000,()=>{},(_frames,_rate,clock)=>out.push(clock));
  for(let i=0;i<8;i++)detector.feed(new Float32Array(100).fill(.1),i*100);
  for(let i=0;i<8;i++)detector.feed(new Float32Array(100).fill(.1),1000+i*100);detector.finish();
  expect(out).toEqual([{start_frame:0,end_frame:800,interrupted:true},{start_frame:1000,end_frame:1800}]);
 });
});
