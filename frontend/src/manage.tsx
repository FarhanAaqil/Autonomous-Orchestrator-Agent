import { RunHistory } from './Steps';
import { Routine } from './Routine';
import { LocalApps } from './LocalApps';
import { confirmAction } from './confirmAction';
import { Pricing } from './Product';
import { useAction, useResource } from './hooks';
import { useEffect, useRef, useState } from 'react';
import type { Props } from './pages';
import type { Agent, Memory, Schedule } from './api';
import { request } from './api';
import { JobDetail } from './work';
import { Banner, Empty, Field, Form, Json, PageHead, Pill } from './ui';
export function Schedules({user, tick}: Props) {
  const list = useResource<Schedule[]>('/schedules', [], tick); const action = useAction(list.reload);
  const [history,inspect]=useState('');
  const [editing, setEditing] = useState<Schedule | null>(null);
  return <><PageHead eyebrow="MAKE SPACE FOR A ROUTINE" title="A rhythm for your work."/><Banner error={list.error || action.error} notice={action.notice}/>
    {user.role !== 'viewer' && <Routine reload={list.reload}/>}
    {user.role !== 'viewer' && <details className="panel" open={editing ? true : undefined}><summary>{editing ? 'Edit schedule' : 'Create a schedule'}</summary><Form key={editing?.id || 'new'} busy={action.busy} label={editing ? 'Save schedule' : 'Create paused schedule'} onSubmit={async f => {
      const body = {name: f.get('name'), agent: f.get('agent'), goal: f.get('goal'), cron_expr: f.get('cron'), timezone: f.get('timezone'), ...(editing ? {} : {is_active: false})};
      const result = await action.act('/schedules' + (editing ? '/' + editing.id : ''), editing ? 'PATCH' : 'POST', body); if (result) setEditing(null);
    }}><Field name="name" label="Schedule name" value={editing?.name}/><Field name="agent" label="Agent identifier" value={editing?.agent || 'general_chat_agent'}/><Field name="goal" label="Goal" value={editing?.goal}/><Field name="cron" label="Cron expression" value={editing?.cron_expr || '0 8 * * *'}/><Field name="timezone" label="Timezone" value={editing?.timezone || 'Asia/Kolkata'}/><p className="small">Example: 0 8 * * * means every day at 08:00 in the selected timezone.</p></Form>{editing && <button onClick={() => setEditing(null)}>Cancel editing</button>}</details>}
    <div className="card-list">{list.data.map(s => <article className="panel" key={s.id}><div className="section-title"><h2>{s.name}</h2><Pill value={s.is_active ? 'active' : 'paused'}/></div><p>{s.goal}</p>{s.steps?.map((step,i)=><p key={i}>↳ {step.agent} · {step.condition} {step.match} → {step.goal} · Otherwise {step.otherwise||'stop'}</p>)}
    <button onClick={()=>inspect(history===s.id?'':s.id)}>{history===s.id?'Close history':'Run history'}</button>
    {history===s.id && <RunHistory id={s.id} writable={user.role!=='viewer'}/>}<p className="small">{s.agent} · {s.cron_expr} · {s.timezone}<br/>Next: {s.next_run_at ? new Date(s.next_run_at).toLocaleString() : 'Not scheduled'}</p>{user.role !== 'viewer' && <div className="actions"><button disabled={action.busy} onClick={() => action.act('/schedules/' + s.id, 'PATCH', {is_active: !s.is_active})}>{s.is_active ? 'Pause' : 'Enable'}</button><button onClick={() => setEditing(s)}>Edit</button>{!s.steps?.length && <button disabled={action.busy} onClick={() => action.act('/schedules/' + s.id + '/run')}>Run once</button>}<button disabled={action.busy} onClick={async () => {if (await confirmAction('Delete schedule "' + s.name + '"?')) void action.act('/schedules/' + s.id, 'DELETE');}}>Delete</button></div>}</article>)}{!list.loading && !list.data.length && <Empty>No schedules yet. Start with one useful routine.</Empty>}</div></>;
}
export function Memories({user, tick}: Props) {
  const [offset, setOffset] = useState(0); const [pending, setPending] = useState(false); const [editing, setEditing] = useState<Memory | null>(null);
  const list = useResource<Memory[]>('/memory?limit=20&offset=' + offset + (pending ? '&pending_review=true' : ''), [], tick); const action = useAction(list.reload);
  return <><PageHead eyebrow="KEEP WHAT MATTERS" title="Your working memory."/><Banner error={list.error || action.error} notice={action.notice}/><p className="intro">Reviewed knowledge gives your agents context. Keep its source and meaning clear.</p>
    <label className="check"><input type="checkbox" checked={pending} onChange={e => {setPending(e.target.checked); setOffset(0);}}/>Show only memories awaiting review</label>
    {user.role !== 'viewer' && <details className="panel" open={editing ? true : undefined}><summary>{editing ? 'Edit memory' : 'Capture a memory'}</summary><Form key={editing?.id || 'new'} busy={action.busy} label="Save for review" onSubmit={async f => {const result = await action.act('/memory' + (editing ? '/' + editing.id : ''), editing ? 'PATCH' : 'POST', {key: f.get('key') || null, value: f.get('value'), pending_review: true, ...(editing ? {} : {kind: f.get('kind')})}); if (result) setEditing(null);}}>{!editing && <label>Kind<select name="kind"><option value="fact">Fact</option><option value="preference">Preference</option></select></label>}<Field label="Label" name="key" required={false} value={editing?.key || ''}/><label>Memory<textarea name="value" rows={4} defaultValue={editing?.value} required/></label></Form>{editing && <button onClick={() => setEditing(null)}>Cancel editing</button>}</details>}
    <div className="card-list">{list.data.map(m => <article className="panel" key={m.id}><div className="section-title"><h3>{m.key || m.kind}</h3><Pill value={m.pending_review ? 'pending' : 'reviewed'}/></div><p className="preserve">{m.value}</p>
    <p>{m.project || 'Personal'} · {m.expires_at ? 'Use until '+new Date(m.expires_at).toLocaleDateString() : 'No expiry'}</p>
    {user.role !== 'viewer' && <details><summary>Limit when Toji can recall this</summary>
    <p>Match the project name in Chat → Manage → Rename. Leave blank for personal memories. Expiry stops future recall and keeps this record for review.</p>
    <Form label="Save and review again" busy={action.busy} onSubmit={async f=>action.act('/memory/'+m.id+'/scope?project='+encodeURIComponent(String(f.get('project')))+'&days='+f.get('days'),'PUT')}>
    <input aria-label="Memory project" name="project" maxLength={80} defaultValue={m.project}/>
    <select aria-label="Recall duration" name="days"><option value="0">No expiry</option><option value="1">One day</option><option value="7">One week</option><option value="30">30 days</option></select>
    </Form></details>}<p className="small">Source conversation: {m.source_session_id || 'Manually recorded'}<br/>Updated {new Date(m.updated_at).toLocaleString()}</p>{user.role !== 'viewer' && <div className="actions">{m.pending_review && <button disabled={action.busy} onClick={() => action.act('/memory/' + m.id + '/confirm')}>Confirm reviewed memory</button>}<button onClick={() => setEditing(m)}>Edit</button><button disabled={action.busy} onClick={async () => {if (await confirmAction('Delete this memory?')) void action.act('/memory/' + m.id, 'DELETE');}}>Delete</button></div>}</article>)}</div>
    {!list.loading && !list.data.length && <Empty>No memories in this view.</Empty>}<div className="pager"><button disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous</button><span>Page {offset / 20 + 1}</span><button disabled={list.data.length < 20} onClick={() => setOffset(offset + 20)}>Next</button></div></>;
}
export function Pipelines(props: Props) {
  const [job, setJob] = useState(''); const action = useAction();
  return <><PageHead eyebrow="ONE IDEA. A SERIES OF STEPS." title="Build a little momentum."/><p className="intro">Start a coordinated workflow. Follow its queued job and review any proposals it creates.</p><div className="pipeline-grid">{[['research','Research','Explore a question and collect a grounded synthesis.'],['apply','Career','Prepare an application with a sequence of specialist agents.'],['publish','Publish','Develop and review content before any publication.']].map(([id, name, description], i) => <article className="panel" key={id}><span className="pipeline-number">0{i + 1}</span><h2>{name}</h2><p>{description}</p>{props.user.role !== 'viewer' && <Form busy={action.busy} label="Queue workflow" onSubmit={async f => {const result = await action.act('/pipeline/' + id, 'POST', {command: f.get('command')}); if (result) setJob(String(result.job_id));}}><Field label="Your brief" name="command"/></Form>}</article>)}</div><Banner error={action.error}/>{job && <JobDetail id={job} user={props.user} tick={props.tick}/>}</>;
}
export function Evaluation(props: Props) {
  const [offset, setOffset] = useState(0); const [job, setJob] = useState('');
  type Result = {eval_id: string; accuracy: number; total_commands: number; run_at: string; model_name: string; per_agent_json: string; confusion_matrix_json: string};
  const results = useResource<{runs: Result[]; total: number}>('/router/evals?limit=20&offset=' + offset, {runs: [], total: 0}, props.tick);
  const action = useAction(results.reload);
  return <><PageHead eyebrow="OBSERVE. LEARN. IMPROVE." title="Look at the evidence."/><p className="intro">Evaluations are saved runs, not a guarantee of future accuracy. Starting one queues provider work and may consume budget.</p><Banner error={results.error || action.error}/>
    {props.user.role !== 'viewer' && <button className="primary" disabled={action.busy} onClick={async () => {if (!await confirmAction('Queue a router evaluation? This may use model budget.')) return; const result = await action.act('/router/eval'); if (result) setJob(String(result.job_id));}}>Queue evaluation</button>}
    {job && <JobDetail id={job} user={props.user} tick={props.tick}/>}<div className="card-list">{results.data.runs.map(r => <article className="panel" key={r.eval_id}><div className="section-title"><h2>{(r.accuracy * 100).toFixed(1)}% accuracy</h2><small>{new Date(r.run_at).toLocaleString()}</small></div><p>{r.total_commands} commands ? {r.model_name}</p><details><summary>Per-agent measurements</summary><Json value={r.per_agent_json}/></details><details><summary>Confusion matrix</summary><Json value={r.confusion_matrix_json}/></details></article>)}</div>{!results.loading && !results.data.runs.length && <Empty>No saved evaluations yet.</Empty>}<div className="pager"><button disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous</button><span>{results.data.total} saved runs</span><button disabled={offset + 20 >= results.data.total} onClick={() => setOffset(offset + 20)}>Next</button></div></>;
}
export function Settings({user, tick}: Props) {
  const flags = useResource<{key: string; value: string}[]>('/system/flags', [], tick);
  const agents = useResource<Agent[]>('/agents', [], tick); const ready = useResource<Record<string, boolean>>('/ready', {}, tick);
  const action = useAction(() => {flags.reload(); agents.reload();});
  const resumeDialog = useRef<HTMLDialogElement>(null);
  const [passwordNotice, setPasswordNotice] = useState('');
  const paused = flags.data.find(f => f.key === 'kill_switch')?.value === 'on';
  return <><PageHead eyebrow="A WORKSPACE THAT WORKS FOR YOU" title="Stay in control."/><Banner error={flags.error || agents.error || action.error} notice={action.notice || passwordNotice}/>
    <AccountUsage tick={tick}/><Pricing/><PersonalConnections tick={tick}/><LocalApps/><AccountExport/><AccountRemoval/>
    <section className="panel"><h2>Service diagnostics</h2>{ready.error ? <p role="alert" className="banner error">A required service is unavailable. Check Docker Compose logs and retry.</p> : Object.entries(ready.data).map(([name, ok]) => <div className="list-row" key={name}><span>{name}</span><Pill value={ok ? 'ready' : 'unavailable'}/></div>)}<button onClick={ready.reload}>Check again</button></section>
    <section className="panel"><h2>Automation & budget</h2><p>Automation is currently <strong>{paused ? 'paused' : 'active'}</strong>. Pausing prevents new work; it cannot undo an external action already submitted.</p>{user.role === 'administrator' ? <><button disabled={action.busy || flags.loading || !!flags.error} className={paused ? 'primary' : ''} onClick={() => {
      if (paused) resumeDialog.current?.showModal();
      else void action.act('/system/kill-switch', 'POST', {on: true});
    }}>{paused ? 'Resume automation' : 'Pause automation'}</button>
    <dialog ref={resumeDialog} className="resume-dialog" aria-labelledby="resume-title" aria-describedby="resume-detail">
      <h2 id="resume-title">Resume automation?</h2>
      <p id="resume-detail">Queued work may start and use your model budget. External actions still need approval.</p>
      <div className="actions">
        <button onClick={() => resumeDialog.current?.close()}>Cancel</button>
        <button className="primary" disabled={!paused || flags.loading || !!flags.error || action.busy} onClick={() => {
          resumeDialog.current?.close();
          void action.act('/system/kill-switch', 'POST', {on: false});
        }}>Confirm resume</button>
      </div>
    </dialog>
    <Form busy={action.busy} label="Update daily budget" onSubmit={f => action.act('/system/budget', 'POST', {daily_budget_usd: Number(f.get('budget'))})}><Field label="Daily accounting budget (USD)" name="budget" type="number" value={flags.data.find(f => f.key === 'daily_budget_usd')?.value || '5'}/></Form></> : <p className="banner">Only administrators can change automation and budget settings.</p>}</section>
    <section className="panel"><h2>Agent availability</h2>{agents.data.map(a => <div className="list-row" key={a.id}><div><h3>{a.name}</h3><Pill value={a.is_active ? a.status : 'disabled'}/></div>{user.role === 'administrator' && <button disabled={action.busy} onClick={() => action.act('/agents/' + a.id, 'PATCH', {is_active: !a.is_active})}>{a.is_active ? 'Disable' : 'Enable'} {a.name}</button>}</div>)}</section>
    <section className="panel"><h2>Your password</h2><p>Changing your password signs out all sessions, including this one.</p><Form busy={action.busy} label="Change password" onSubmit={async f => {
      const result = await action.act('/auth/password', 'POST', {current_password: f.get('current'), new_password: f.get('next')});
      if (result) {setPasswordNotice('Password changed. Sign in again.'); await request('/auth/session').catch(() => {});}
    }}><Field label="Current password" name="current" type="password"/><Field label="New password (14+ characters)" name="next" type="password" minLength={14}/></Form></section>
    {user.role === 'administrator' && <Accounts/>}
  </>;
}
function Accounts() {
  type Account = {id: string; username: string; role: string; active: boolean};
  const list = useResource<Account[]>('/auth/users', []); const action = useAction(list.reload);
  return <section className="panel"><h2>Workspace accounts</h2><p className="small">Manage account access and administrative roles here. Public registration remains a separate launch setting.</p><Banner error={list.error || action.error} notice={action.notice}/><Form busy={action.busy} label="Create account" onSubmit={f => action.act('/auth/users', 'POST', {username: f.get('username'), password: f.get('password'), role: f.get('role')})}><Field label="New username" name="username"/><Field label="Initial password (14+ characters)" name="password" type="password" minLength={14}/><label>Role<select name="role"><option>viewer</option><option>operator</option><option>administrator</option></select></label></Form>
    {list.data.map(a => <div className="list-row" key={a.id}><div><h3>{a.username}</h3><Pill value={a.active ? a.role : 'disabled'}/></div><div className="actions"><label>Role for {a.username}<select value={a.role} disabled={action.busy} onChange={e => action.act('/auth/users/' + a.id, 'PATCH', {role: e.target.value, active: !!a.active})}><option>viewer</option><option>operator</option><option>administrator</option></select></label><button disabled={action.busy} onClick={() => action.act('/auth/users/' + a.id, 'PATCH', {role: a.role, active: !a.active})}>{a.active ? 'Disable' : 'Enable'} account</button>{a.active && <PlanEditor id={a.id} username={a.username}/>}</div></div>)}</section>;
}

