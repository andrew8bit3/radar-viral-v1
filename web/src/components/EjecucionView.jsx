import React, { useEffect, useRef, useState } from 'react';
import { IconPlay, IconSpark, IconFilm, IconRefresh, IconCheck } from './Icons.jsx';

const ETAPAS = [
  { id: 'buscando', label: 'Buscando' },
  { id: 'filtrando', label: 'Filtrando' },
  { id: 'midiendo', label: 'Midiendo' },
  { id: 'analizando', label: 'Analizando IA' },
  { id: 'consolidando', label: 'Consolidando' },
  { id: 'limpiando', label: 'Limpiando _tmp' },
];

function detectarEtapa(logs) {
  let maxIdx = -1;
  let hayError = false;
  for (const raw of logs) {
    const t = String(raw || '').toLowerCase();
    if (t.includes('error critico') || t.includes('error crítico') || t.includes('traceback')) hayError = true;
    if (t.includes('colectando') || t.includes('buscando')) maxIdx = Math.max(maxIdx, 0);
    if (t.includes('candidatos seleccionados') || t.includes('descart')) maxIdx = Math.max(maxIdx, 1);
    if (t.includes('procesando') || t.includes('descargando') || t.includes('ffprobe') || t.includes('whisper')) maxIdx = Math.max(maxIdx, 2);
    if (t.includes('gemini') || t.includes('multimodal') || t.includes('analizando')) maxIdx = Math.max(maxIdx, 3);
    if (t.includes('consolidando') || t.includes('receta')) maxIdx = Math.max(maxIdx, 4);
    if (t.includes('barrido final') || t.includes('0 mb')) maxIdx = Math.max(maxIdx, 5);
  }
  return { maxIdx, hayError };
}

function logColor(line) {
  const t = String(line || '').toLowerCase();
  if (t.includes('error') || t.includes('fallo') || t.includes('falló')) return 'text-rose-300';
  if (t.includes('0 mb') || t.includes('barrido final') || t.includes('limpieza') || t.includes('exito') || t.includes('éxito')) return 'text-emerald-300';
  if (t.includes('aviso') || t.includes('bloqueado') || t.includes('429')) return 'text-amber-300';
  if (t.includes('[') && t.includes('/')) return 'text-sky-300';
  return 'text-slate-200';
}

