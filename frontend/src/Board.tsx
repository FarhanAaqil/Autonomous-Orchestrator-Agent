import { useState } from 'react';
import { useAction, useResource } from './hooks';
import { Banner, PageHead } from './ui';
import type { Props } from './pages';
import './board.css';

type Card = {id:string;title:string;project:string;body:string;kind:string;stage:string;due:string|null;favorite:number;revision:number};
const kinds=['Task','Note','Draft','Application','Reminder','Repository','Output','Instructions'];
const stages=['To do','Doing','Done'];
const path='/account/cards';
type Preview={items:{title:string;when:string;url:string}[];more:boolean};
function Feed({source}:{source:string}) {
  const feed=useResource<Preview>('/account/agenda/'+source,{items:[],more:false});
  return <div aria-live="polite"><Banner error={feed.error}/>
    {feed.loading ? 'Checking your connection…' : !feed.error && !feed.data.items.length && 'No matching items.'}
    {feed.data.items.map((item,i)=><p key={i}>
      <small>{item.when?.includes('T') ? new Date(item.when).toLocaleString() : item.when}</small>{' '}
      {item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a> : item.title}</p>)}
    {feed.data.more && <small>Showing the first {feed.data.items.length} items.</small>}
    <button onClick={feed.reload}>Refresh</button></div>;
}
export function Briefing({navigate}:{navigate:Props['navigate']}) {
  const cards=useResource<Card[]>(path,[]);
  const [source,select]=useState('');
  const open=cards.data.filter(c=>c.stage!=='Done');
  return <section className="panel desk"><h2>On your desk</h2><Banner error={cards.error}/>
    <div className="desk-tools">
      <button onClick={()=>navigate('Projects')}>{open.length} open cards · {open.filter(c=>c.kind==='Draft').length} drafts</button>
      <button onClick={()=>navigate('Inbox')}>Check Gmail</button>
      {[['calendar','Next 24 hours'],['calendar?days=7','Next 7 days'],['drive','Recent Drive files']].map(([key,title])=>
        <button key={key} aria-pressed={source===key} onClick={()=>select(source===key?'':key)}>{title}</button>)}
    </div>{source && <Feed key={source} source={source}/>}
    {!cards.loading && !cards.error && !open.length && <p>Start a project to keep drafts, notes and deadlines together. Connect accounts in Settings for live previews.</p>}
    {open.sort((a,b)=>(a.due||'z').localeCompare(b.due||'z')).slice(0,4).map(c=>
      <button key={c.id} onClick={()=>{sessionStorage.setItem('open-card',c.id);navigate('Projects');}}>{c.due || c.kind} · {c.project} / {c.title}</button>)}
  </section>;
}
export function Projects({user,navigate}:Props) {
  const cards=useResource<Card[]>(path,[]);
  const action=useAction(cards.reload);
  const [project,filter]=useState('');
  const [query,search]=useState('');
  const [calendar,toggle]=useState(false);
  const [id,edit]=useState(()=>sessionStorage.getItem('open-card')||'');
  const current=cards.data.find(c=>c.id===id);
  const writable=user.role!=='viewer';
  const visible=cards.data.filter(c=>(!project||project===c.project)&&[c.body,c.title,c.kind,c.project].join(' ').toLowerCase().includes(query.toLowerCase()));
  const groups=calendar ? [...new Set(visible.map(c=>c.due||'Unscheduled'))].sort() : stages;
  function choose(value:string) {sessionStorage.removeItem('open-card');edit(value);}
  return <><PageHead eyebrow="PERSONAL WORKSPACE" title="Projects">{writable && !id && <button className="primary" onClick={()=>choose('new')}>New card</button>}</PageHead>
    <Banner error={cards.error || action.error} notice={action.notice}/>
    {current || id==='new' ? <form className="panel desk" key={id} onSubmit={async e=>{
      e.preventDefault();const f=new FormData(e.currentTarget);
      const result=await action.act(current?path+'/'+id:path,current?'PUT':'POST',{
        title:f.get('title'),project:f.get('project'),body:f.get('body'),kind:f.get('kind'),stage:f.get('stage'),revision:current?.revision||0,favorite:f.has('favorite'),due:f.get('due')||null});
      if(result){choose('');filter(String(f.get('project')).trim());search('');}
    }}>
      <label>Project<input name="project" required maxLength={80} defaultValue={current?.project||project||'Personal'}/></label>
      <label>Title<input name="title" required maxLength={200} defaultValue={current?.title}/></label>
      <div className="desk-tools"><label>Type<select name="kind" defaultValue={current?.kind}>{kinds.map(k=><option key={k}>{k}</option>)}</select></label>
      <label>Stage<select name="stage" defaultValue={current?.stage}>{stages.map(k=><option key={k}>{k}</option>)}</select></label>
      <label>Due<input type="date" name="due" defaultValue={current?.due||''}/></label>
      <label><input name="favorite" type="checkbox" defaultChecked={!!current?.favorite}/> Favorite</label></div>
      <label>Working document<textarea name="body" rows={10} maxLength={30000} defaultValue={current?.body}/></label>
      <small>Cards stay in your account. Chat receives text only when you choose to copy it and send the message.</small>
      <div className="desk-tools"><button type="button" onClick={()=>choose('')}>Back without saving</button>
      {writable && <button className="primary" disabled={action.busy}>Save card</button>}
      {writable && current && <><button type="button" onClick={()=>{sessionStorage.setItem('toji-starter',current.title+'\n'+current.body);choose('');navigate('Chat');}}>Copy saved text to chat</button>
      <button type="button" disabled={action.busy} onClick={async()=>{if(confirm('Delete this card permanently?') && await action.act(path+'/'+id+'?revision='+current.revision,'DELETE'))choose('');}}>Delete card</button></>}</div>
    </form> : <>
      <div className="desk-tools"><input placeholder="Search cards" aria-label="Search cards" value={query} onChange={e=>search(e.target.value)}/>
      <select aria-label="Project filter" value={project} onChange={e=>filter(e.target.value)}><option value="">All projects</option>{[...new Set(cards.data.map(c=>c.project))].map(p=><option key={p}>{p}</option>)}</select>
      <button onClick={()=>toggle(!calendar)}>{calendar?'Board':'Due dates'}</button></div>
      {!cards.loading && !visible.length && <p>No matching cards. Create a task, application or draft to get started.</p>}
      <div className="desk-grid">{groups.map(group=><section key={group}><h2>{group}</h2>{visible.filter(c=>(calendar?c.due||'Unscheduled':c.stage)===group).map(c=>
        <article className="panel desk" key={c.id}><small>{c.favorite?'★ ':''}{c.project} · {c.kind}</small><button onClick={()=>choose(c.id)}>{c.title}</button><span>{c.body.slice(0,120)}</span><small>{c.due}</small>
        {writable && <select aria-label={'Move '+c.title} disabled={action.busy||cards.loading} value={c.stage} onChange={e=>void action.act(path+'/'+c.id,'PUT',{...c,stage:e.target.value})}>{stages.map(s=><option key={s}>{s}</option>)}</select>}</article>)}</section>)}</div>
    </>}
  </>;
}