function AccountUsage({tick}: {tick: number}) {
  type Summary = {plan: string; paid_until: string | null; expired: boolean; execution_mode: string; limits: Record<string, number>; usage: {day_utc: string; runs: number; tokens: number; monthly_runs: number; monthly_tokens: number; active_schedules: number; connected_accounts: number}};
  const account = useResource<Summary | null>('/account', null, tick);
  const preference = useAction(account.reload);
  const data = account.data;
  return <section className="panel"><h2>Your plan & usage</h2><Banner error={account.error}/>{account.loading && !data && <p role="status">Loading your account usage...</p>}{data && <>
    <Banner error={preference.error} notice={preference.notice}/><label>Execution mode<select value={data.execution_mode} disabled={preference.busy} onChange={async e => {const mode = e.target.value; if (mode === 'live' && !await confirmAction('Enable live actions? Each action still needs approval and your own provider connection. Existing pending proposals will be superseded.')) return; void preference.act('/account/execution-mode', 'PUT', {mode});}}><option value="simulation">Simulation</option><option value="live">Live actions</option></select></label><p className="small">Changing mode requires new proposals and fresh consent. Sending Gmail needs your own connection. Other publishing adapters remain unavailable.</p>
    <div className="section-title"><h3>{data.plan === 'pro' ? 'Pro' : 'Free'} plan</h3><Pill value={data.execution_mode}/></div>
    {data.expired && <p>Your paid period ended. Free plan limits now apply.</p>}
    {data.plan === 'pro' && data.paid_until && <p>Paid through {new Date(data.paid_until).toLocaleDateString()}.</p>}
    <p className="small">Daily usage resets at midnight UTC. Interrupted model calls retain their reservation until usage is known.</p>
    {([['Runs today', data.usage.runs, data.limits.runs_per_day], ['Model tokens today', data.usage.tokens, data.limits.daily_tokens], ['Model tokens this month', data.usage.monthly_tokens, data.limits.monthly_tokens], ['Active schedules', data.usage.active_schedules, data.limits.active_schedules], ['Connected accounts', data.usage.connected_accounts, data.limits.connected_accounts]] as const).map(([label, used, limit]) => <div className="list-row" key={label}><span>{label}</span><span>{used.toLocaleString()} / {limit.toLocaleString()}</span></div>)}
    <p className="small">Runs this month: {data.usage.monthly_runs}. Usage date: {data.usage.day_utc} (UTC). Plan changes require administrator confirmation.</p>
  </>}</section>;
}