export default function EjecucionView({ perfiles, nicho, setNicho, corridas, pipelineActivo, onRunFinished, onGoVideos, onGoFormula, notify }) {
  const perfilActual = perfiles.find((p) => p.id === nicho) || perfiles[0];
  const [keywordsTxt, setKeywordsTxt] = useState('');
  const [plataformas, setPlataformas] = useState(['tiktok', 'youtube']);
  const [limit, setLimit] = useState(3);
  const [dryRun, setDryRun] = useState(false);
  const [searchMode, setSearchMode] = useState('auto');

  const [running, setRunning] = useState(pipelineActivo);
  const [logs, setLogs] = useState([]);
  const [terminado, setTerminado] = useState(false);
  const [lanzando, setLanzando] = useState(false);

  const esRef = useRef(null);
  const consoleEndRef = useRef(null);

  useEffect(() => {
    if (perfilActual) {
      setKeywordsTxt((perfilActual.keywords || []).join('\n'));
      setPlataformas(perfilActual.plataformas?.length ? perfilActual.plataformas : ['tiktok', 'youtube']);
    }
  }, [nicho, perfiles.length]);

  useEffect(() => {
    consoleEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [logs]);

  useEffect(() => {
    if (pipelineActivo && !esRef.current) {
      conectarStream();
    }
    return () => {
      if (esRef.current) {
        esRef.current.close();
        esRef.current = null;
      }
    };
  }, []);

  const conectarStream = () => {
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    const es = new EventSource('/api/corridas/stream');
    esRef.current = es;
    setRunning(true);
    setTerminado(false);

    es.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data);
        if (data.log) {
          setLogs((prev) => [...prev, data.log]);
        }
        if (data.message === 'Finalizado' || data.running === false) {
          if (data.message === 'Finalizado') {
            es.close();
            esRef.current = null;
            setRunning(false);
            setTerminado(true);
            onRunFinished?.();
          }
        }
      } catch {}
    };

    es.onerror = () => {
      es.close();
      esRef.current = null;
      setRunning(false);
      onRunFinished?.();
    };
  };

  const togglePlat = (p) => {
    setPlataformas((prev) => (prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p]));
  };

  const iniciar = async (e) => {
    e.preventDefault();
    if (!nicho) {
      notify?.('Selecciona un nicho primero.', 'error');
      return;
    }
    if (plataformas.length === 0) {
      notify?.('Marca al menos una plataforma (TikTok o YouTube).', 'error');
      return;
    }
    setLanzando(true);
    setLogs([]);
    setTerminado(false);
    try {
      const kws = keywordsTxt.split('\n').map((s) => s.trim()).filter(Boolean);
      const res = await fetch('/api/corridas/iniciar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          nicho,
          limit: Math.max(1, Math.min(30, Number(limit) || 2)),
          plataformas,
          keywords: kws.length > 0 ? kws : null,
          dry_run: dryRun,
          search_mode: searchMode,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notify?.(body.detail || 'No se pudo iniciar la corrida.', 'error');
        return;
      }
      notify?.(`Corrida iniciada para ${nicho}`, 'ok');
      setLogs([`[UI] Corrida iniciada para '${nicho}' (${plataformas.join(', ')}, limit=${limit}${dryRun ? ', DRY-RUN' : ''})`]);
      conectarStream();
    } catch (err) {
      notify?.(`Error de red: ${err.message}`, 'error');
    } finally {
      setLanzando(false);
    }
  };

  const { maxIdx, hayError } = detectarEtapa(logs);

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-12">
        <form onSubmit={iniciar} className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-5 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold text-white">Nueva corrida</h2>
            {running && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-sky-500/15 px-2.5 py-1 text-[11px] font-semibold text-sky-300">
                <span className="h-2 w-2 animate-pulse rounded-full bg-sky-400" /> En ejecucion
              </span>
            )}
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Nicho</label>
            <select
              value={nicho}
              onChange={(e) => setNicho(e.target.value)}
              disabled={running}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none disabled:opacity-60"
            >
              {perfiles.map((p) => (
                <option key={p.id} value={p.id}>{p.nombre} ({p.id})</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="search-mode-select" className="mb-1 block text-xs font-medium text-slate-300">Modo de búsqueda</label>
            <select
              id="search-mode-select"
              value={searchMode}
              onChange={(e) => setSearchMode(e.target.value)}
              disabled={running}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none disabled:opacity-60"
            >
              <option value="auto">Automático</option>
              <option value="seeds_only">Solo cuentas seed</option>
              <option value="keywords_only">Solo palabras clave</option>
            </select>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <label className="text-xs font-medium text-slate-300">Keywords (editables para esta corrida)</label>
              {perfilActual && (
                <button
                  type="button"
                  onClick={() => setKeywordsTxt((perfilActual.keywords || []).join('\n'))}
                  className="text-[11px] text-sky-400 hover:underline"
                >
                  Restaurar
                </button>
              )}
            </div>
            <textarea
              rows={5}
              value={keywordsTxt}
              onChange={(e) => setKeywordsTxt(e.target.value)}
              disabled={running}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none disabled:opacity-60"
              placeholder="Una keyword por linea"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">Plataformas</label>
            <div className="grid grid-cols-2 gap-2.5">
              {[
                { id: 'tiktok', label: 'TikTok (Edge)' },
                { id: 'youtube', label: 'YouTube (yt-dlp)' },
              ].map((pl) => (
                <label
                  key={pl.id}
                  className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium ${plataformas.includes(pl.id) ? 'border-sky-500/60 bg-sky-500/10 text-sky-200' : 'border-slate-700 bg-slate-950 text-slate-400'}`}
                >
                  <input type="checkbox" checked={plataformas.includes(pl.id)} onChange={() => togglePlat(pl.id)} disabled={running} className="accent-sky-500" />
                  {pl.label}
                </label>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Limite top videos</label>
              <input
                type="number"
                min={1}
                max={30}
                value={limit}
                onChange={(e) => setLimit(e.target.value)}
                disabled={running}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
              />
            </div>
            <label className="flex cursor-pointer items-center gap-2 self-end rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200">
              <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} disabled={running} className="accent-amber-500" />
              <span>Solo filtrar (dry-run)</span>
            </label>
          </div>

          <button
            type="submit"
            disabled={running || lanzando}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-sky-600 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <IconPlay className="w-4 h-4" />
            {running ? 'Ejecutando pipeline...' : lanzando ? 'Arrancando...' : 'Iniciar corrida'}
          </button>
        </form>

        <div className="flex flex-col space-y-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold text-white">Progreso en vivo</h2>
            {terminado && (
              <div className="flex gap-2">
                <button onClick={() => onGoVideos(nicho)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700">
                  <IconFilm className="w-3.5 h-3.5" /> Ver videos
                </button>
                <button onClick={() => onGoFormula(nicho)} className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500">
                  <IconSpark className="w-3.5 h-3.5" /> Ver formula
                </button>
              </div>
            )}
          </div>

          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {ETAPAS.map((et, idx) => {
              const done = terminado ? !hayError || idx <= maxIdx : idx < maxIdx;
              const active = running && idx === maxIdx;
              const errHere = hayError && idx === maxIdx;
              return (
                <div
                  key={et.id}
                  className={`rounded-xl border px-2 py-2.5 text-center transition ${
                    errHere
                      ? 'border-rose-500/60 bg-rose-500/10 text-rose-300'
                      : active
                      ? 'border-sky-500 bg-sky-500/15 text-sky-200'
                      : done
                      ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                      : 'border-slate-800 bg-slate-950/60 text-slate-500'
                  }`}
                >
                  <div className="mx-auto mb-1 flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold">
                    {done && !active ? <IconCheck className="w-3.5 h-3.5" /> : idx + 1}
                  </div>
                  <div className="text-[10px] font-medium leading-tight">{et.label}</div>
                </div>
              );
            })}
          </div>

          <div className="h-[310px] flex-1 overflow-y-auto rounded-xl border border-slate-800 bg-slate-950 p-3 font-mono text-xs leading-relaxed">
            {logs.length === 0 ? (
              <div className="flex h-full items-center justify-center text-slate-500">
                Los eventos SSE apareceran aqui al iniciar una corrida.
              </div>
            ) : (
              <div className="space-y-1">
                {logs.map((l, i) => (
                  <div key={i} className={`break-words ${logColor(l)}`}>
                    <span className="mr-2 select-none text-slate-600">{String(i + 1).padStart(2, '0')}</span>
                    {l}
                  </div>
                ))}
                <div ref={consoleEndRef} />
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-bold text-white">Ultimas corridas registradas</h3>
          <button onClick={onRunFinished} className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800">
            <IconRefresh className="w-3 h-3" /> Actualizar
          </button>
        </div>
        {corridas.length === 0 ? (
          <p className="text-xs text-slate-500">Aun no hay corridas registradas.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-3">ID</th>
                  <th className="py-2 pr-3">Nicho</th>
                  <th className="py-2 pr-3">Inicio</th>
                  <th className="py-2 pr-3">Estado</th>
                  <th className="py-2 pr-3">Encontrados</th>
                  <th className="py-2 pr-3">Analizados</th>
                  <th className="py-2 pr-3">_tmp limpiado</th>
                  <th className="py-2">Detalle</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {corridas.map((c) => (
                  <tr key={c.id} className="text-slate-200">
                    <td className="py-2 pr-3 font-mono text-slate-400">#{c.id}</td>
                    <td className="py-2 pr-3 font-medium">{c.nicho}</td>
                    <td className="py-2 pr-3 text-slate-400">{c.iniciada_en || '-'}</td>
                    <td className="py-2 pr-3">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        c.estado === 'completado'
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : c.estado === 'error'
                          ? 'bg-rose-500/15 text-rose-300'
                          : 'bg-sky-500/15 text-sky-300'
                      }`}>
                        {c.estado}
                      </span>
                    </td>
                    <td className="py-2 pr-3">{c.videos_encontrados ?? 0}</td>
                    <td className="py-2 pr-3 font-semibold text-white">{c.videos_analizados ?? 0}</td>
                    <td className="py-2 pr-3 text-slate-400">{((c.bytes_tmp_limpiados || 0) / (1024 * 1024)).toFixed(2)} MB</td>
                    <td className="max-w-[240px] truncate py-2 text-rose-300">{c.resumen_error || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}