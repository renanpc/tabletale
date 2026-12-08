export function audioDevices(){try{return JSON.parse(localStorage.getItem('rpg:audio-devices')??'{}') as {input?:string;output?:string};}catch{return {};}}
export function microphoneConstraints():MediaStreamConstraints{const input=audioDevices().input;return {audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:false,...(input?{deviceId:{exact:input}}:{})}};}
export async function applyOutput(element:HTMLMediaElement){const sink=element as HTMLMediaElement&{setSinkId?:(id:string)=>Promise<void>};if(sink.setSinkId)await sink.setSinkId(audioDevices().output??'');}
