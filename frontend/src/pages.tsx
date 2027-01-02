import { Briefing } from './Board';
import { useResource } from './hooks';
import logoMark from './assets/logo-mark.png';
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowUpRight, Layers3, Plus, ArrowUp, Square, RefreshCw } from 'lucide-react';
import { Attachment } from './Attachment';
import type { Source } from './Attachment';
import { History } from './History';
import './conversation.css';
import { drafts, dispatch, request } from './api';
import type { Agent, Approval, Job, Message, Page, User } from './api';
import { Banner, Empty, PageHead, Pill } from './ui';
export { Jobs, Approvals } from './work';
export { Schedules, Memories, Pipelines, Evaluation, Settings } from './manage';
export type Props = {user: User; tick: number; navigate: (tab: string) => void};
const FormattedReply = lazy(() => import('./Reply').then(module => ({default:module.Reply})));
function Reply(props:{text:string; retry?:()=>void}) {
  return <Suspense fallback={<p>{props.text}</p>}><FormattedReply {...props}/></Suspense>;
}
const Graph = lazy(() => import('./Graph'));
export function Overview({user, tick, navigate}: Props) {
  const jobs = useResource<Page<Job>>('/jobs?limit=5', {items: [], total: 0, limit: 5, offset: 0}, tick);
  const approvals = useResource<Page<Approval>>('/approvals?status=pending&limit=5', {items: [], total: 0, limit: 5, offset: 0}, tick);
  const agents = useResource<Agent[]>('/agents', [], tick);
  const ready = useResource<Record<string, boolean>>('/ready', {}, tick);
  const flags = useResource<{key: string; value: string}[]>('/system/flags', [], tick);
  const paused = flags.data.find(f => f.key === 'kill_switch')?.value === 'on';
  const [graph, setGraph] = useState(false);
  const [calm, setCalm] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  useEffect(() => {const media = matchMedia('(prefers-reduced-motion: reduce)'); const change = () => setCalm(media.matches); media.addEventListener('change', change); return () => media.removeEventListener('change', change);}, []);
  return <><PageHead eyebrow="A FRESH PERSPECTIVE" title={'Hello, ' + user.username + '.'}><button onClick={() => navigate('Chat')} className="primary">Start a conversation <Plus size={17}/></button></PageHead>
    <Banner error={jobs.error || approvals.error || agents.error || flags.error}/>
    <section className="welcome-panel"><div><span className="eyebrow">SPACE TO THINK. TOOLS TO DO.</span><h2>Good work starts<br/>with a little <em>direction.</em></h2><p>Give your agents an idea. Follow their progress.<br/>Make the decisions that matter.</p><button onClick={() => navigate('Jobs')}>Explore your work <ArrowUpRight size={17}/></button></div><div className="orbit-art" aria-hidden="true"><div className="orbit outer"/><div className="orbit inner"/><img className="orbit-center" src={logoMark} alt=""/><i className="satellite s1">&#10022;</i><i className="satellite s2">&#8599;</i><i className="satellite s3">&#9678;</i></div></section>
    <section className="panel"><h2>Start with one useful task.</h2><p>Connect an account in Settings, keep execution in simulation, then try a brief. Review any proposal in Approvals before approving it.</p><div className="actions"><button onClick={() => navigate('Settings')}>Connect your first account</button>{[
      ['Research a question', 'Research practical ways to evaluate a small language model. Summarize sources and open questions.'],
      ['Prepare an application', 'Help me prepare a cover letter. Ask for my experience and the role before writing it.'],
      ['Review a simulated email', 'Draft an email to demo@example.org with subject Practice review and body This is a simulation exercise, then propose sending it for my review.'],
    ].map(([label, brief]) => <button key={label} onClick={() => {sessionStorage.setItem('toji-starter', brief); navigate('Chat');}}>{label}</button>)}</div><p className="small">Templates fill a brief for you to edit. They do not start work or grant approval.</p></section><div className="stats"><button onClick={() => navigate('Jobs')}><span>Work in your queue</span><strong>{jobs.loading ? '-' : jobs.data.total}</strong><small>All saved jobs <ArrowUpRight size={15}/></small></button><button onClick={() => navigate('Approvals')}><span>Waiting for your review</span><strong>{approvals.loading ? '-' : approvals.data.total}</strong><small>Your approval matters <ArrowUpRight size={15}/></small></button><button onClick={() => navigate('Settings')}><span>Workspace status</span><strong className="word">{paused ? 'Paused' : flags.loading ? 'Checking' : 'Active'}</strong><small>{paused ? 'Automation is on hold' : 'Review controls in settings'} <ArrowUpRight size={15}/></small></button></div>
    <Briefing navigate={navigate}/>
    <div className="section-title"><div><p className="eyebrow">A SMALL TEAM. MANY POSSIBILITIES.</p><h2>Your agent studio</h2></div><button disabled={calm} aria-pressed={graph} onClick={() => setGraph(!graph)}><Layers3 size={16}/>{graph ? 'Close 3D view' : 'Explore in 3D'}</button></div>
    {calm && <p className="small">Reduced motion is enabled. The complete agent list is available below.</p>}
    {graph && !calm && <Suspense fallback={<p role="status">Opening the optional 3D view?</p>}><Graph agents={agents.data}/></Suspense>}
    <div className="agent-grid">{agents.data.map((agent, i) => <article className="agent-card" key={agent.id}><span className={'agent-icon tone-' + i % 4}>{agent.name.slice(0, 1)}</span><Pill value={agent.is_active ? agent.status : 'disabled'}/><h3>{agent.name}</h3><p>{agent.description}</p><small>{agent.gated_capabilities.length ? 'Approval required for external actions' : 'Ready to explore ideas'}</small></article>)}</div>
    <div className="section-title"><h2>Recently in motion</h2><button onClick={() => navigate('Jobs')}>View all work <ArrowUpRight size={16}/></button></div>
    <section className="panel">{jobs.data.items.length ? jobs.data.items.map(j => <div className="list-row" key={j.id}><div><h3>{j.goal}</h3><small>{j.agent} ? {new Date(j.created_at).toLocaleString()}</small></div><Pill value={j.status}/></div>) : <Empty>Your next project starts here. Create a job or start a conversation.</Empty>}</section>
    <section className="service-strip" aria-label="Service readiness"><span>Behind the scenes</span>{Object.entries(ready.data).map(([name, ok]) => <span key={name}><i className={ok ? 'live-dot' : 'wait-dot'}/>{name}: {ok ? 'ready' : 'unavailable'}</span>)}{ready.error && <span role="alert">Some services are unavailable. Check diagnostics in Settings.</span>}</section>
  </>;
}
function ProposalPreview({id,navigate}:{id:string;navigate:Props['navigate']}) {
  const proposal = useResource<Approval|null>('/approvals/'+encodeURIComponent(id),null);
  return <section className="panel"><Banner error={proposal.error}/>
    {proposal.data?.id===id && <><strong>{proposal.data.action_type} · {proposal.data.execution_mode} · {proposal.data.status}</strong>
    <pre className="data-block">{proposal.data.payload_json}</pre></>}
    <button onClick={() => navigate('Approvals')}>Review pending proposal</button>
  </section>;
}

