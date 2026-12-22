import React, { useMemo, useState } from 'react';
import { IconExternal, IconRefresh, IconSearch, IconX } from './Icons.jsx';

function fmtNum(n) {
  if (n === null || n === undefined) return '-';
  const num = Number(n);
  if (Number.isNaN(num)) return '-';
  if (num >= 1000000) return `${(num / 1000000).toFixed(1)}M`;
  if (num >= 1000) return `${(num / 1000).toFixed(1)}K`;
  return String(num);
}

function toSecArray(raw, dur) {
  if (!Array.isArray(raw)) return [];
  const nums = raw
    .map((item) => {
      if (typeof item === 'number') return item;
      if (item && typeof item === 'object') {
        const v = item.t ?? item.time ?? item.timestamp ?? item.s ?? item.sec ?? item.inicio ?? item.ms;
        if (typeof v === 'number') return item.ms !== undefined && item.s === undefined ? v / 1000 : v;
      }
      return NaN;
    })
    .filter((v) => !Number.isNaN(v) && v >= 0);

  if (nums.length === 0) return [];
  const maxV = Math.max(...nums);
  const scaleMs = dur > 0 && maxV > dur * 1.5;
  return nums.map((v) => (scaleMs ? v / 1000 : v)).filter((v) => (dur > 0 ? v <= dur * 1.05 : true)).sort((a, b) => a - b);
}

function extractSilences(md, dur) {
  const raw = md?.silencios ?? md?.silences ?? md?.audio?.silencios ?? md?.audio?.silences ?? [];
  if (!Array.isArray(raw)) return [];
  return raw
    .map((s) => {
      if (Array.isArray(s) && s.length >= 2) return [Number(s[0]), Number(s[1])];
      if (s && typeof s === 'object') return [Number(s.inicio ?? s.start ?? 0), Number(s.fin ?? s.end ?? 0)];
      return null;
    })
    .filter((pair) => pair && !Number.isNaN(pair[0]) && !Number.isNaN(pair[1]) && pair[1] > pair[0] && (dur <= 0 || pair[0] <= dur));
}

function extractTranscript(md) {
  const raw = md?.transcripcion ?? md?.transcript ?? md?.segments ?? md?.segmentos ?? md?.whisper?.segments;
  if (!raw) return null;
  if (typeof raw === 'string') return { type: 'text', text: raw };
  if (Array.isArray(raw)) {
    const segs = raw.filter((s) => s && (s.text || s.texto));
    if (segs.length > 0) return { type: 'segments', items: segs };
  }
  if (typeof raw === 'object') {
    if (typeof raw.text === 'string' && raw.text.trim()) return { type: 'text', text: raw.text };
    if (Array.isArray(raw.segments)) return { type: 'segments', items: raw.segments };
  }
  return null;
}

