import { useState } from 'react';
import type { Props } from './pages';
import { request } from './api';
import { Banner, PageHead } from './ui';
import './inbox.css';
import { Repository } from './Repository';

type List = {items:{id:string;snippet:string}[]; next?:string};
type Message = {sender:string;address:string;subject:string;date:string;text:string;files:string[];message_id:string};
type Thread = {messages:Message[];total:number};
const folders = [['Inbox','in:inbox'],['Unread','is:unread'],['Important','is:important'],['Starred','is:starred'],['Sent','in:sent']];

export function Inbox({navigate,user}:Props) {
  const [query,setQuery] = useState('in:inbox');
  const [list,setList] = useState<List>();
  const [active,setActive] = useState('');
  const [thread,setThread] = useState<Thread>();
  const [id,setId] = useState('');
  const [draft,setDraft] = useState('');
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const [queued,setQueued] = useState('');
  const [label,setLabel]=useState('STARRED');
  const [operation,setOperation]=useState('apply');
  const [labelQueued,setLabelQueued]=useState(false);
  const latest = thread?.messages.at(-1);
  async function run(fn:()=>Promise<void>) {
    setError(''); setBusy(true);
    try {await fn();} catch(e) {setError(e instanceof Error ? e.message : 'Gmail unavailable');}
    finally {setBusy(false);}
  }
  function search(q:string,page?:string) {
    void run(async()=>{
      const result = await request<List>('/account/mail/read','POST',{query:q,page});
      setList(result); setActive(q); setQuery(q);
    });
  }
  function open(threadId:string) {
    void run(async()=>{
      const result = await request<Thread>('/account/mail/read','POST',{thread:threadId});
      setLabelQueued(false); setId(threadId); setThread(result); setDraft(''); setQueued('');
    });
  }
  function propose() {
    if(!latest) return;
    void run(async()=>{
      const result = await request<{approval_id:string}>('/account/mail/propose','POST',{
        thread:id,message_id:latest.message_id,address:latest.address,subject:latest.subject,text:draft});
      setQueued(result.approval_id);
    });
  }
  return <><PageHead eyebrow="GMAIL" title="Inbox"><button onClick={()=>navigate('Settings')}>Connections</button></PageHead>
    {!thread && user.role!=='viewer' && <Repository review={()=>navigate('Approvals')}/>}
    <section className="panel mail-view" aria-busy={busy}>
      <Banner error={error}/>
      {busy && <p role="status">Working…</p>}
      {!thread ? <>
        <div className="mail-actions">{folders.map(([name,q])=><button key={q} disabled={busy} aria-pressed={active===q} onClick={()=>search(q)}>{name}</button>)}</div>
        <form className="mail-actions" onSubmit={event=>{event.preventDefault();search(query);}}>
          <input aria-label="Gmail search" value={query} maxLength={300} onChange={e=>setQuery(e.target.value)} placeholder="from:alex has:attachment"/>
          <button disabled={busy}>Search Gmail</button>
        </form>
        {!list ? <p>Choose a folder or search your connected Gmail account. Opening a message leaves it unread. Replies wait for your review.</p>
        : !list.items.length ? <p>No threads matched your search.</p> : <>
          <small>Results for {active || 'all mail'}</small>
          {list.items.map(item=><button className="mail-row" key={item.id} disabled={busy} onClick={()=>open(item.id)}>{item.snippet || 'Open thread'}</button>)}
          {list.next && <button disabled={busy} onClick={()=>search(active,list.next)}>Next page</button>}
        </>}
      </> : latest && <>
        <button disabled={busy} onClick={()=>{if(!draft || queued || confirm('Discard this unsaved reply?')) setThread(undefined);}}>Back to results</button>
        <h2>{latest.subject}</h2>
        <small>Showing the latest {thread.messages.length} of {thread.total} messages · Text previews up to 12,000 characters each</small>
        {thread.messages.map((m,i)=><details key={i} open={i===thread.messages.length-1}><summary>{m.sender} · {m.date}</summary><p>{m.text}</p>
        {m.files.length>0 && <small>Attachments · {m.files.join(', ')}</small>}</details>)}
        {user.role!=='viewer' && <details><summary>Organize this thread</summary>
          <p>Applies to every message currently in this thread. Connect Gmail labels in Settings first.</p>
          <div className="mail-actions">
          <select aria-label="Label change" value={operation} onChange={e=>setOperation(e.target.value)}><option value="apply">Apply</option><option value="remove">Remove</option></select>
          <select aria-label="Gmail label" value={label} onChange={e=>setLabel(e.target.value)}>{['STARRED','IMPORTANT','UNREAD','INBOX'].map(v=><option key={v}>{v}</option>)}</select>
          <button disabled={busy||labelQueued} onClick={()=>void run(async()=>{
            await request('/account/mail/label','POST',{thread:id,label,operation});setLabelQueued(true);
          })}>Queue label change</button></div>{labelQueued && <p role="status">Queued for approval. Gmail is unchanged.</p>}
        </details>}
        {queued ? <div role="status">Reply queued for review. No mail sent. <button onClick={()=>navigate('Approvals')}>Open approvals</button></div>
        : user.role!=='viewer' && (latest.address && latest.message_id ? <>
          <label>Reply to {latest.address}<textarea rows={6} value={draft} maxLength={100000} onChange={e=>setDraft(e.target.value)} placeholder="Write your reply…"/></label>
          <small>Subject · {latest.subject} · Unsaved until queued. Leaving this page discards the draft.</small>
          <button disabled={busy || !draft.trim()} onClick={propose}>Queue reply for approval</button>
        </> : <p>Gmail did not provide a usable recipient or message ID.</p>)}
      </>}
    </section></>;
}
