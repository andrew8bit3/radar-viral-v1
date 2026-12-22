import React, { useCallback, useEffect, useState } from 'react';
import { IconRadar, IconHome, IconPlay, IconFilm, IconSpark, IconTrash } from './components/Icons.jsx';
import InicioView from './components/InicioView.jsx';
import EjecucionView from './components/EjecucionView.jsx';
import VideosView from './components/VideosView.jsx';
import FormulaView from './components/FormulaView.jsx';

const TABS = [
  { id: 'inicio', label: 'Inicio', Icon: IconHome },
  { id: 'ejecucion', label: 'Ejecucion', Icon: IconPlay },
  { id: 'videos', label: 'Videos', Icon: IconFilm },
  { id: 'formula', label: 'Formula Viral', Icon: IconSpark },
];

export default function App() {
  const [tab, setTab] = useState('inicio');
  const [status, setStatus] = useState(null);
  const [perfiles, setPerfiles] = useState([]);
  const [corridas, setCorridas] = useState([]);
  const [nicho, setNicho] = useState('');
  const [videos, setVideos] = useState([]);
  const [loadingVideos, setLoadingVideos] = useState(false);
  const [recetaData, setRecetaData] = useState(null);
  const [loadingReceta, setLoadingReceta] = useState(false);
  const [resumenNichos, setResumenNichos] = useState({});
  const [limpiando, setLimpiando] = useState(false);
  const [toast, setToast] = useState(null);

  const notify = useCallback((msg, tipo = 'ok') => {
    setToast({ msg, tipo });
    setTimeout(() => setToast(null), 3200);
  }, []);

  const cargarResumenNichos = useCallback(async (listaPerfiles) => {
    const out = {};
    await Promise.all(
      listaPerfiles.map(async (p) => {
        try {
          if (!p.id || p.id === 'undefined') return;
          const [rv, rr] = await Promise.all([
            fetch(`/api/videos?nicho=${encodeURIComponent(p.id)}`).then((r) => (r.ok ? r.json() : [])),
            fetch(`/api/receta/${encodeURIComponent(p.id)}`).then((r) => (r.ok ? r.json() : { existe: false })),
          ]);
          out[p.id] = {
            total: Array.isArray(rv) ? rv.length : 0,
            analizados: Array.isArray(rv) ? rv.filter((v) => v.analizado_en || (v.analisis_ia && Object.keys(v.analisis_ia).length > 0)).length : 0,
            recetaExiste: Boolean(rr?.existe),
            recetaVersion: rr?.version ?? null,
          };
        } catch {
          out[p.id] = { total: 0, analizados: 0, recetaExiste: false, recetaVersion: null };
        }
      })
    );
    setResumenNichos(out);
  }, []);

  const cargarBase = useCallback(async () => {
    try {
      const [st, pf, cr] = await Promise.all([
        fetch('/api/status').then((r) => r.json()),
        fetch('/api/perfiles').then((r) => r.json()),
        fetch('/api/corridas?limit=12').then((r) => r.json()),
      ]);
      setStatus(st);
      const lista = Array.isArray(pf) ? pf : [];
      setPerfiles(lista);
      setCorridas(Array.isArray(cr) ? cr : []);
      if (lista.length > 0) {
        setNicho((prev) => (prev && lista.some((x) => x.id === prev) ? prev : lista[0].id));
        cargarResumenNichos(lista);
      }
    } catch {
      notify('Error conectando con la API local (127.0.0.1:8765).', 'error');
    }
  }, [cargarResumenNichos, notify]);

  const cargarVideos = useCallback(async (id) => {
    if (!id || id === 'undefined') return;
    setLoadingVideos(true);
    try {
      const res = await fetch(`/api/videos?nicho=${encodeURIComponent(id)}`);
      const data = await res.json();
      setVideos(Array.isArray(data) ? data : []);
    } catch {
      setVideos([]);
    } finally {
      setLoadingVideos(false);
    }
  }, []);

  const cargarReceta = useCallback(async (id) => {
    if (!id || id === 'undefined') return;
    setLoadingReceta(true);
    try {
      const res = await fetch(`/api/receta/${encodeURIComponent(id)}`);
      const data = await res.json();
      setRecetaData(data);
    } catch {
      setRecetaData({ existe: false });
    } finally {
      setLoadingReceta(false);
    }
  }, []);

  useEffect(() => {
    cargarBase();
  }, [cargarBase]);

  useEffect(() => {
    if (!nicho || nicho === 'undefined') return;
    if (tab === 'videos') cargarVideos(nicho);
    if (tab === 'formula') cargarReceta(nicho);
  }, [nicho, tab, cargarVideos, cargarReceta]);

  const limpiarTmp = async () => {
    setLimpiando(true);
    try {
      const res = await fetch('/api/clean', { method: 'POST' });
      const data = await res.json();
      notify(`_tmp limpio (${data.mb_limpiados ?? 0} MB liberados)`, 'ok');
      const st = await fetch('/api/status').then((r) => r.json());
      setStatus(st);
    } catch {
      notify('No se pudo limpiar _tmp.', 'error');
    } finally {
      setLimpiando(false);
    }
  };

  const guardarPerfil = async (payload, esEdicion) => {
    const url = esEdicion ? `/api/perfiles/${encodeURIComponent(payload.id)}` : '/api/perfiles';
    const res = await fetch(url, {
      method: esEdicion ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || 'Error al guardar perfil');
    notify(esEdicion ? `Perfil '${payload.id}' actualizado` : `Nicho '${payload.id}' creado`, 'ok');
    await cargarBase();
    if (!esEdicion) setNicho(payload.id);
  };

  const refrescarTodo = async () => {
    await cargarBase();
    if (nicho) {
      cargarVideos(nicho);
      cargarReceta(nicho);
    }
  };

  const tmpMb = Number(status?.tmp?.mb ?? 0);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-sky-500 to-violet-600 text-white shadow-lg shadow-sky-900/40">
              <IconRadar className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-bold leading-none text-white">Radar Viral</h1>
              <p className="mt-0.5 text-[11px] text-slate-400">Ingenieria inversa local · TikTok & YouTube</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {status?.pipeline_activo && (
              <button
                onClick={() => setTab('ejecucion')}
                className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/40 bg-sky-500/15 px-3 py-1 text-xs font-semibold text-sky-300"
              >
                <span className="h-2 w-2 animate-pulse rounded-full bg-sky-400" />
                Corriendo: {status.nicho_activo}
              </button>
            )}
            <div
              className={`rounded-full border px-3 py-1 font-mono text-xs font-semibold ${
                tmpMb === 0
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-amber-500/40 bg-amber-500/10 text-amber-300'
              }`}
            >
              _tmp: {tmpMb.toFixed(2)} MB
            </div>
            <button
              onClick={limpiarTmp}
              disabled={limpiando}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
            >
              <IconTrash className="w-3.5 h-3.5" />
              {limpiando ? 'Limpiando...' : 'Limpiar ahora'}
            </button>
          </div>
        </div>

        <div className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 sm:px-6">
          {TABS.map(({ id, label, Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`inline-flex shrink-0 items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition ${
                tab === id
                  ? 'border-sky-400 text-sky-400'
                  : 'border-transparent text-slate-400 hover:text-slate-100'
              }`}
            >
              <Icon className="w-4 h-4" />
              {label}
            </button>
          ))}
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {tab === 'inicio' && (
          <InicioView
            status={status}
            perfiles={perfiles}
            corridas={corridas}
            resumenNichos={resumenNichos}
            onNewRun={(id) => {
              setNicho(id);
              setTab('ejecucion');
            }}
            onViewFormula={(id) => {
              setNicho(id);
              setTab('formula');
            }}
            onViewVideos={(id) => {
              setNicho(id);
              setTab('videos');
            }}
            onSavePerfil={guardarPerfil}
          />
        )}

        {tab === 'ejecucion' && (
          <EjecucionView
            perfiles={perfiles}
            nicho={nicho}
            setNicho={setNicho}
            corridas={corridas}
            pipelineActivo={Boolean(status?.pipeline_activo)}
            onRunFinished={refrescarTodo}
            onGoVideos={(id) => {
              setNicho(id);
              setTab('videos');
            }}
            onGoFormula={(id) => {
              setNicho(id);
              setTab('formula');
            }}
            notify={notify}
          />
        )}

        {tab === 'videos' && (
          <VideosView
            perfiles={perfiles}
            nicho={nicho}
            setNicho={setNicho}
            videos={videos}
            loading={loadingVideos}
            onRefresh={() => cargarVideos(nicho)}
          />
        )}

        {tab === 'formula' && (
          <FormulaView
            perfiles={perfiles}
            nicho={nicho}
            setNicho={setNicho}
            recetaData={recetaData}
            loading={loadingReceta}
            onRefresh={() => cargarReceta(nicho)}
            onGoRun={(id) => {
              setNicho(id);
              setTab('ejecucion');
            }}
            notify={notify}
          />
        )}
      </main>

      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 rounded-xl border px-4 py-2.5 text-xs font-medium shadow-xl backdrop-blur ${
            toast.tipo === 'error'
              ? 'border-rose-500/40 bg-rose-950/90 text-rose-200'
              : 'border-emerald-500/40 bg-emerald-950/90 text-emerald-200'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}