type DesktopAuthorization = {
  authorize:(url:string)=>Promise<{code:string;state:string}|{cancelled:true}>;
  cancel:()=>void;
};
type Grant = {callback:string|null; scopes:string[]; reason:string|null};

function PersonalConnections({tick}: {tick: number}) {
  const desktop = (window as Window & {tojiDesktop?: DesktopAuthorization}).tojiDesktop;
  const mode = '?desktop=' + Boolean(desktop);
  type Connection = {provider:string;status:string;last_used_at:string|null};
  const list = useResource<Connection[]>('/account/connections', [], tick);
  const ready = useResource<Record<string,Grant>>('/account/connections/readiness'+mode,{},tick);
  const action = useAction(list.reload);
  const [waiting,setWaiting] = useState('');
  const [preview,setPreview] = useState<{provider:string;account:string;items:string[]}>();
  const [feedback,setFeedback] = useState('');
  const [problem,setProblem] = useState('');
  const [formVersion,setFormVersion] = useState(0);
  const providers = [['github','GitHub'],['gmail_read','Gmail reading'],['gmail_send','Gmail sending'],['gmail_modify','Gmail labels · optional read and modify permission'],
    ['calendar','Google Calendar (read only)'],['drive','Google Drive (metadata only)'],
    ['devto','DEV'],['hashnode','Hashnode'],['groq','Your Groq key']] as const;
  const busy = action.busy || Boolean(waiting);
  useEffect(() => () => desktop?.cancel(),[desktop]);
  async function authorize(id:string,label:string) {
    if (busy) return;
    setProblem('');setFeedback('');setPreview(undefined);setWaiting(label);
    try {
      const path = '/account/connections/'+id;
      const result = await request<{url:string}>(path+'/start'+mode,'POST');
      if (!desktop) {window.location.assign(result.url); return;}
      const response = await desktop.authorize(result.url);
      if ('cancelled' in response) {setFeedback('Sign-in cancelled or expired.');return;}
      await request(path+'/finish','POST',response);
      setFeedback(label+' connected.');list.reload();
    } catch (e) {setProblem((e as Error).message);}
    finally {setWaiting('');}
  }
  return <section className="panel">
    <div className="section-title"><h2>Your connections</h2>
      <button disabled={busy} onClick={() => {list.reload();ready.reload();}}>Check setup</button>
    </div>
    <p>Connections belong to your account. Gmail reading and sending require separate consent. Connecting an app never sends or publishes anything.</p>
    <Banner error={problem || list.error || ready.error || action.error} notice={feedback || action.notice}/>
    {waiting && <p role="status">Waiting for {waiting} in your browser. <button onClick={() => desktop?.cancel()}>Cancel sign-in</button></p>}
    {providers.map(([id,label]) => {
      const connection = list.data.find(c => c.provider===id);
      const grant = ready.data[id];
      const oauth = ['github','gmail_read','gmail_send','gmail_modify','calendar','drive'].includes(id);
      const connected = connection?.status === 'connected';
      const status = connected ? 'connected' : !oauth ? 'not connected' : !grant ? 'checking' : grant.reason ? 'setup required' : 'ready to connect';
      return <article key={id} className="panel">
        <div className="section-title"><h3>{label}</h3><Pill value={status}/></div>
        {grant && <><p className="small">Permissions · {grant.scopes.join(', ')}</p>
          {grant.callback && <p className="small">Registered callback · <code>{grant.callback}</code></p>}
          {grant.reason && <p>{grant.reason}</p>}</>}
        {connected && <><button disabled={busy} onClick={async () => {
          setFeedback(''); setProblem(''); setPreview(undefined);
          const data = await action.act('/account/connections/'+id+'/check');
          if (data && typeof data.account === 'string' && Array.isArray(data.items)) {
            setPreview({provider:id,account:data.account,items:data.items.filter(x => typeof x === 'string')});
          }
        }}>Check connection</button>
        {preview?.provider===id && <div role="status"><strong>{preview.account}</strong>
          <ul>{preview.items.map((item,index) => <li key={index}>{item}</li>)}</ul></div>}
        <p className="small">Last used · {connection?.last_used_at ? new Date(connection.last_used_at).toLocaleString() : 'Not used yet'}</p>
          <button disabled={busy} onClick={async () => {
            if (await confirmAction('Disconnect '+label+'? Future work will need a new connection.')) {
              setFeedback('');setPreview(undefined);setProblem('');await action.act('/account/connections/'+id,'DELETE');
            }
          }}>Disconnect {label}</button></>}
        {oauth && <button disabled={busy || !grant || Boolean(grant.reason)} onClick={() => void authorize(id,label)}>
          {connected ? 'Reconnect' : 'Connect'} {label}</button>}
        {!oauth && !connected && <Form key={formVersion} busy={busy} label={'Connect '+label} onSubmit={async f => {
          const result = await action.act('/account/connections/'+id,'PUT',{token:f.get('token')});
          if (result) setFormVersion(v => v+1);
        }}><Field label={label+' personal token'} name="token" type="password"/>
        <p className="small">Validated with the provider and encrypted at rest.</p></Form>}
      </article>;
    })}
    <p className="small">LinkedIn supports drafting only. Review your draft and publish it yourself.</p>
  </section>;
}

