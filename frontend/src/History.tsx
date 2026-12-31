import { useEffect, useRef, useState } from 'react';
import { drafts, request } from './api';
import type { Conversation } from './api';
import { useResource } from './hooks';
import { Banner } from './ui';

type Props = {
  owner:string; active:string|null; writable:boolean; disabled:boolean;
  refresh:number; open:(id:string|null) => void;
};

export function History({owner,active,writable,disabled,refresh,open}:Props) {
  const [search,setSearch] = useState('');
  const [archived,setArchived] = useState(false);
  const [offset,setOffset] = useState(0);
  const [selected,setSelected] = useState<string[]>([]);
  const [error,setError] = useState('');
  const [saving,setSaving] = useState(false);
  const [rename,setRename] = useState<Conversation>();
  const [targets,setTargets] = useState<string[]>([]);
  const dialog = useRef<HTMLDialogElement>(null);
  const result = useResource<Conversation[]>('/conversations?limit=31&offset='+offset+'&archived='+archived+'&search='+encodeURIComponent(search),[],refresh);
  const rows = result.data.slice(0,30);
  const locked = saving || disabled || result.loading;
  useEffect(() => {
    if (targets.length || rename) dialog.current?.showModal();
    else dialog.current?.close();
  },[targets,rename]);
  function dismiss() {setTargets([]); setRename(undefined); setError('');}
  async function change(ids:string[], patch?:Partial<Conversation>) {
    if (locked) return;
    setSaving(true); setError('');
    const failed:string[] = [];
    let reason = '';
    for (const id of ids) {
      try {
        await request('/conversations/'+encodeURIComponent(id),patch ? 'PATCH' : 'DELETE',patch);
        if (!patch) drafts.delete(owner+':'+id);
        if (active === id && (!patch || patch.archived !== undefined)) open(null);
      } catch (e) {failed.push(id); reason = (e as Error).message;}
    }
    setSelected([]); setSaving(false); result.reload();
    if (!failed.length) dismiss();
    else {
      if (!patch) setTargets(failed);
      setError(failed.length+' could not be saved. '+reason);
    }
  }
  const group = (c:Conversation) => c.pinned ? 'Pinned' : new Date(c.updated_at).toLocaleDateString();
  return <aside className="panel conversation-list">
    <h3>{archived ? 'Archived' : 'Your conversations'}</h3>
    <input type="search" aria-label="Search titles" placeholder="Search titles" maxLength={120} value={search}
      onChange={e => {setSearch(e.target.value);setOffset(0);setSelected([]);}}/>
    <button onClick={() => {setArchived(!archived);setOffset(0);setSelected([]);}}>{archived ? 'Back to chats' : 'View archive'}</button>
    <Banner error={result.error || (!rename && !targets.length ? error : '')}/>
    {selected.length > 0 && <button disabled={locked} onClick={() => setTargets(selected)}>Delete selected ({selected.length})</button>}
    {rows.map((c,i) => <div key={c.id}>
      {(!i || group(rows[i-1]) !== group(c)) && <small>{group(c)}</small>}
      <div className="history-row">
        {writable && <input type="checkbox" checked={selected.includes(c.id)} aria-label={'Select '+c.title} disabled={locked}
          onChange={e => setSelected(e.target.checked ? [...selected,c.id] : selected.filter(id => id !== c.id))}/>}
        <button disabled={locked} aria-current={active === c.id ? 'page' : undefined} onClick={() => open(c.id)}>{c.title}{c.project && <small>{c.project}</small>}<small>{c.message_count} messages</small></button>
      </div>
      {writable && <details><summary aria-label={'Manage '+c.title}>Manage</summary>
        <button disabled={locked} onClick={() => {setError(''); setRename(c);}}>Rename</button>
        <button disabled={locked} onClick={() => void change([c.id],{pinned:!c.pinned})}>{c.pinned ? 'Unpin' : 'Pin'}</button>
        <button disabled={locked} onClick={() => void change([c.id],{archived:!archived})}>{archived ? 'Restore' : 'Archive'}</button>
        <button disabled={locked} onClick={() => {setError('');setTargets([c.id]);}}>Delete</button>
      </details>}
    </div>)}
    {!result.loading && !rows.length && <p>No conversations here.</p>}
    {offset > 0 && <button disabled={locked} onClick={() => {setOffset(offset-30);setSelected([]);}}>Previous</button>}
    {result.data.length > 30 && <button disabled={locked} onClick={() => {setOffset(offset+30);setSelected([]);}}>Next</button>}
    <dialog ref={dialog} aria-labelledby="history-action" onCancel={e => {e.preventDefault(); if (!saving) dismiss();}}>
      <form onSubmit={e => {
        e.preventDefault();
        if (rename) void change([rename.id],{title:String(new FormData(e.currentTarget).get('title')),project:String(new FormData(e.currentTarget).get('project'))});
        else void change(targets);
      }}>
        <h2 id="history-action">{rename ? 'Rename conversation' : 'Delete '+targets.length+' conversation(s)?'}</h2>
        {rename ? <><input name="title" aria-label="Conversation title" defaultValue={rename.title} required maxLength={120}/><label>Project (optional)<input name="project" defaultValue={rename.project} maxLength={80}/></label></> :
          <p>Messages will be permanently deleted. Saved memories, jobs and approval records remain. Resolve outstanding approvals first.</p>}
        <Banner error={error}/>
        <button type="button" disabled={saving} onClick={dismiss}>Cancel</button>
        <button disabled={locked} type="submit">{rename ? 'Save title' : 'Delete permanently'}</button>
      </form>
    </dialog>
  </aside>;
}