function humanizeKey(k) {
  return String(k || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function SmartValue({ val }) {
  if (val === null || val === undefined || val === '') return <span className="text-slate-500">-</span>;
  if (typeof val === 'boolean') return <span className={val ? 'text-emerald-400' : 'text-slate-400'}>{val ? 'Si' : 'No'}</span>;
  if (typeof val === 'string' || typeof val === 'number') return <span className="text-slate-200">{String(val)}</span>;
  if (Array.isArray(val)) {
    if (val.length === 0) return <span className="text-slate-500">-</span>;
    if (val.every((x) => typeof x !== 'object')) {
      return (
        <div className="flex flex-wrap gap-1.5">
          {val.map((x, i) => (
            <span key={i} className="rounded-md border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-xs text-slate-200">
              {String(x)}
            </span>
          ))}
        </div>
      );
    }
    return (
      <div className="space-y-1.5">
        {val.map((x, i) => (
          <div key={i} className="rounded-lg border border-slate-800 bg-slate-950/70 p-2 text-xs">
            <SmartValue val={x} />
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      {Object.entries(val).map(([k, v]) => (
        <div key={k} className="grid gap-1 sm:grid-cols-3">
          <span className="text-[11px] font-medium text-slate-400">{humanizeKey(k)}</span>
          <div className="text-xs sm:col-span-2"><SmartValue val={v} /></div>
        </div>
      ))}
    </div>
  );
}

function VideoDrawer({ video, onClose }) {
  const [hoverMark, setHoverMark] = useState(null);
  const [verRaw, setVerRaw] = useState(false);

  const md = video.metricas_duras || {};
  const ia = video.analisis_ia || {};
  const dur = Number(md.duracion_s ?? md.duration ?? md.duration_s ?? video.duracion_s ?? 0);

  const cortes = toSecArray(md.cortes_s ?? md.cortes ?? md.cortes_ms ?? md.scene_cuts ?? md.cuts ?? md.timestamps_cortes, dur);
  const onsets = toSecArray(md.onsets_s ?? md.onsets ?? md.onsets_ms ?? md.beats_s ?? md.beats ?? md.picos_audio ?? md.audio?.onsets_s ?? md.audio?.onsets ?? md.audio?.beats, dur);
  const silencios = extractSilences(md, dur);
  const transcript = extractTranscript(md);

  const primerCorteMs = cortes.length > 0 ? Math.round(cortes[0] * 1000) : md.primer_corte_ms ?? null;
  const hookPct = dur > 0 ? Math.min(100, (3 / dur) * 100) : 15;
  const syncPct = md.cortes_en_beat_pct ?? md.sync_beat_pct ?? md.audio?.cortes_en_beat_pct ?? null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={onClose}>
      <div
        className="flex h-full w-full max-w-3xl flex-col overflow-hidden border-l border-slate-800 bg-slate-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-800 bg-slate-950/60 p-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded-md px-2 py-0.5 text-[11px] font-semibold uppercase ${video.plataforma === 'tiktok' ? 'bg-pink-500/15 text-pink-300' : 'bg-red-500/15 text-red-300'}`}>
                {video.plataforma}
              </span>
              {video.modelo_usado && (
                <span className="rounded-md bg-slate-800 px-2 py-0.5 text-[11px] font-mono text-slate-300">{video.modelo_usado}</span>
              )}
            </div>
            <h3 className="mt-2 text-lg font-bold text-white">{video.titulo || video.video_id}</h3>
            <div className="mt-0.5 text-xs text-slate-400">
              {video.autor ? `@${video.autor}` : 'Autor N/D'} · ID: <span className="font-mono">{video.video_id}</span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {video.url && (
              <a
                href={video.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500"
              >
                <IconExternal className="w-3.5 h-3.5" /> Abrir original
              </a>
            )}
            <button onClick={onClose} className="rounded-lg border border-slate-700 p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
              <IconX className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="text-[11px] text-slate-400">Duracion</div>
              <div className="text-lg font-bold text-white">{dur > 0 ? `${dur.toFixed(1)}s` : '-'}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="text-[11px] text-slate-400">Cortes medidos</div>
              <div className="text-lg font-bold text-sky-400">{cortes.length || (md.cortes_totales ?? '-')}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="text-[11px] text-slate-400">Primer corte</div>
              <div className="text-lg font-bold text-amber-300">{primerCorteMs !== null ? `${primerCorteMs} ms` : '-'}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="text-[11px] text-slate-400">Score</div>
              <div className="text-lg font-bold text-emerald-400">{video.score !== null && video.score !== undefined ? Number(video.score).toFixed(3) : '-'}</div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-950/80 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-bold text-white">Linea de tiempo visual (medida en codigo)</h4>
              <div className="flex flex-wrap gap-3 text-[10px] text-slate-400">
                <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-violet-500/40 border border-violet-400/60" /> Hook 0-3s</span>
                <span className="inline-flex items-center gap-1"><span className="h-3 w-0.5 bg-sky-400" /> Cortes ({cortes.length})</span>
                <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-emerald-400" /> Onsets/beats ({onsets.length})</span>
                {syncPct !== null && <span className="text-emerald-300 font-semibold">Sync beat: {syncPct}%</span>}
              </div>
            </div>

            {dur > 0 ? (
              <div>
                <div className="relative h-16 w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
                  <div
                    className="absolute inset-y-0 left-0 border-r border-violet-400/60 bg-violet-500/20"
                    style={{ width: `${hookPct}%` }}
                  >
                    <span className="absolute left-1.5 top-1 text-[9px] font-semibold text-violet-200">HOOK</span>
                  </div>

                  {silencios.map(([a, b], idx) => (
                    <div
                      key={`sil-${idx}`}
                      title={`Silencio: ${a.toFixed(2)}s - ${b.toFixed(2)}s`}
                      className="absolute inset-y-0 bg-rose-500/15"
                      style={{ left: `${(a / dur) * 100}%`, width: `${Math.max(0.5, ((b - a) / dur) * 100)}%` }}
                    />
                  ))}

                  {onsets.map((t, idx) => (
                    <button
                      type="button"
                      key={`on-${idx}`}
                      onMouseEnter={() => setHoverMark(`Onset / Beat: ${t.toFixed(2)}s (${Math.round(t * 1000)} ms)`)}
                      onMouseLeave={() => setHoverMark(null)}
                      style={{ left: `${(t / dur) * 100}%` }}
                      className="absolute bottom-2 h-2.5 w-1 -translate-x-1/2 rounded-full bg-emerald-400/80 hover:bg-emerald-200"
                    />
                  ))}

                  {cortes.map((t, idx) => (
                    <button
                      type="button"
                      key={`cut-${idx}`}
                      onMouseEnter={() => setHoverMark(`Corte #${idx + 1}: ${t.toFixed(2)}s (${Math.round(t * 1000)} ms)`)}
                      onMouseLeave={() => setHoverMark(null)}
                      style={{ left: `${(t / dur) * 100}%` }}
                      className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-sky-400 transition hover:w-1 hover:bg-amber-300"
                    />
                  ))}
                </div>

                <div className="mt-1.5 flex justify-between font-mono text-[10px] text-slate-500">
                  <span>0.0s</span>
                  <span className="text-sky-300">{hoverMark || 'Pasa el cursor sobre las marcas'}</span>
                  <span>{dur.toFixed(1)}s</span>
                </div>

                {cortes.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {cortes.slice(0, 24).map((t, i) => (
                      <span key={i} className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-sky-300">
                        {t.toFixed(2)}s
                      </span>
                    ))}
                    {cortes.length > 24 && <span className="text-[10px] text-slate-500">+{cortes.length - 24} mas</span>}
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">Este registro aun no tiene duracion ni metricas de linea de tiempo.</p>
            )}
          </div>

          {transcript && (
            <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-4">
              <h4 className="mb-2 text-sm font-bold text-white">Transcripcion</h4>
              {transcript.type === 'text' ? (
                <p className="text-xs leading-relaxed text-slate-300">{transcript.text}</p>
              ) : (
                <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                  {transcript.items.map((seg, i) => (
                    <div key={i} className="flex gap-2.5 text-xs">
                      <span className="shrink-0 font-mono text-sky-400">
                        {Number(seg.start ?? seg.inicio ?? 0).toFixed(1)}s
                      </span>
                      <span className="text-slate-200">{seg.text ?? seg.texto}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-4">
            <h4 className="mb-3 text-sm font-bold text-white">Desglose de ingenieria inversa (IA)</h4>
            {Object.keys(ia).length === 0 ? (
              <p className="text-xs text-slate-500">Este video no tiene analisis IA guardado.</p>
            ) : (
              <div className="space-y-3">
                {Object.entries(ia).map(([k, v]) => (
                  <div key={k} className="rounded-xl border border-slate-800/80 bg-slate-900/70 p-3">
                    <div className="mb-1.5 text-xs font-bold uppercase tracking-wide text-sky-300">{humanizeKey(k)}</div>
                    <SmartValue val={v} />
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3">
            <button onClick={() => setVerRaw((s) => !s)} className="text-xs font-medium text-slate-400 hover:text-white">
              {verRaw ? 'Ocultar' : 'Ver'} metricas_duras JSON crudo
            </button>
            {verRaw && (
              <pre className="mt-2 max-h-60 overflow-auto rounded-lg bg-slate-950 p-3 text-[11px] font-mono text-slate-300">
                {JSON.stringify(md, null, 2)}
              </pre>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function VideosView({ perfiles, nicho, setNicho, videos, loading, onRefresh }) {
  const [plataforma, setPlataforma] = useState('todas');
  const [soloAnalizados, setSoloAnalizados] = useState(false);
  const [buscar, setBuscar] = useState('');
  const [orden, setOrden] = useState('recientes');
  const [sel, setSel] = useState(null);

  const filtrados = useMemo(() => {
    let arr = [...videos];
    if (plataforma !== 'todas') arr = arr.filter((v) => v.plataforma === plataforma);
    if (soloAnalizados) arr = arr.filter((v) => v.analisis_ia && Object.keys(v.analisis_ia).length > 0);
    if (buscar.trim()) {
      const q = buscar.toLowerCase();
      arr = arr.filter((v) =>
        `${v.titulo || ''} ${v.autor || ''} ${v.video_id || ''}`.toLowerCase().includes(q)
      );
    }
    arr.sort((a, b) => {
      if (orden === 'score') return (Number(b.score) || 0) - (Number(a.score) || 0);
      if (orden === 'duracion') return (Number(b.duracion_s) || 0) - (Number(a.duracion_s) || 0);
      if (orden === 'vistas') return (Number(b.vistas) || 0) - (Number(a.vistas) || 0);
      return (b.id || 0) - (a.id || 0);
    });
    return arr;
  }, [videos, plataforma, soloAnalizados, buscar, orden]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={nicho}
            onChange={(e) => setNicho(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium text-white focus:border-sky-500 focus:outline-none"
          >
            {perfiles.map((p) => (
              <option key={p.id} value={p.id}>{p.nombre}</option>
            ))}
          </select>

          <select
            value={plataforma}
            onChange={(e) => setPlataforma(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="todas">Todas las plataformas</option>
            <option value="tiktok">Solo TikTok</option>
            <option value="youtube">Solo YouTube</option>
          </select>

          <select
            value={orden}
            onChange={(e) => setOrden(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="recientes">Orden: Mas recientes</option>
            <option value="score">Orden: Score</option>
            <option value="vistas">Orden: Vistas</option>
            <option value="duracion">Orden: Duracion</option>
          </select>

          <label className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-300">
            <input type="checkbox" checked={soloAnalizados} onChange={(e) => setSoloAnalizados(e.target.checked)} className="accent-emerald-500" />
            Solo analizados
          </label>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <IconSearch className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              value={buscar}
              onChange={(e) => setBuscar(e.target.value)}
              placeholder="Buscar titulo o autor..."
              className="w-48 rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <button onClick={onRefresh} className="rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800 hover:text-white" title="Recargar">
            <IconRefresh className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80">
        {loading ? (
          <div className="p-10 text-center text-sm text-slate-400">Cargando videos...</div>
        ) : filtrados.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-400">
            No hay videos que coincidan con los filtros para <span className="font-semibold text-white">{nicho}</span>.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/60 text-slate-400">
                <tr>
                  <th className="px-4 py-3">Plataforma</th>
                  <th className="px-4 py-3">Video</th>
                  <th className="px-4 py-3">Duracion</th>
                  <th className="px-4 py-3">Vistas / Likes</th>
                  <th className="px-4 py-3">Score</th>
                  <th className="px-4 py-3">Estado</th>
                  <th className="px-4 py-3 text-right">Accion</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filtrados.map((v) => {
                  const analizado = Boolean(v.analizado_en || (v.analisis_ia && Object.keys(v.analisis_ia).length > 0));
                  return (
                    <tr
                      key={`${v.plataforma}-${v.video_id}`}
                      onClick={() => setSel(v)}
                      className="cursor-pointer transition hover:bg-slate-800/50"
                    >
                      <td className="px-4 py-3">
                        <span className={`rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${v.plataforma === 'tiktok' ? 'bg-pink-500/15 text-pink-300' : 'bg-red-500/15 text-red-300'}`}>
                          {v.plataforma}
                        </span>
                      </td>
                      <td className="max-w-xs px-4 py-3">
                        <div className="truncate font-semibold text-white">{v.titulo || v.video_id}</div>
                        <div className="truncate text-[11px] text-slate-400">{v.autor ? `@${v.autor}` : v.video_id}</div>
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-200">{v.duracion_s ? `${Number(v.duracion_s).toFixed(1)}s` : '-'}</td>
                      <td className="px-4 py-3 text-slate-300">
                        <div>{fmtNum(v.vistas)} vistas</div>
                        <div className="text-[10px] text-slate-500">{fmtNum(v.likes)} likes</div>
                      </td>
                      <td className="px-4 py-3 font-mono font-semibold text-emerald-400">
                        {v.score !== null && v.score !== undefined ? Number(v.score).toFixed(3) : '-'}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${analizado ? 'bg-emerald-500/15 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>
                          {analizado ? 'Analizado' : (v.estado || 'Visto')}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <span className="text-sky-400 hover:underline">Ver timeline</span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {sel && <VideoDrawer video={sel} onClose={() => setSel(null)} />}
    </div>
  );
}