function PlanEditor({id, username}: {id: string; username: string}) {
  const [open, setOpen] = useState(false);
  return <><button onClick={() => setOpen(!open)}>{open ? 'Close plan details' : 'Plan & usage for ' + username}</button>{open && <PlanDetails id={id}/>}</>;
}
function PlanDetails({id}: {id: string}) {
  type Details = {plan: string; paid_until: string | null; usage: {runs: number; tokens: number; monthly_tokens: number}};
  const account = useResource<Details | null>('/account/users/' + id + '/summary', null);
  const action = useAction(account.reload);
  return <div className="panel"><Banner error={account.error || action.error} notice={action.notice}/>{account.data && <p>{account.data.plan} plan. Today: {account.data.usage.runs} runs, {account.data.usage.tokens} tokens. This month: {account.data.usage.monthly_tokens} tokens. Paid until: {account.data.paid_until || 'No paid period'}.</p>}
    <Form busy={action.busy} label="Confirm paid plan" onSubmit={f => action.act('/account/users/' + id + '/plan', 'PUT', {plan: 'pro', paid_until: new Date(String(f.get('until'))).toISOString()})}><Field name="until" label="Paid through (your local time)" type="datetime-local"/><p className="small">Confirm payment independently before granting access.</p></Form>
    <button disabled={action.busy} onClick={async () => {if (await confirmAction('Return this account to Free now?')) void action.act('/account/users/' + id + '/plan', 'PUT', {plan: 'free'});}}>Return to Free</button></div>;
}

