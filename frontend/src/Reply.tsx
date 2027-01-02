import { memo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import Markdown from 'react-markdown';
import gfm from 'remark-gfm';
import hljs from 'highlight.js/lib/common';
import { Copy } from 'lucide-react';
import { spreadsheetCell } from './spreadsheet';

function CopyText({label, read}: {label: string; read: () => string}) {
  const [status, setStatus] = useState('');
  return <button type="button" className="copy-text" onClick={async () => {
    try {await navigator.clipboard.writeText(read()); setStatus('Copied');}
    catch {setStatus('Select and copy manually');}
    setTimeout(() => setStatus(''), 2000);
  }}><Copy size={14}/><span aria-live="polite">{status || label}</span></button>;
}

function DataTable({children}: {children?: ReactNode}) {
  const table = useRef<HTMLTableElement>(null);
  function read() {
    return Array.from(table.current!.rows, row =>
      Array.from(row.cells, cell => spreadsheetCell(cell.innerText)).join('\t')).join('\n');
  }
  return <div className="reply-block">
    <CopyText label="Copy table" read={read}/>
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Scrollable table">
      <table ref={table}>{children}</table>
    </div>
  </div>;
}

function Snippet({source, language}: {source: string; language: string}) {
  const highlighted = language && source.length < 24000 && hljs.getLanguage(language)
    ? hljs.highlight(source, {language, ignoreIllegals:true}).value : '';
  return <div className="reply-block"><header>{language || 'Text'}
    <CopyText label="Copy code" read={() => source}/></header>
    <pre>{highlighted
      ? <code dangerouslySetInnerHTML={{__html:highlighted}}/>
      : <code>{source}</code>}</pre></div>;
}

export const Reply = memo(function Reply({text, retry}: {text: string; retry?: () => void}) {
  return <div className="reply">
    <Markdown remarkPlugins={[gfm]} skipHtml components={{
      table: DataTable,
      img: ({alt}) => <span>{alt}</span>,
      a: ({href,children}) => /^https?:\/\//i.test(href || '')
        ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a> : <span>{children}</span>,
      pre: ({node,children}) => {
        const code = node?.children[0];
        if (code?.type !== 'element' || code.children[0]?.type !== 'text') return <pre>{children}</pre>;
        const language = /language-([\w+-]+)/.exec(String(code.properties.className))?.[1] || '';
        return <Snippet source={code.children[0].value.replace(/\n$/, '')} language={language}/>;
      },
    }}>{text}</Markdown>
    <CopyText label="Copy response" read={() => text}/>
    <button className="copy-text" type="button" onClick={()=>{
      const url=URL.createObjectURL(new Blob([text],{type:'text/markdown'}));
      const anchor=document.createElement('a');
      anchor.href=url; anchor.download='toji-response.md'; anchor.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    }}>Save Markdown</button>
    {retry && <button type="button" className="copy-text" onClick={retry}>Edit and retry</button>}
  </div>;
});
