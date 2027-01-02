import { useState } from 'react';
import { useAction, useResource } from './hooks';
import { Banner } from './ui';
import type { Agent } from './api';

export type NodeStep={agent:string;condition:string;goal:string;otherwise:string;match:string;share_summary:boolean};
export function Steps({nodes,set,agents}:{nodes:NodeStep[];set:(steps:NodeStep[])=>void;agents:Agent[]}){
  const [sample,text]=useState('');
  const [failed,fail]=useState(false);
  function change(index:number,value:Partial<NodeStep>){
    set(nodes.map((node,i)=>i===index?{...node,...value}:node));
  }
  const path=nodes.reduce<string[]>((result,node,i)=>{
    const ok=i>0||!failed;
    const yes=node.condition==='failure'?!ok:ok&&(node.condition!=='contains'||sample.toLowerCase().includes(node.match.toLowerCase()));
    const goal=yes?node.goal:node.otherwise;
    return [...result,result.includes('Stop')?'Skipped':goal.trim()?node.agent+' → '+goal:'Stop'];
  },[]);
  return <div className="desk">
    {nodes.map((node,i)=><fieldset className="desk" key={i}>
      <legend>Then · Step {i+2}</legend>
      <div className="desk-tools">
        <label>When the previous step<select value={node.condition} onChange={e=>change(i,{condition:e.target.value})}>
          <option value="success">Succeeds</option><option value="failure">Fails</option><option value="contains">Succeeds and mentions…</option>
        </select></label>
        {node.condition==='contains' && <label>Match text<input value={node.match} maxLength={160} onChange={e=>change(i,{match:e.target.value})}/></label>}
        <label>Next agent<select value={node.agent} onChange={e=>change(i,{agent:e.target.value})}>{agents.map(a=><option key={a.id} value={a.id} disabled={!a.is_active}>{a.name}</option>)}</select></label>
        <button onClick={()=>set(nodes.filter((_,n)=>n!==i))}>Remove step</button>
      </div>
      <label>When matched<textarea value={node.goal} maxLength={2000} onChange={e=>change(i,{goal:e.target.value})}/></label>
      <label>Otherwise<textarea value={node.otherwise} maxLength={2000} placeholder="Leave empty to stop" onChange={e=>change(i,{otherwise:e.target.value})}/></label>
      <label><input type="checkbox" checked={node.share_summary} onChange={e=>change(i,{share_summary:e.target.checked})}/> Include up to 4,000 characters of previous output in this agent’s instructions. Its provider may receive that text.</label>
      <small>Requires review · {agents.find(a=>a.id===node.agent)?.gated_capabilities.join(', ')||'Any proposed external write'}</small>
    </fieldset>)}
    {nodes.length<5 && <button onClick={()=>set([...nodes,{agent:'general_chat_agent',condition:'success',match:'',goal:'',otherwise:'',share_summary:false}])}>Add conditional step</button>}
    {!!nodes.length && <details><summary>Simulate branches without running agents</summary>
      <label>Sample first result<input value={sample} onChange={e=>text(e.target.value)}/></label>
      <label><input type="checkbox" checked={failed} onChange={e=>fail(e.target.checked)}/> First step fails</label>
      <p>Later steps assume success and use the same sample text. No provider calls or writes.</p>
      <ol>{path.map((line,i)=><li key={i}>{line}</li>)}</ol>
    </details>}
  </div>;
}
type Run={id:string;agent:string;status:string;created_at:string;recoverable:boolean;waiting:boolean;result_json:string};
export function RunHistory({id,writable}:{id:string;writable:boolean}){
  const path='/schedules/'+id;
  const runs=useResource<Run[]>(path+'/history',[]);
  const action=useAction(runs.reload);
  return <section className="desk"><Banner error={runs.error||action.error} notice={action.notice}/>
    <button onClick={runs.reload}>Refresh history</button>
    {!runs.loading && !runs.data.length && <p>No runs yet.</p>}
    {runs.data.map(r=><details key={r.id}><summary>{new Date(r.created_at).toLocaleString()} · {r.agent} · {r.status}</summary>
      <p>Job {r.id}</p><pre style={{whiteSpace:'pre-wrap'}}>{r.result_json||'No result available'}</pre>
      {writable && r.status==='failed' && !!r.recoverable && <button disabled={action.busy} onClick={()=>{if(confirm('Check prior effects first. Retry only this failed step and continue its remaining steps?'))void action.act(path+'/recover/'+r.id);}}>Retry failed step</button>}
    </details>)}</section>;
}
