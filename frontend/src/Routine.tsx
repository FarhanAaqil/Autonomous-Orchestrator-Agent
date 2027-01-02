import { Steps } from './Steps';
import type { NodeStep } from './Steps';
import { useState } from 'react';
import { useAction, useResource } from './hooks';
import type { Agent } from './api';
import { Banner } from './ui';

const templates=[
  ['Morning briefing','email_agent','Check inbox and summarize unread mail for my morning briefing.'],
  ['Repository digest','github_agent','Review commits for owner/repository'],
  ['Priority mail','email_agent','Check inbox for unread mail and list time-sensitive subjects.'],
  ['Project report','general_chat_agent','Produce a concise project report using these supplied notes: '],
  ['Meeting preparation','general_chat_agent','Prepare questions for this agenda: '],
  ['Research alert','research_agent','Search papers about '],
  ['Application review','career_agent','Compare the resume and job description below. Identify missing evidence. '],
  ['Unfinished tasks','general_chat_agent','Prioritize unfinished tasks from this list: '],
];
const days=[['mon-fri','Weekdays'],['*','Every day'],['mon','Mondays'],['fri','Fridays'],['sat,sun','Weekends']];
export function Routine({reload}:{reload:()=>void}) {
  const agents=useResource<Agent[]>('/agents',[]);
  const action=useAction(reload);
  const [name,title]=useState(templates[0][0]);
  const [goal,describe]=useState(templates[0][2]);
  const [agent,assign]=useState(templates[0][1]);
  const [time,clock]=useState('08:00');
  const [day,repeat]=useState('mon-fri');
  const [zone,localize]=useState(Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC');
  const [steps,setSteps]=useState<NodeStep[]>([]);
  const [idea,write]=useState('');
  const [preview,show]=useState('');
  const [hour,minute]=time.split(':').map(Number);
  const selected=agents.data.find(a=>a.id===agent || a.id+'_agent'===agent);
  const body={steps,name,goal,agent:selected?.id||agent,timezone:zone,cron_expr:minute+' '+hour+' * * '+day,is_active:false};
  const key=JSON.stringify(body);
  const ready=steps.every(n=>n.goal.trim()&&(n.condition!=='contains'||n.match.trim())&&agents.data.some(a=>a.id===n.agent&&a.is_active)) && !!(selected?.is_active && name.trim() && goal.trim() && time && zone && !goal.includes('owner/repository'));
  function apply(index:number) {
    const [label,who,task]=templates[index];title(label);assign(who);describe(task);show('');
  }
  function interpret(){
    const lower=idea.toLowerCase();
    apply(/repo|commit/.test(lower)?1:/mail|inbox/.test(lower)?2:/research|paper/.test(lower)?5:/interview|resume/.test(lower)?6:/meeting/.test(lower)?4:/task/.test(lower)?7:0);
    repeat(/weekend/.test(lower)?'sat,sun':/daily|every day/.test(lower)?'*':'mon-fri');
    const m=lower.match(/\bat (\d{1,2})(?::([0-5]\d))?\s*(am|pm)?\b/);
    if(m && Number(m[1])<24)clock(String(m[3]? Number(m[1])%12+(m[3]==='pm'?12:0):Number(m[1])).padStart(2,'0')+':'+(m[2]||'00'));
    describe(idea);
  }
  return <details className="panel"><summary>Design a routine</summary>
    <div className="desk">
      <label>Describe a routine<input value={idea} onChange={e=>write(e.target.value)} placeholder="Check my inbox every weekday at 8 am"/></label>
      <button disabled={!idea.trim()} onClick={interpret}>Suggest settings</button>
      <small>Suggestions recognize common topics, daily or weekday schedules and times. Review each setting before saving.</small>
      <div className="desk-tools">{templates.map(([label],i)=><button key={label} onClick={()=>apply(i)}>{label}</button>)}</div>
      <label>Routine name<input maxLength={100} value={name} onChange={e=>title(e.target.value)}/></label>
      <div className="desk-grid"><fieldset className="desk"><legend>1 · Trigger</legend>
        <label>Repeat<select value={day} onChange={e=>repeat(e.target.value)}>{days.map(([value,text])=><option key={value} value={value}>{text}</option>)}</select></label>
        <label>Local time<input type="time" value={time} onChange={e=>clock(e.target.value)}/></label>
        <label>Time zone<input value={zone} onChange={e=>localize(e.target.value)}/></label></fieldset>
      <fieldset className="desk"><legend>2 · Work</legend>
        <label>Run with<select value={selected?.id||''} onChange={e=>assign(e.target.value)}><option value="">Choose an agent</option>{agents.data.map(a=><option disabled={!a.is_active} key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        <label>Instructions<textarea rows={5} value={goal} onChange={e=>describe(e.target.value)}/></label>
        {goal.includes('owner/repository') && <small>Replace owner/repository with your GitHub project.</small>}</fieldset>
      <fieldset className="desk"><legend>3 · Review</legend>
        <p>{days.find(d=>d[0]===day)?.[1]} at {time} · {zone} → {selected?.name} → Jobs</p>
        <small>Review required for {selected?.gated_capabilities.join(', ')||'any proposed external writes'}. Live runs may use provider credits.</small>
        <button disabled={!ready||action.busy} onClick={async()=>{
          const result=await action.act('/schedules/preview','POST',body);
          if(result)show(key+'|'+String(result.next));
        }}>Preview timing</button>
        {preview.startsWith(key+'|') && <><p>Next if enabled · {new Date(preview.slice(key.length+1)).toLocaleString()} on this device. No work executed. {steps.length+1} steps. Provider access is checked at runtime.</p>
        <button className="primary" disabled={!ready||action.busy} onClick={async()=>{if(await action.act('/schedules','POST',body))show('saved');}}>Save paused routine</button></>}
        {preview==='saved' && <p role="status">Saved paused. Enable it below when ready.</p>}
      </fieldset></div><Steps nodes={steps} set={setSteps} agents={agents.data}/><Banner error={agents.error||action.error}/>
    </div></details>;
}
