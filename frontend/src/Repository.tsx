import { useState } from 'react';
import { useAction } from './hooks';
import { Banner } from './ui';

type Issue={repo:string;issue_number:number;updated_at:string;title:string;body:string};
export function Repository({review}:{review:()=>void}){
  const [repo,change]=useState('');
  const [number,setNumber]=useState('');
  const [mode,select]=useState('issue');
  const [issue,setIssue]=useState<Issue>();
  const [log,display]=useState('');
  const [queued,done]=useState(false);
  const action=useAction();
  return <details className="panel desk"><summary>GitHub issues and workflow logs</summary>
    <form className="desk-tools" onSubmit={async e=>{
      e.preventDefault();display('');setIssue(undefined);done(false);
      if(mode==='issue'){
        const result=await action.act('/account/github/issue','POST',{repo,issue_number:Number(number)});
        if(result)setIssue(result as Issue);
      }else{
        const result=await action.act('/account/github/log','POST',{repo,job:Number(number)});
        if(result)display(String(result.text)+(result.truncated?'\nPreview limited to 128 KiB.':'')||'Empty log');
      }
    }}>
      <label>Repository<input required value={repo} onChange={e=>change(e.target.value)} placeholder="owner/repository"/></label>
      <label>Inspect<select value={mode} onChange={e=>{select(e.target.value);setNumber('');setIssue(undefined);display('');}}><option value="issue">Issue</option><option value="log">Workflow job log</option></select></label>
      <label>{mode==='issue'?'Issue number':'Job ID'}<input required type="number" min={1} value={number} onChange={e=>setNumber(e.target.value)}/></label>
      <button disabled={action.busy}>Load from GitHub</button>
    </form>
    <Banner error={action.error}/>
    {log && <><small>Private logs can contain sensitive data. Review before sharing.</small><pre style={{maxHeight:'24rem',overflow:'auto'}}>{log}</pre></>}
    {issue && <form className="desk" onSubmit={async e=>{
      e.preventDefault();
      if(await action.act('/account/github/propose','POST',issue)){done(true);setIssue(undefined);}
    }}>
      <strong>Editing {issue.repo} #{issue.issue_number}</strong>
      <label>Issue title<input required maxLength={256} value={issue.title} onChange={e=>setIssue({...issue,title:e.target.value})}/></label>
      <label>Description<textarea rows={8} maxLength={60000} value={issue.body} onChange={e=>setIssue({...issue,body:e.target.value})}/></label>
      <button disabled={action.busy||!issue.title.trim()}>Queue issue edit for approval</button>
    </form>}
    {queued && <button onClick={review}>Queued · Open approvals</button>}
  </details>;
}
