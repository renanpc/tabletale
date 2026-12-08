// Test-host-only audio source. Real PCM worklet and browser recording code run unchanged.
(() => {
 const status=document.createElement('aside');status.setAttribute('aria-label','Synthetic microphone fixture');status.style.cssText='position:fixed;bottom:0;left:0;right:0;padding:6px 16px;background:#243d39;color:white;font:12px system-ui;z-index:100';
 status.textContent='Browser test: synthetic local speech source; physical microphone is not used.';
 document.addEventListener('DOMContentLoaded',()=>document.body.appendChild(status));
 Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{
  const context=new AudioContext(),response=await fetch('/test-fixtures/gm.wav'),buffer=await context.decodeAudioData(await response.arrayBuffer());
  const source=context.createBufferSource();source.buffer=buffer;const destination=context.createMediaStreamDestination();source.connect(destination);await context.resume();source.start(context.currentTime+1.2);
  status.textContent='Synthetic microphone running: two-sentence local WAV through real browser audio capture.';
  for(const track of destination.stream.getTracks()){
   const stop=track.stop.bind(track);track.stop=()=>{stop();try{source.stop();}catch{}void context.close().catch(()=>{});status.textContent='Synthetic microphone stopped; capture tracks released.';};
  }
  return destination.stream;
 }});
})();
