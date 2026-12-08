import {useEffect,useState} from 'react';
import {request} from '../api';
import {modelApi,type CloudAccess,type ModelCheck,type ModelConnection} from '../models';

export const usageKey=(row:ModelConnection,model:string)=>`${row.id}:${row.version}:${model}`;

export function CloudUsageGate({connection,model,language,onVerified}:{connection:ModelConnection;model:string;language:'en'|'pt-BR';onVerified:(key:string)=>void}){
 const [value,setValue]=useState<CloudAccess>(),[checking,setChecking]=useState(false),[testing,setTesting]=useState(false),[ack,setAck]=useState(false),[refresh,setRefresh]=useState(0),[error,setError]=useState('');
 const key=usageKey(connection,model),hasKey=connection.enabled&&connection.credential.present;
 useEffect(()=>{
  const abort=new AbortController();let expiry:ReturnType<typeof setTimeout>;onVerified('');setValue(undefined);setError('');setChecking(true);
  void modelApi.availability(connection,model,abort.signal).then(result=>{if(abort.signal.aborted)return;setValue(result);if(result.can_select){onVerified(key);expiry=setTimeout(()=>{onVerified('');setRefresh(v=>v+1);},Math.max(1,result.valid_for_seconds??0)*1000);}}).catch(e=>{if(!abort.signal.aborted)setError(String(e));}).finally(()=>{if(!abort.signal.aborted)setChecking(false);});
  return()=>{abort.abort();clearTimeout(expiry);onVerified('');};
 },[key,refresh,onVerified]);
 async function test(){
  if(!ack||testing)return;setTesting(true);setError('');onVerified('');
  try{const result=await request<ModelCheck>(`/api/model-connections/${connection.id}/test-reply`,undefined,'POST',{expected_version:connection.version,model,allow_billable:true,language},200000);if(result.state!=='ready')setError(result.detail);setRefresh(v=>v+1);}
  catch(e){setError(String(e));}finally{setTesting(false);setAck(false);}
 }
 return <section className="cloud-usage" aria-label="Cloud usage availability" aria-busy={checking||testing}>
  <strong>{checking?'Checking cloud usage…':value?.state==='available'?'Usage available':value?.state==='exhausted'?'No usage available':'Usage not verified'}</strong>
  <p className="field-hint" role="status">{testing?'Checking access with one neutral sample…':value?.detail??'Save stays disabled until usage or model access is verified.'}</p>
  {value?.balance_usd!==undefined&&<p>Remaining credits: ${value.balance_usd.toFixed(2)}</p>}
  {value?.session_remaining_percent!==undefined&&<p className="field-hint">Session: {value.session_remaining_percent}% remaining · Week: {value.weekly_remaining_percent}% remaining</p>}
  {error&&<p role="alert" className="error">{error}</p>}
  <button type="button" disabled={checking||testing||!hasKey} onClick={()=>setRefresh(v=>v+1)}>Check usage</button>
  {hasKey&&connection.provider!=='ollama'&&!value?.can_select&&<><label className="checkbox"><input type="checkbox" checked={ack} disabled={checking||testing} onChange={e=>setAck(e.target.checked)}/>Allow one small access test that may incur API charges</label><p className="field-hint">Uses neutral sample text. No NPC profile, campaign or audio is sent.</p><button type="button" disabled={!ack||checking||testing} onClick={()=>void test()}>Check access</button></>}
 </section>;
}
