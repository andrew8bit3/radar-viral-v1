import React from 'react';

const FENCE = String.fromCharCode(96, 96, 96);
const BT = String.fromCharCode(96);

function renderInline(text) {
  const str = String(text ?? '');
  const parts = [];
  const pattern = new RegExp('(\\*\\*[^*]+\\*\\*|' + BT + '[^' + BT + ']+' + BT + ')', 'g');
  let last = 0;
  let k = 0;
  let m;
  while ((m = pattern.exec(str)) !== null) {
    if (m.index > last) {
      parts.push(<span key={k++}>{str.slice(last, m.index)}</span>);
    }
    const tok = m[0];
    if (tok.startsWith('**')) {
      parts.push(<strong key={k++} className="font-semibold text-white">{tok.slice(2, -2)}</strong>);
    } else {
      parts.push(
        <code key={k++} className="rounded bg-slate-800 px-1.5 py-0.5 text-xs font-mono text-sky-300">
          {tok.slice(1, -1)}
        </code>
      );
    }
    last = pattern.lastIndex;
  }
  if (last < str.length) {
    parts.push(<span key={k++}>{str.slice(last)}</span>);
  }
  return parts;
}

export default function MarkdownView({ content }) {
  if (!content) {
    return <p className="text-sm text-slate-400">No hay contenido Markdown disponible.</p>;
  }

  const lines = String(content).replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trim = line.trim();

    if (!trim) {
      i++;
      continue;
    }

    if (trim.startsWith(FENCE)) {
      const codeLines = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(FENCE)) {
        codeLines.push(lines[i]);
        i++;
      }
      i++;
      blocks.push(
        <pre key={key++} className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs font-mono text-slate-200">
          <code>{codeLines.join('\n')}</code>
        </pre>
      );
      continue;
    }

    if (trim.startsWith('### ')) {
      blocks.push(<h3 key={key++} className="mt-4 text-base font-semibold text-sky-300">{renderInline(trim.slice(4))}</h3>);
      i++;
      continue;
    }
    if (trim.startsWith('## ')) {
      blocks.push(<h2 key={key++} className="mt-6 border-b border-slate-800 pb-1.5 text-lg font-bold text-white">{renderInline(trim.slice(3))}</h2>);
      i++;
      continue;
    }
    if (trim.startsWith('# ')) {
      blocks.push(<h1 key={key++} className="text-2xl font-bold text-white">{renderInline(trim.slice(2))}</h1>);
      i++;
      continue;
    }
    if (trim === '---' || trim === '***') {
      blocks.push(<hr key={key++} className="my-4 border-slate-800" />);
      i++;
      continue;
    }
    if (trim.startsWith('> ')) {
      blocks.push(
        <blockquote key={key++} className="border-l-2 border-sky-500 bg-sky-500/5 py-1.5 pl-3 text-sm text-slate-300">
          {renderInline(trim.slice(2))}
        </blockquote>
      );
      i++;
      continue;
    }

    if (trim.startsWith('|') && trim.endsWith('|')) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        const raw = lines[i].trim();
        if (!/^\|[\s:|-]+\|$/.test(raw)) {
          rows.push(raw.slice(1, -1).split('|').map((c) => c.trim()));
        }
        i++;
      }
      if (rows.length > 0) {
        const [head, ...body] = rows;
        blocks.push(
          <div key={key++} className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-800/80 text-slate-300">
                <tr>{head.map((c, idx) => <th key={idx} className="px-3 py-2 font-semibold">{renderInline(c)}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {body.map((r, rIdx) => (
                  <tr key={rIdx} className="bg-slate-900/40">
                    {r.map((c, cIdx) => <td key={cIdx} className="px-3 py-2 text-slate-200">{renderInline(c)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      }
      continue;
    }

    if (trim.startsWith('- ') || trim.startsWith('* ')) {
      const items = [];
      while (i < lines.length && (lines[i].trim().startsWith('- ') || lines[i].trim().startsWith('* '))) {
        items.push(lines[i].trim().slice(2));
        i++;
      }
      blocks.push(
        <ul key={key++} className="list-disc space-y-1 pl-5 text-sm text-slate-200">
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ul>
      );
      continue;
    }

    if (/^\d+\.\s+/.test(trim)) {
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ''));
        i++;
      }
      blocks.push(
        <ol key={key++} className="list-decimal space-y-1 pl-5 text-sm text-slate-200">
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ol>
      );
      continue;
    }

    blocks.push(<p key={key++} className="text-sm leading-relaxed text-slate-300">{renderInline(line)}</p>);
    i++;
  }

  return <div className="space-y-2.5">{blocks}</div>;
}