function AccountExport() {
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  return <section className="panel"><h2>Your data</h2><p>Download your profile, conversations, jobs, approvals, schedules, memory and usage as JSON. Provider secrets and passwords are excluded. Keep the download private.</p><Banner error={error}/><button disabled={busy} onClick={async () => {
    setBusy(true); setError('');
    try {const data = await request('/account/export'); const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'})); const link = document.createElement('a'); link.href = url; link.download = 'toji-account.json'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);}
    catch (reason) {setError(reason instanceof Error ? reason.message : 'Export failed');}
    finally {setBusy(false);}
  }}>{busy ? 'Preparing your export...' : 'Export my data'}</button></section>;
}

function AccountRemoval() {
  const action = useAction();
  return <details className="panel"><summary>Delete my account</summary><p>This permanently removes your active account data, provider connections and stored vectors. It cannot undo actions already sent to external providers. Existing backup archives follow the operator's retention policy. Export your data first if you need a copy.</p><Banner error={action.error}/><Form busy={action.busy} label="Permanently delete my account" onSubmit={async f => {
    if (!await confirmAction('Permanently delete your account and active workspace data? This cannot be undone.')) return;
    const result = await action.act('/account/delete', 'POST', {password: f.get('password'), confirmation: f.get('confirmation')});
    if (result) window.location.reload();
  }}><Field name="password" type="password" label="Current password for deletion"/><Field name="confirmation" label="Type DELETE MY ACCOUNT"/></Form></details>;
}
