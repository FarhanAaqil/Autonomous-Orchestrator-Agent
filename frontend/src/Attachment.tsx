import { useRef, useState } from 'react';
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { Paperclip } from 'lucide-react';

export type Source = {name:string; text:string; image?:string};

async function readFile(file:File):Promise<Source> {
  if (file.size > 8 * 1024 * 1024) throw Error('Choose a file smaller than 8 MB.');
  const name = file.name;
  if (['image/jpeg','image/png','image/webp'].includes(file.type)) {
    const image = await new Promise<string>((resolve,reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(Error('Unable to open image.'));
      reader.readAsDataURL(file);
    });
    return {name,text:'',image};
  }
  let text = '';
  if (/\.pdf$/i.test(name)) {
    const pdf = await import('pdfjs-dist');
    pdf.GlobalWorkerOptions.workerSrc = worker;
    const task = pdf.getDocument({data:await file.arrayBuffer()});
    try {
      const doc = await task.promise;
      for (let i=1; i<=Math.min(doc.numPages,30) && text.length<12000; i++) {
        const page = await doc.getPage(i);
        const content = await page.getTextContent();
        text += '\n[Page '+i+'] '+content.items.map(item => 'str' in item ? item.str : '').join(' ');
      }
    } finally {await task.destroy();}
    if (!text.replace(/\[Page \d+\]/g,'').trim()) throw Error('This PDF has no readable text. Try a searchable PDF.');
  } else if (/\.(txt|md|csv|json|log)$/i.test(name)) text = await file.text();
  else throw Error('Choose a PDF, text file or image.');
  if (!text.trim()) throw Error('No readable text found.');
  return {name,text:text.slice(0,12000)};
}

export function Attachment({source,change,disabled}:{source?:Source;change:(source?:Source)=>void;disabled:boolean}) {
  const picker = useRef<HTMLInputElement>(null);
  const [error,setError] = useState('');
  const [reading,setReading] = useState(false);
  return <div className="attachment">
    <input ref={picker} type="file" hidden accept=".pdf,.txt,.md,.csv,.json,.log,.png,.jpg,.jpeg,.webp" onChange={async e => {
      const file = e.currentTarget.files?.[0];
      e.currentTarget.value='';
      if (!file) return;
      setReading(true); setError('');
      try {change(await readFile(file));} catch (e) {setError((e as Error).message);}
      finally {setReading(false);}
    }}/>
    {!source && <button type="button" aria-label="Attach a document or image" disabled={reading || disabled} onClick={() => picker.current?.click()}><Paperclip size={16}/>{reading && 'Reading…'}</button>}
    {error && <span role="alert">{error}</span>}
    {source && <details open><summary>{source.name}</summary>
      {source.image && <img src={source.image} alt="Local preview"/>}
      <p>{source.image ? 'Image stays on this device. Describe it below.' : 'Check the extracted excerpt (up to 30 pages and 12,000 characters).'} Only the excerpt and filename go to Groq with each message until removed. The response can quote them.</p>
      <textarea aria-label="Excerpt shared with the model" value={source.text} disabled={disabled} onChange={e=>change({...source,text:e.target.value})}/>
      <button type="button" disabled={disabled} onClick={()=>change()}>Remove attachment</button>
    </details>}
  </div>;
}
