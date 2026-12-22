import React, { useState } from 'react';
import { IconPlus, IconEdit, IconPlay, IconSpark, IconFilm, IconKey, IconClock, IconX } from './Icons.jsx';

function slugify(str) {
  return String(str || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 32);
}

function PerfilModal({ inicial, onClose, onSave }) {
  const esEdicion = Boolean(inicial);
  const f0 = inicial?.filtros || {};
  const l0 = inicial?.limites || {};

  const [id, setId] = useState(inicial?.id || '');
  const [idTocado, setIdTocado] = useState(esEdicion);
  const [nombre, setNombre] = useState(inicial?.nombre || '');
  const [plataformas, setPlataformas] = useState(inicial?.plataformas || ['tiktok', 'youtube']);
  const [keywordsTxt, setKeywordsTxt] = useState((inicial?.keywords || []).join('\n'));
  const [seedAccountsTxt, setSeedAccountsTxt] = useState((inicial?.seed_accounts || []).join('\n'));
  const [minVistasTt, setMinVistasTt] = useState(f0.min_vistas_tiktok ?? 5000);
  const [minLikesTt, setMinLikesTt] = useState(f0.min_likes_tiktok ?? 500);
  const [minLikesRatio, setMinLikesRatio] = useState(f0.min_likes_ratio ?? 0.05);
  const [minSharesRatio, setMinSharesRatio] = useState(f0.min_compartidos_ratio ?? 0.005);
  const [minVistasYt, setMinVistasYt] = useState(f0.min_vistas_youtube ?? 10000);
  const [durMin, setDurMin] = useState(f0.duracion_min_s ?? 10);
  const [durMax, setDurMax] = useState(f0.duracion_max_s ?? 90);
  const [excluirTxt, setExcluirTxt] = useState((f0.excluir_palabras_regex || []).join('\n'));
  const [maxCand, setMaxCand] = useState(l0.max_candidatos_por_keyword ?? 15);
  const [topAnalizar, setTopAnalizar] = useState(l0.top_a_analizar ?? 10);
  const [contexto, setContexto] = useState(inicial?.contexto_reglas || '');
  const [guardando, setGuardando] = useState(false);
  const [err, setErr] = useState('');

  const togglePlat = (p) => {
    setPlataformas((prev) => (prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p]));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const cleanId = slugify(id);
    if (!cleanId) {
      setErr('Define un ID valido (letras, numeros o guion bajo).');
      return;
    }
    if (!nombre.trim()) {
      setErr('Escribe un nombre para el nicho.');
      return;
    }
    if (plataformas.length === 0) {
      setErr('Selecciona al menos una plataforma.');
      return;
    }
    setGuardando(true);
    setErr('');
    const payload = {
      ...(inicial || {}),
      id: esEdicion ? inicial.id : cleanId,
      nombre: nombre.trim(),
      idioma: inicial?.idioma || 'es',
      plataformas,
      keywords: keywordsTxt.split('\n').map((s) => s.trim()).filter(Boolean),
      seed_accounts: seedAccountsTxt.split('\n').map((s) => s.trim()).filter(Boolean),
      filtros: {
        ...(inicial?.filtros || {}),
        min_vistas_tiktok: Number(minVistasTt) || 0,
        min_likes_tiktok: Number(minLikesTt) || 0,
        min_likes_ratio: Number(minLikesRatio) || 0,
        min_compartidos_ratio: Number(minSharesRatio) || 0,
        min_vistas_youtube: Number(minVistasYt) || 0,
        duracion_min_s: Number(durMin) || 0,
        duracion_max_s: Number(durMax) || 120,
        excluir_palabras_regex: excluirTxt.split('\n').map((s) => s.trim()).filter(Boolean),
      },
      limites: {
        ...(inicial?.limites || {}),
        max_candidatos_por_keyword: Number(maxCand) || 15,
        top_a_analizar: Number(topAnalizar) || 10,
        max_recetas_historial: l0.max_recetas_historial ?? 5,
      },
      edicion_destino: inicial?.edicion_destino || {},
      foco_analisis: inicial?.foco_analisis || [
        'hook_0_3s',
        'ritmo_cortes_y_planos',
        'animaciones_texto_y_subtitulos',
        'transiciones_y_resets_visuales',
        'audio_sfx_y_sincronia',
        'cta_o_loop',
      ],
      contexto_reglas: contexto.trim(),
    };
    try {
      await onSave(payload, esEdicion);
      onClose();
    } catch (e2) {
      setErr(e2.message || 'No se pudo guardar el perfil.');
    } finally {
      setGuardando(false);
    }
  };

  const inputCls = 'w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-5 flex items-center justify-between">
          <h3 className="text-lg font-bold text-white">{esEdicion ? `Editar nicho: ${inicial.id}` : 'Nuevo nicho'}</h3>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <IconX />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Nombre visible</label>
              <input
                value={nombre}
                onChange={(e) => {
                  setNombre(e.target.value);
                  if (!esEdicion && !idTocado) setId(slugify(e.target.value));
                }}
                placeholder="Ej. AMD Ryzen & Radeon - Tech"
                className={inputCls}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">ID interno (archivo JSON)</label>
              <input
                value={id}
                disabled={esEdicion}
                onChange={(e) => {
                  setIdTocado(true);
                  setId(e.target.value);
                }}
                placeholder="amd_ryzen_shorts"
                className={`${inputCls} ${esEdicion ? 'opacity-60 cursor-not-allowed' : ''}`}
              />
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">Plataformas</label>
            <div className="flex gap-3">
              {['tiktok', 'youtube'].map((p) => (
                <label key={p} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-sm ${plataformas.includes(p) ? 'border-sky-500/60 bg-sky-500/10 text-sky-300' : 'border-slate-700 bg-slate-950 text-slate-400'}`}>
                  <input type="checkbox" checked={plataformas.includes(p)} onChange={() => togglePlat(p)} className="accent-sky-500" />
                  <span className="capitalize">{p}</span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <label className="text-xs font-medium text-slate-300">Keywords (una por linea)</label>
              <span className="text-[10px] text-slate-400">Busca por texto en YT/TT (se ignora en seeds_only). Ej: amd ryzen fps</span>
            </div>
            <textarea rows={4} value={keywordsTxt} onChange={(e) => setKeywordsTxt(e.target.value)} className={inputCls} placeholder="amd ryzen 9000 benchmark&#10;radeon rx unboxing shorts" />
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <label className="text-xs font-medium text-slate-300">Cuentas semilla TikTok (una por linea, @usuario o URL)</label>
              <span className="text-[10px] text-slate-400">Raspa directo esos perfiles sin buscador. Ej: @amd</span>
            </div>
            <textarea rows={3} value={seedAccountsTxt} onChange={(e) => setSeedAccountsTxt(e.target.value)} className={inputCls} placeholder="@amd&#10;@amdgaming" />
          </div>

          {plataformas.length === 0 ? (
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs text-slate-400">
              Selecciona al menos una plataforma (TikTok o YouTube) para mostrar sus filtros.
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {plataformas.includes('tiktok') && (
                <>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Min vistas TT</label>
                    <input type="number" value={minVistasTt} onChange={(e) => setMinVistasTt(e.target.value)} className={inputCls} />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">Min likes TT</label>
                    <input type="number" value={minLikesTt} onChange={(e) => setMinLikesTt(e.target.value)} className={inputCls} />
                  </div>
                </>
              )}
              {plataformas.includes('youtube') && (
                <div>
                  <label className="mb-1 block text-[11px] text-slate-400">Min vistas YT</label>
                  <input type="number" value={minVistasYt} onChange={(e) => setMinVistasYt(e.target.value)} className={inputCls} />
                </div>
              )}
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Top a analizar</label>
                <input type="number" value={topAnalizar} onChange={(e) => setTopAnalizar(e.target.value)} className={inputCls} />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Dur. min (s)</label>
                <input type="number" value={durMin} onChange={(e) => setDurMin(e.target.value)} className={inputCls} />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Dur. max (s)</label>
                <input type="number" value={durMax} onChange={(e) => setDurMax(e.target.value)} className={inputCls} />
              </div>
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-[11px] text-slate-400">Ratio likes</label>
                  <span className="text-[9px] text-slate-500">likes/vistas · ej. 0.05 = 500/10k</span>
                </div>
                <input type="number" step="0.005" value={minLikesRatio} onChange={(e) => setMinLikesRatio(e.target.value)} className={inputCls} />
              </div>
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-[11px] text-slate-400">Ratio shares</label>
                  <span className="text-[9px] text-slate-500">shares/vistas · ej. 0.005 = 50/10k</span>
                </div>
                <input type="number" step="0.001" value={minSharesRatio} onChange={(e) => setMinSharesRatio(e.target.value)} className={inputCls} />
              </div>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <div className="mb-1 flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">Excluir regex (una por linea)</label>
                <span className="text-[10px] text-slate-400">Ej: sorteo|giveaway</span>
              </div>
              <textarea rows={3} value={excluirTxt} onChange={(e) => setExcluirTxt(e.target.value)} className={`${inputCls} font-mono text-xs`} />
            </div>
            <div>
              <div className="mb-1 flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">Contexto y reglas del nicho</label>
                <span className="text-[10px] text-slate-400">Ej: foco en benchmarks</span>
              </div>
              <textarea rows={3} value={contexto} onChange={(e) => setContexto(e.target.value)} className={inputCls} placeholder="Ej. Analizar videos cortos de hardware AMD (Ryzen/Radeon), hooks de FPS, comparativas y claridad técnica." />
            </div>
          </div>

          <input type="hidden" value={maxCand} onChange={() => {}} />
          {err && <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">{err}</div>}

          <div className="flex justify-end gap-2 border-t border-slate-800 pt-4">
            <button type="button" onClick={onClose} className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800">
              Cancelar
            </button>
            <button type="submit" disabled={guardando} className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-500 disabled:opacity-50">
              {guardando ? 'Guardando...' : esEdicion ? 'Guardar cambios' : 'Crear nicho'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function InicioView({ status, perfiles, corridas, resumenNichos, onNewRun, onViewFormula, onViewVideos, onSavePerfil }) {
  const [modalPerfil, setModalPerfil] = useState(null);
  const [crearAbierto, setCrearAbierto] = useState(false);

  const ultimaCorridaDe = (nichoId) => corridas.find((c) => c.nicho === nichoId);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-white">Tus Nichos</h2>
          <p className="mt-1 text-sm text-slate-400">
            Cada nicho mantiene sus propias keywords, filtros, memoria antiduplicados y formula viral.
          </p>
        </div>
        <button
          onClick={() => setCrearAbierto(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-sky-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:bg-sky-500"
        >
          <IconPlus className="w-4 h-4" /> Nuevo nicho
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Nichos activos</div>
          <div className="mt-1 text-2xl font-bold text-white">{perfiles.length}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Videos registrados</div>
          <div className="mt-1 text-2xl font-bold text-sky-400">{status?.db?.videos ?? 0}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Recetas generadas</div>
          <div className="mt-1 text-2xl font-bold text-emerald-400">{status?.db?.recetas ?? 0}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="flex items-center gap-1.5 text-xs text-slate-400"><IconKey className="w-3.5 h-3.5" /> Llaves</div>
          <div className="mt-1 text-2xl font-bold text-amber-300">{status?.llaves_count ?? 0}</div>
        </div>
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {perfiles.map((p) => {
          const info = resumenNichos[p.id] || { total: 0, analizados: 0, recetaExiste: false, recetaVersion: null };
          const last = ultimaCorridaDe(p.id);
          const dMin = p.filtros?.duracion_min_s ?? 0;
          const dMax = p.filtros?.duracion_max_s ?? 90;

          return (
            <div key={p.id} className="flex flex-col rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg transition hover:border-slate-700">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <h3 className="truncate text-lg font-bold text-white">{p.nombre}</h3>
                    {info.recetaExiste && (
                      <span className="shrink-0 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                        v{info.recetaVersion}
                      </span>
                    )}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-slate-500">{p.id}</div>
                </div>
                <button
                  onClick={() => setModalPerfil(p)}
                  title="Editar perfil"
                  className="rounded-lg border border-slate-800 p-2 text-slate-400 hover:border-slate-700 hover:bg-slate-800 hover:text-white"
                >
                  <IconEdit className="w-4 h-4" />
                </button>
              </div>

              <div className="mt-3 flex flex-wrap gap-1.5">
                {(p.plataformas || []).map((pl) => (
                  <span
                    key={pl}
                    className={`rounded-md px-2 py-0.5 text-[11px] font-medium capitalize ${pl === 'tiktok' ? 'bg-pink-500/10 text-pink-300 border border-pink-500/20' : 'bg-red-500/10 text-red-300 border border-red-500/20'}`}
                  >
                    {pl}
                  </span>
                ))}
                <span className="rounded-md border border-slate-700/80 bg-slate-800/70 px-2 py-0.5 text-[11px] text-slate-300">
                  {dMin}-{dMax}s
                </span>
              </div>

              {p.contexto_reglas && (
                <p className="mt-3 line-clamp-2 text-xs leading-relaxed text-slate-400">{p.contexto_reglas}</p>
              )}

              <div className="mt-3 flex flex-wrap gap-1.5">
                {(p.keywords || []).slice(0, 3).map((kw, i) => (
                  <span key={i} className="rounded bg-slate-950 px-2 py-0.5 text-[11px] text-slate-300 border border-slate-800">
                    {kw}
                  </span>
                ))}
                {(p.keywords || []).length > 3 && (
                  <span className="rounded bg-slate-950 px-2 py-0.5 text-[11px] text-slate-500">
                    +{p.keywords.length - 3}
                  </span>
                )}
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2 rounded-xl border border-slate-800/80 bg-slate-950/60 p-3 text-xs">
                <div>
                  <div className="text-slate-500">Videos (analiz./total)</div>
                  <div className="mt-0.5 font-semibold text-white">{info.analizados} / {info.total}</div>
                </div>
                <div>
                  <div className="flex items-center gap-1 text-slate-500"><IconClock className="w-3 h-3" /> Ultima corrida</div>
                  <div className="mt-0.5 truncate font-semibold text-slate-200">
                    {last ? String(last.iniciada_en || '').slice(0, 16) : 'Nunca'}
                  </div>
                </div>
              </div>

              <div className="mt-4 flex gap-2 pt-1">
                <button
                  onClick={() => onNewRun(p.id)}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-sky-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-sky-500"
                >
                  <IconPlay className="w-3.5 h-3.5" /> Nueva corrida
                </button>
                <button
                  onClick={() => onViewFormula(p.id)}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:bg-slate-700"
                >
                  <IconSpark className="w-3.5 h-3.5 text-emerald-400" /> Formula
                </button>
                <button
                  onClick={() => onViewVideos(p.id)}
                  title="Ver videos analizados"
                  className="inline-flex items-center justify-center rounded-xl border border-slate-700 bg-slate-800/80 px-2.5 py-2 text-slate-300 transition hover:bg-slate-700 hover:text-white"
                >
                  <IconFilm className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          );
        })}

        <button
          onClick={() => setCrearAbierto(true)}
          className="flex min-h-[220px] flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-slate-700 bg-slate-900/30 p-6 text-slate-400 transition hover:border-sky-500/60 hover:bg-slate-900/60 hover:text-sky-300"
        >
          <div className="flex h-11 w-11 items-center justify-center rounded-full border border-slate-700 bg-slate-800">
            <IconPlus className="w-5 h-5" />
          </div>
          <span className="text-sm font-semibold">Agregar nuevo nicho</span>
          <span className="text-xs text-slate-500">Keywords, filtros y reglas aisladas</span>
        </button>
      </div>

      {(crearAbierto || modalPerfil) && (
        <PerfilModal
          inicial={modalPerfil}
          onClose={() => {
            setCrearAbierto(false);
            setModalPerfil(null);
          }}
          onSave={onSavePerfil}
        />
      )}
    </div>
  );
}
