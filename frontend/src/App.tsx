import { ProductInfo } from './Product';
import { AccountEntry } from './AccountEntry';
import { useEffect, useRef, useState } from 'react';
import logoMark from './assets/logo-mark.png';
import { motion, MotionConfig, useReducedMotion } from 'motion/react';
import { Inbox } from './Inbox';
import { Projects } from './Board';
import { Folder, Mail, Boxes, CalendarDays, CheckCheck, FlaskConical, LayoutDashboard, LogOut, MessageSquare, Settings2, Sprout, Workflow } from 'lucide-react';
import { request, setSession, subscribe } from './api';
import type { Session } from './api';
import { Banner } from './ui';
import { Overview, Chat, Jobs, Approvals, Schedules, Memories, Pipelines, Evaluation, Settings } from './pages';
const navigation = [
  ['Overview', LayoutDashboard], ['Chat', MessageSquare], ['Inbox', Mail], ['Projects', Folder], ['Jobs', Boxes],
  ['Approvals', CheckCheck], ['Schedules', CalendarDays], ['Memory', Sprout],
  ['Pipelines', Workflow], ['Evaluation', FlaskConical], ['Settings', Settings2],
] as const;
export default function App() {
  const reduceMotion = useReducedMotion();
  const [session, updateSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true); const [error, setError] = useState('');
  const [tab, setTab] = useState('Overview'); const [status, setStatus] = useState('Connecting'); const [tick, setTick] = useState(0);
  const [compact,collapse]=useState(false);
  const [term,search]=useState('');
  const picker=useRef<HTMLDialogElement>(null);
  const matches=navigation.filter(([name])=>name.toLowerCase().includes(term.trim().toLowerCase()));
  function find(){search('');picker.current?.showModal();picker.current?.querySelector('input')?.focus();}
  useEffect(()=>{
    const shortcut=(e:KeyboardEvent)=>{
      if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='k' && !e.isComposing && picker.current){
        e.preventDefault();find();
      }
    };
    document.addEventListener('keydown',shortcut);
    return ()=>document.removeEventListener('keydown',shortcut);
  },[]);
  const main = useRef<HTMLElement>(null);
  function signedIn(value: Session) {setSession(value); updateSession(value); setError('');}
  useEffect(() => {
    let active = true;
    request<Session>('/auth/session').then(value => {if (active) signedIn(value);})
      .catch(e => {if (active && e.status !== 401) setError('Cannot reach your workspace. Check the service and retry.');})
      .finally(() => {if (active) setLoading(false);});
    const expire = () => {setSession(null); updateSession(null); setError('Your session ended. Sign in to continue.');};
    window.addEventListener('session-expired', expire);
    return () => {active = false; window.removeEventListener('session-expired', expire);};
  }, []);
  useEffect(() => {
    if (!session) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const stop = subscribe(() => {if (!timer) timer = setTimeout(() => {setTick(t => t + 1); timer = undefined;}, 500);}, setStatus);
    const poll = setInterval(() => {if (!document.hidden) setTick(t => t + 1);}, 15000);
    return () => {stop(); clearInterval(poll); clearTimeout(timer);};
  }, [session]);
  function navigate(next: string) {setTab(next); requestAnimationFrame(() => main.current?.querySelector<HTMLElement>('h1')?.focus());}
  async function logout() {
    try {await request('/auth/logout', 'POST'); setSession(null); updateSession(null); setTab('Overview'); setError('');}
    catch {setError('Could not sign out. Please retry while connected.');}
  }
  if (loading) return <div className="center"><span role="status">Opening your workspace...</span></div>;
  if (!session) return <div className="login-shell">
    <section className="login-story"><div className="brand"><img className="brand-mark" src={logoMark} alt=""/> toji<span className="small">WORKSPACE</span></div>
      <p className="eyebrow">A little structure. More possibility.</p><h1>Make room<br/>for your<br/><em>next idea.</em></h1>
      <p>Your agents, their work, and the decisions that stay yours. All in one considered space.</p>
      <div className="sculpture" aria-hidden="true"><i/><i/><i/><span>YOU · IDEAS · ACTION</span></div>
      <p className="small">Thoughtful automation. Human direction.</p>
    </section>
    <div><AccountEntry signedIn={signedIn} initialError={error}/><ProductInfo/></div>
  </div>;
  const props = {user: session.user, tick, navigate};
  const content = tab === 'Overview' ? <Overview {...props}/> : tab === 'Chat' ? <Chat {...props}/> : tab === 'Projects' ? <Projects {...props}/> : tab === 'Inbox' ? <Inbox {...props}/> : tab === 'Jobs' ? <Jobs {...props}/> : tab === 'Approvals' ? <Approvals {...props}/> : tab === 'Schedules' ? <Schedules {...props}/> : tab === 'Memory' ? <Memories {...props}/> : tab === 'Pipelines' ? <Pipelines {...props}/> : tab === 'Evaluation' ? <Evaluation {...props}/> : <Settings {...props}/>;
  return <MotionConfig reducedMotion="user"><a href="#workspace" className="skip">Skip to workspace</a><div className={compact?'app-shell compact':'app-shell'}>
    <aside className="sidebar"><div className="brand"><img className="brand-mark" src={logoMark} alt=""/> toji<span className="small">WORKSPACE</span></div>
      <div className="workspace-name"><span className="workspace-icon">P</span><div>Personal workspace<small>Private to your account</small></div></div>
      <p className="nav-label">YOUR WORKSPACE</p><nav aria-label="Main navigation">{navigation.map(([name, Icon]) => <button key={name} aria-label={compact?name:undefined} title={name} onClick={() => navigate(name)} aria-current={tab === name ? 'page' : undefined}><Icon size={18}/><span>{name}</span></button>)}</nav>
      <div className="sidebar-bottom"><div className="connection"><span className={status === 'Live' ? 'live-dot' : 'wait-dot'}/>{status} updates</div><div className="account"><span className="avatar">{session.user.username.slice(0, 1).toUpperCase()}</span><div>{session.user.username}<small>{session.user.role}</small></div><button title="Sign out" aria-label="Sign out" onClick={logout}><LogOut size={17}/></button></div></div>
    </aside><div className="workspace-body"><header className="topbar"><span>Workspace <span className="muted">/ {tab}</span></span><div className="desk-tools"><button className="fold" aria-expanded={!compact} onClick={()=>collapse(!compact)}>{compact?'Expand':'Collapse'} navigation</button>
      <button onClick={find} aria-keyshortcuts="Control+k">Jump to · Ctrl K</button></div>
      <dialog className="picker" ref={picker} aria-label="Jump to a workspace">
        <form onSubmit={e=>{e.preventDefault();if(matches[0]){picker.current?.close();navigate(matches[0][0]);}}}>
          <input aria-label="Find a workspace" placeholder="Search pages…" value={term} onChange={e=>search(e.target.value)}/>
          {matches.map(([name,Icon])=><button type="button" key={name} onClick={()=>{picker.current?.close();navigate(name);}}><Icon size={16}/>{name}</button>)}
          {!matches.length && <p>No matching pages</p>}<button type="button" onClick={()=>picker.current?.close()}>Close</button>
        </form>
      </dialog></header>
      <main id="workspace" ref={main}><Banner error={error}/><motion.div key={tab} initial={reduceMotion ? false : {opacity: 0, y: 6}} animate={{opacity: 1, y: 0}} transition={{duration: .18}}>{content}</motion.div></main>
      <footer>Toji · Personal workspace<span>Human approval stays at the center.</span></footer>
    </div></div></MotionConfig>;
}
