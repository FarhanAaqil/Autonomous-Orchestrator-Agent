import { useRef, useState } from 'react';

type LocalTools = { models:()=>Promise<string[]> };

export function LocalApps() {
  const input = useRef<HTMLInputElement>(null);
  const [paths,setPaths] = useState<string[]>([]);
  const [query,setQuery] = useState('');
  const [models,setModels] = useState('');
  const desktop = (window as Window & {tojiDesktop?:LocalTools}).tojiDesktop;
  const visible = paths.filter(path => path.toLowerCase().includes(query.toLowerCase()));
  return <section className="panel">
    <h2>On this computer</h2>
    <p>Select a folder to browse file names here. Nothing is uploaded. Leaving Settings clears the list.</p>
    <input ref={input} type="file" hidden multiple onChange={e => {
      setQuery('');
      setPaths(Array.from(e.target.files || [],file => file.webkitRelativePath || file.name));
      e.target.value='';
    }}/>
    <button onClick={() => {input.current?.setAttribute('webkitdirectory','');input.current?.click();}}>Choose folder</button>
    {paths.length>0 && <>
      <button onClick={() => {setPaths([]);setQuery('');}}>Forget folder</button>
      <input type="search" aria-label="Find a local file" placeholder="Find a local file" value={query} onChange={e => setQuery(e.target.value)}/>
      <p>{visible.length} matches · Showing up to 30</p>
      <ul>{visible.slice(0,30).map(path => <li key={path}>{path}</li>)}</ul>
    </>}
    <h3>Ollama</h3>
    <p>Check for installed models on this PC. No prompt is sent.</p>
    {desktop?.models && <button onClick={async () => {
      setModels('Checking…');
      try {setModels((await desktop.models()).join(', ') || 'No local models installed.');}
      catch {setModels('Ollama is unavailable on this PC.');}
    }}>Check local models</button>}
    <p role="status">{models || (!desktop?.models ? 'Open the updated desktop app to check local models.' : '')}</p>
    <details><summary>Other applications</summary>
      <p>Notion pages, Slack channels, Outlook mail and Discord channels are unavailable in this build. LinkedIn supports drafting only.</p>
    </details>
  </section>;
}