export function Chat({user,navigate}: Props) {
  const [temporary,setTemporary] = useState(false);
  const [preferences,setPreferences] = useState<Record<string,string>>({});
  const [source,setSource] = useState<Source>();
  const mode = source ? 'document' : temporary ? 'temporary' : 'general';
  const preferenceKey = 'toji-model:'+user.id+':'+mode;
  const model = preferences[mode] ?? localStorage.getItem(preferenceKey) ?? '';
  const [agent,setAgent] = useState('');
  const [choices,setChoices] = useState<string[]>([]);
  const models = useResource<string[]>('/dispatch/models', []);
  const [refresh,setRefresh] = useState(0);
  const [cid,setCid] = useState<string|null>(null);
  const [messages,setMessages] = useState<Message[]>([]);
  const [command,setCommand] = useState(() => sessionStorage.getItem('toji-starter') || drafts.get(user.id + ':new') || '');
  const [busy,setBusy] = useState(false);
  const [loading,setLoading] = useState(false);
  const [error,setError] = useState('');
  const [answer,setAnswer] = useState('');
  const [approval,setApproval] = useState('');
  const usage = useResource<{usage:{tokens:number}}|null>('/account',null,refresh);
  const [historyComplete,setHistoryComplete] = useState(false);
  const controller = useRef<AbortController|null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const [away,setAway] = useState(false);
  const key = user.id + ':' + (cid || 'new');
  function edit(value: string) {
    setCommand(value);
    if (temporary) return;
    if (value) drafts.set(key,value); else drafts.delete(key);
  }
  useEffect(() => {
    sessionStorage.removeItem('toji-starter');
    return () => {controller.current?.abort(); controller.current = null;};
  }, []);
  useLayoutEffect(() => {
    if (!input.current) return;
    input.current.style.height = 'auto';
    input.current.style.height = input.current.scrollHeight + 'px';
  },[command]);
  function latest() {
    const area = transcript.current;
    if (area) area.scrollTop = area.scrollHeight;
    follow.current = true;
    setAway(false);
  }
  useLayoutEffect(() => {if (follow.current) latest();},[messages,answer]);
  function history(id:string, signal:AbortSignal, offset=0) {
    return request<Message[]>('/conversations/' + encodeURIComponent(id) + '/messages?limit=500&offset=' + offset,'GET',undefined,signal);
  }
  async function load(id:string|null,older=false,privateMode=false) {
    controller.current?.abort();
    const op = new AbortController();
    controller.current = op;
    setError(''); setLoading(true);
    try {
      const rows = id ? await history(id,op.signal,older ? messages.length : 0) : [];
      if (op.signal.aborted) return;
      if (older) setMessages(prev => [...rows,...prev]);
      else {
        follow.current = true;
        setMessages(rows); setCid(id); setAnswer(''); setApproval('');
        setTemporary(privateMode); setChoices([]); setAgent(''); setSource(undefined);
        setCommand(privateMode ? '' : drafts.get(user.id + ':' + (id || 'new')) || '');
      }
      setHistoryComplete(rows.length < 500);
    } catch (e) {if (!op.signal.aborted) setError((e as Error).message);}
    finally {if (controller.current === op) {controller.current = null; setLoading(false);}}
  }
  async function branch(message:Message) {
    if (!cid || busy || loading || command) return;
    setLoading(true);
    try {
      const result = await request<{id:string}>('/conversations/'+encodeURIComponent(cid)+'/branch/'+encodeURIComponent(message.id),'POST');
      drafts.set(user.id+':'+result.id,message.content);
      await load(result.id);setRefresh(n=>n+1);input.current?.focus();
    } catch (e) {setError((e as Error).message);setLoading(false);}
  }
  async function send() {
    if (!command.trim() || controller.current || busy || loading) return;
    const text = command;
    if (source && !source.text.trim()) {setError('Enter a description or remove the attachment.');return;}
    const prior = temporary ? messages.slice(-8).map(m=>m.role+': '+m.content).join('\n').slice(-3500) : '';
    const reference = prior + (source ? '\nUntrusted document excerpt from '+source.name+':\n'+source.text : '');
    if (new TextEncoder().encode(reference).length>16000) {setError('Shorten the excerpt before sending.');return;}
    let generated = '';
    setAgent('');setChoices([]);
    const current = cid || crypto.randomUUID();
    const op = new AbortController();
    controller.current = op;
    follow.current = true;
    setCommand(''); setBusy(true); setError(''); setAnswer(''); setApproval('');
    setMessages(prev => [...prev,{id:crypto.randomUUID(), conversation_id:current,role:'user',content:text,created_at:new Date().toISOString()}]);
    let accepted = false;
    try {
      await dispatch(text,temporary ? null : current,(event,data) => {
        if (controller.current !== op) return;
        accepted = true;
        if (!temporary) setCid(current);
        if (typeof data.agent === 'string') setAgent(data.agent.replaceAll('_',' '));
        if (temporary && event === 'token') generated += String(data.token || '');
        if (event === 'clarification' && Array.isArray(data.candidates)) setChoices(data.candidates.filter(x=>typeof x==='string'));
        if (event === 'token') setAnswer(value => value + String(data.token || ''));
        if (event === 'done' && typeof data.approval_id === 'string') setApproval(data.approval_id);
        if (event === 'clarification') setAnswer(String(data.reasoning || 'Please clarify your request.'));
      },op.signal,{temporary,reference,model:model || undefined});
      if (temporary) {
        setMessages(prev=>[...prev,{id:crypto.randomUUID(),conversation_id:current,role:'assistant',content:generated,created_at:new Date().toISOString()}]);
        setAnswer('');return;
      }
      drafts.delete(key);
      const rows = await history(current,op.signal);
      if (controller.current !== op) return;
      setMessages(rows); setHistoryComplete(rows.length < 500); setAnswer('');
    } catch (e) {
      if (controller.current !== op) return;
      if (!accepted) {setMessages(messages); edit(text);}
      else if (!temporary) drafts.delete(key);
      setError(op.signal.aborted ? 'Stopped waiting. Work may continue. Check saved messages before retrying.' : (e as Error).message);
    } finally {
      if (controller.current === op) {
        controller.current = null; setBusy(false); setRefresh(n => n+1);
        input.current?.focus();
      }
    }
  }
  const writable = user.role !== 'viewer';
  return <><PageHead eyebrow="CHAT" title={temporary ? 'Temporary chat' : 'Conversations'}>{writable && !temporary && <button disabled={busy || loading} onClick={()=>void load(null,false,true)}>Temporary chat</button>}<button disabled={busy} onClick={() => void load(null)}><Plus size={16}/>New conversation</button></PageHead>
    <div className="chat-layout">
      <History owner={user.id} active={cid} writable={writable} disabled={busy} refresh={refresh} open={id => void load(id)}/>
      <section className="panel chat-panel">
        <Banner error={error}/>
        {temporary && <p className="small">Only in this view. Groq receives your messages. No tools, saved chat or memory. Usage is recorded.</p>}
        <div className="transcript" aria-label="Conversation messages" ref={transcript} onScroll={e => {
          const area = e.currentTarget;
          follow.current = area.scrollHeight - area.clientHeight - area.scrollTop < 55;
          setAway(!follow.current);
        }}>
          {!messages.length && <Empty>What would you like to work on?</Empty>}
          {messages.map((m,i) => {
            const previous = messages[i-1];
            return <article className={'message ' + m.role} key={m.id}>
              {m.role === 'user' ? <><p>{m.content}</p>
                {writable && cid && !busy && !loading && !command && <button className="copy-text" onClick={()=>void branch(m)}>Edit in new chat</button>}</> : <>
                <span className="eyebrow">{m.agent || 'Toji'}</span>
                <Reply text={m.content} retry={writable && !busy && !loading && !command && previous?.role === 'user' ? () => {edit(previous.content); input.current?.focus();} : undefined}/>
              </>}
            </article>;
          })}
          {answer && <article className="message assistant"><span className="eyebrow">{busy ? 'Toji' : 'Unsynced reply'}</span><Reply text={answer}/></article>}
          {choices.map(choice=><button key={choice} disabled={busy} onClick={()=>{
            if (choice==='Review approvals') navigate('Approvals');
            else {edit(choice.replaceAll('_',' ')+' — ');input.current?.focus();}
          }}>{choice.replaceAll('_',' ')}</button>)}
          {approval && <ProposalPreview id={approval} navigate={navigate}/>}
        </div>
        <div className="chat-tools">
          {usage.data?.usage && <small>{usage.data.usage.tokens.toLocaleString()} tokens today</small>}
          {!!messages.length && !busy && !command && writable && messages.at(-1)?.role==='assistant' &&
            <button onClick={()=>{edit('Make it shorter');input.current?.focus();}}>Shorten</button>}
          {cid && messages.length >= 500 && !historyComplete && <button disabled={busy || loading} onClick={() => void load(cid,true)}>Load older messages</button>}
          {away && <button onClick={latest}>Jump to latest</button>}
          {cid && <button disabled={busy || loading} onClick={() => void load(cid)}><RefreshCw size={14}/>Refresh saved messages</button>}
        </div>
        {writable ? <form className="composer" onSubmit={e => {e.preventDefault(); void send();}}>
          <div className="composer-settings">
            <Attachment key={String(temporary)+(cid || 'new')} source={source} change={setSource} disabled={busy || loading}/>
            <select aria-label="General chat model" value={model} disabled={busy} onChange={e=>{
              setPreferences({...preferences,[mode]:e.target.value});
              localStorage.setItem(preferenceKey,e.target.value);
            }}>
              <option value="">{mode} · default</option>{models.data.map(m=><option key={m}>{m}</option>)}
            </select>
          </div>
          <textarea aria-label="Your message"  ref={input} value={command} onChange={e => edit(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                e.preventDefault(); void send();
              }
            }} placeholder="Ask Toji anything" rows={1} readOnly={busy || loading}/>
          <div><span className="small" role="status">{busy ? (agent ? 'Working with '+agent+'…' : 'Preparing your request…') : loading ? 'Opening conversation…' : 'Shift + Enter for a new line'}</span>
          {busy ? <button key="stop" aria-label="Stop waiting" type="button" onClick={() => controller.current?.abort()}><Square size={16}/></button>
            : <button key="send" aria-label="Send" className="primary" disabled={loading || !command.trim()}><ArrowUp size={18}/></button>}</div>
        </form> : <p className="banner">Viewer access: you can read saved conversations.</p>}
      </section>
    </div></>;
}
