import React, { useState } from 'react';
import MarkdownView from './MarkdownView.jsx';
import { IconCopy, IconCheck, IconDownload, IconExternal, IconPlay, IconRefresh } from './Icons.jsx';

const PHASE_COLORS = {
  hook: 'bg-violet-500/25 border-violet-400/50 text-violet-200',
  desarrollo: 'bg-sky-500/20 border-sky-400/50 text-sky-200',
  climax_reveal: 'bg-amber-500/20 border-amber-400/50 text-amber-200',
  cta: 'bg-emerald-500/20 border-emerald-400/50 text-emerald-200',
};

export default function FormulaView({ perfiles, nicho, setNicho, recetaData, loading, onRefresh, onGoRun, notify }) {
  const [modo, setModo] = useState('visual');
  const [catFiltro, setCatFiltro] = useState('todas');
  const [copiado, setCopiado] = useState('');

  const copiar = async (texto, tag) => {
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado(tag);
      notify?.(`${tag} copiado al portapapeles`, 'ok');
      setTimeout(() => setCopiado(''), 1800);
    } catch {
      notify?.('No se pudo copiar al portapapeles.', 'error');
    }
  };

  const descargarJson = () => {
    if (!recetaData?.receta_json) return;
    const blob = new Blob([JSON.stringify(recetaData.receta_json, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${nicho}_receta_v${recetaData.version || 1}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const fmtMetric = (v) => {
    if (v == null) return '-';
    if (typeof v === 'object') return v.mediana ?? '-';
    return v;
  };

  const r = recetaData?.receta_json;
  const meta = r?.meta || {};
  const ritmo = r?.metricas_ritmo || {};
  const hook = r?.hook_0_3s || {};
  const anim = r?.animaciones_y_visual || {};
  const audio = r?.audio_y_sincronia || {};
  const cierre = r?.cierre_y_cta || {};
  const reglas = r?.reglas_accionables_claude_code || [];
  const fases = r?.estructura_timeline || [];
  const referentes = r?.referentes_top || [];

  const categorias = ['todas', ...Array.from(new Set(reglas.map((x) => x.categoria).filter(Boolean)))];
  const reglasVis = catFiltro === 'todas' ? reglas : reglas.filter((x) => x.categoria === catFiltro);

  const conf = String(meta.confianza_global || 'media').toLowerCase();
  const confCls = conf === 'alta'
    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
    : conf === 'baja'
    ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
    : 'bg-amber-500/15 text-amber-300 border-amber-500/30';

  return (
    <div className="space-y-5">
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

          {recetaData?.existe && (
            <>
              <span className="rounded-md bg-slate-800 px-2 py-1 font-mono text-[11px] text-slate-200">v{recetaData.version}</span>
              <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${confCls}`}>
                Confianza: {meta.confianza_global || '-'}
              </span>
              <span className="text-xs text-slate-400">
                Top: {meta.videos_top_analizados ?? 0} / Vistos: {meta.videos_vistos_total ?? 0}
              </span>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {recetaData?.existe && (
            <>
              <div className="flex overflow-hidden rounded-lg border border-slate-700 bg-slate-950 text-xs">
                <button onClick={() => setModo('visual')} className={`px-3 py-1.5 font-medium ${modo === 'visual' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-white'}`}>Visual</button>
                <button onClick={() => setModo('md')} className={`px-3 py-1.5 font-medium ${modo === 'md' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-white'}`}>receta.md</button>
              </div>
              <button
                onClick={() => copiar(JSON.stringify(r, null, 2), 'JSON')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500"
              >
                {copiado === 'JSON' ? <IconCheck className="w-3.5 h-3.5" /> : <IconCopy className="w-3.5 h-3.5" />}
                Copiar JSON
              </button>
              <button
                onClick={() => copiar(recetaData.receta_md || '', 'MD')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700"
              >
                {copiado === 'MD' ? <IconCheck className="w-3.5 h-3.5" /> : <IconCopy className="w-3.5 h-3.5" />}
                Copiar MD
              </button>
              <button
                onClick={descargarJson}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700"
              >
                <IconDownload className="w-3.5 h-3.5" /> Descargar
              </button>
            </>
          )}
          <button onClick={onRefresh} className="rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800 hover:text-white" title="Recargar">
            <IconRefresh className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {loading ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-12 text-center text-sm text-slate-400">Cargando formula...</div>
      ) : !recetaData?.existe ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-slate-700 bg-slate-900/40 p-12 text-center">
          <p className="text-base font-semibold text-white">Aun no hay receta generada para "{nicho}"</p>
          <p className="max-w-md text-xs text-slate-400">
            Corre una investigacion desde Ejecucion para medir cortes, audio y patrones reales de los videos ganadores.
          </p>
          <button onClick={() => onGoRun(nicho)} className="mt-2 inline-flex items-center gap-2 rounded-xl bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500">
            <IconPlay className="w-3.5 h-3.5" /> Ir a Ejecucion
          </button>
        </div>
      ) : modo === 'md' ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
          <MarkdownView content={recetaData.receta_md} />
        </div>
      ) : (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-800 bg-gradient-to-br from-slate-900 via-slate-900 to-sky-950/40 p-5">
            <div className="text-xs font-semibold uppercase tracking-wide text-sky-400">Resumen ejecutivo</div>
            <p className="mt-2 text-sm leading-relaxed text-slate-100">{r?.resumen_ejecutivo?.que_gana_en_este_nicho || '-'}</p>
            {(r?.resumen_ejecutivo?.errores_que_matan_retencion || []).length > 0 && (
              <div className="mt-4">
                <div className="mb-1.5 text-[11px] font-semibold text-rose-300">Errores que matan retencion</div>
                <div className="flex flex-wrap gap-1.5">
                  {r.resumen_ejecutivo.errores_que_matan_retencion.map((err, i) => (
                    <span key={i} className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-xs text-rose-200">{err}</span>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
              <div className="text-[11px] text-slate-400">Duracion optima</div>
              <div className="mt-1 text-xl font-bold text-white">{ritmo.duracion_optima_s?.mediana ?? '-'}s</div>
              <div className="text-[10px] text-slate-500">min {ritmo.duracion_optima_s?.min ?? '-'}s · max {ritmo.duracion_optima_s?.max ?? '-'}s</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
              <div className="text-[11px] text-slate-400">Primer corte (mediana)</div>
              <div className="mt-1 text-xl font-bold text-amber-300">{ritmo.primer_corte_ms?.mediana ?? '-'} ms</div>
              <div className="text-[10px] text-slate-500">p25 {ritmo.primer_corte_ms?.p25 ?? '-'} · p75 {ritmo.primer_corte_ms?.p75 ?? '-'}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
              <div className="text-[11px] text-slate-400">Cortes totales (mediana)</div>
              <div className="mt-1 text-xl font-bold text-sky-400">{ritmo.cortes_totales_mediana ?? '-'}</div>
              <div className="text-[10px] text-slate-500">resets c/{fmtMetric(ritmo.cadencia_resets_visuales_s)}s</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
              <div className="text-[11px] text-slate-400">Plano hook / cuerpo</div>
              <div className="mt-1 text-xl font-bold text-violet-300">{fmtMetric(ritmo.duracion_media_plano_s?.hook_0_3s)}s / {fmtMetric(ritmo.duracion_media_plano_s?.cuerpo)}s</div>
              <div className="text-[10px] text-slate-500">cierre {fmtMetric(ritmo.duracion_media_plano_s?.cierre)}s</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
              <div className="text-[11px] text-slate-400">Cortes en beat</div>
              <div className="mt-1 text-xl font-bold text-emerald-400">{fmtMetric(audio.cortes_en_beat_pct)}%</div>
              <div className="text-[10px] text-slate-500">loop cierre: {cierre.usa_loop_pct ?? 0}%</div>
            </div>
          </div>

          {fases.length > 0 && (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <h3 className="mb-3 text-sm font-bold text-white">Estructura de retencion</h3>
              <div className="flex h-11 w-full gap-1 overflow-hidden rounded-xl">
                {fases.map((f, i) => {
                  const width = Math.max(8, (Number(f.rango_pct_fin) || 0) - (Number(f.rango_pct_inicio) || 0));
                  const cls = PHASE_COLORS[f.fase] || 'bg-slate-800 border-slate-600 text-slate-200';
                  return (
                    <div
                      key={i}
                      style={{ flexGrow: width }}
                      className={`flex flex-col justify-center overflow-hidden rounded-lg border px-2 text-center ${cls}`}
                      title={`${f.fase}: ${f.objetivo}`}
                    >
                      <span className="truncate text-[10px] font-bold uppercase">{f.fase}</span>
                      <span className="truncate text-[9px] opacity-80">{f.duracion_tipica_s ?? '-'}s</span>
                    </div>
                  );
                })}
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {fases.map((f, i) => (
                  <div key={i} className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs">
                    <div className="flex justify-between">
                      <span className="font-bold uppercase text-white">{f.fase}</span>
                      <span className="font-mono text-[10px] text-slate-400">{f.rango_pct_inicio}-{f.rango_pct_fin}%</span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-300">{f.objetivo}</p>
                    <div className="mt-1.5 text-[10px] text-slate-500">Energia: {f.energia_audio || '-'}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">Patrones repetidos de Hook (0-3 s)</h3>
              <span className="font-mono text-[11px] text-violet-300">Ventana critica: {hook.ventana_critica_ms ?? 1500} ms</span>
            </div>
            {(hook.patrones_repetidos || []).length === 0 ? (
              <p className="text-xs text-slate-500">Sin patrones de hook registrados.</p>
            ) : (
              <div className="space-y-3">
                {hook.patrones_repetidos.map((pt, i) => (
                  <div key={i} className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-white">{pt.patron}</span>
                      <span className="font-mono text-xs text-violet-300">
                        {pt.frecuencia_n}/{pt.total} ({pt.porcentaje}%)
                      </span>
                    </div>
                    <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                      <div className="h-full rounded-full bg-gradient-to-r from-violet-500 to-sky-400" style={{ width: `${Math.min(100, Number(pt.porcentaje) || 0)}%` }} />
                    </div>
                    <div className="mt-2 grid gap-2 text-[11px] text-slate-300 sm:grid-cols-3">
                      <div><span className="text-slate-500">Visual:</span> {pt.visual || '-'}</div>
                      <div><span className="text-slate-500">Texto:</span> {pt.texto_pantalla || '-'}</div>
                      <div><span className="text-slate-500">Audio:</span> {pt.audio_inicio || '-'}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <h3 className="mb-3 text-sm font-bold text-white">Animaciones y Visual</h3>
              <div className="space-y-2">
                {(anim.transiciones_dominantes || []).map((tr, i) => (
                  <div key={i} className="flex items-center gap-3 text-xs">
                    <span className="w-24 font-mono text-slate-300">{tr.tipo}</span>
                    <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-800">
                      <div className="h-full bg-sky-400" style={{ width: `${Math.min(100, Number(tr.frecuencia_pct) || 0)}%` }} />
                    </div>
                    <span className="w-16 text-right font-mono text-slate-400">{tr.frecuencia_pct}%</span>
                  </div>
                ))}
              </div>
              <div className="mt-4 grid gap-2 rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <div><span className="text-slate-500">Zona subtitulos:</span> <span className="text-slate-200">{anim.tipografia_y_subtitulos?.zona_pantalla || '-'}</span></div>
                <div><span className="text-slate-500">Palabras/golpe:</span> <span className="text-slate-200">{anim.tipografia_y_subtitulos?.palabras_por_golpe || '-'}</span></div>
                <div><span className="text-slate-500">Entrada:</span> <span className="text-slate-200">{anim.tipografia_y_subtitulos?.animacion_entrada || '-'}</span></div>
                <div><span className="text-slate-500">Caja fondo %:</span> <span className="text-slate-200">{anim.tipografia_y_subtitulos?.con_caja_fondo_pct ?? 0}%</span></div>
                <div><span className="text-slate-500">Zoom punch mediana:</span> <span className="text-slate-200">{anim.overlays_y_movimiento?.zoom_punch_por_video_mediana ?? 0} · escala min {anim.overlays_y_movimiento?.escala_min_sugerida ?? 1.05}</span></div>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <h3 className="mb-3 text-sm font-bold text-white">Audio, Sincronia y CTA</h3>
              <div className="grid gap-2 rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <div><span className="text-slate-500">Ratio voz/musica:</span> <span className="text-slate-200">{audio.ratio_voz_vs_musica || '-'}</span></div>
                <div><span className="text-slate-500">Silencios tacticos:</span> <span className="text-slate-200">{fmtMetric(audio.silencios_tacticos_pct)}%</span></div>
                <div><span className="text-slate-500">Usa loop final:</span> <span className="text-slate-200">{cierre.usa_loop_pct ?? 0}%</span></div>
              </div>
              {(audio.sfx_clave || []).length > 0 && (
                <div className="mt-3 space-y-1.5">
                  <div className="text-[11px] font-semibold text-slate-400">SFX clave</div>
                  {audio.sfx_clave.map((s, i) => (
                    <div key={i} className="flex justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/50 px-3 py-1.5 text-xs">
                      <span className="text-slate-200">{s.momento}: <span className="text-slate-400">{s.uso}</span></span>
                      <span className="font-mono text-emerald-300">{s.frecuencia_pct}%</span>
                    </div>
                  ))}
                </div>
              )}
              {(cierre.patrones_cta || []).length > 0 && (
                <div className="mt-3 space-y-1.5">
                  <div className="text-[11px] font-semibold text-slate-400">Patrones CTA</div>
                  {cierre.patrones_cta.map((ct, i) => (
                    <div key={i} className="rounded-lg border border-slate-800 bg-slate-950/50 px-3 py-1.5 text-xs">
                      <div className="flex justify-between">
                        <span className="font-semibold text-white">{ct.tipo}</span>
                        <span className="font-mono text-sky-300">{ct.frecuencia_pct}% · -{ct.inicio_antes_del_fin_s}s</span>
                      </div>
                      <div className="text-[11px] text-slate-400">{ct.estructura}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white">Reglas accionables para Claude Code</h3>
              <div className="flex flex-wrap gap-1">
                {categorias.map((c) => (
                  <button
                    key={c}
                    onClick={() => setCatFiltro(c)}
                    className={`rounded-full px-2.5 py-0.5 text-[11px] capitalize ${catFiltro === c ? 'bg-sky-600 text-white' : 'bg-slate-800 text-slate-400 hover:text-white'}`}
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
            {reglasVis.length === 0 ? (
              <p className="text-xs text-slate-500">Sin reglas para esta categoria.</p>
            ) : (
              <div className="space-y-2">
                {reglasVis.map((rg, i) => (
                  <div key={rg.id || i} className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-bold text-sky-400">{rg.id}</span>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">{rg.categoria}</span>
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${rg.prioridad === 'alta' ? 'bg-rose-500/15 text-rose-300' : rg.prioridad === 'media' ? 'bg-amber-500/15 text-amber-300' : 'bg-slate-800 text-slate-400'}`}>
                          {rg.prioridad}
                        </span>
                      </div>
                      <p className="mt-1.5 text-slate-200">{rg.regla}</p>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                        {rg.valor_objetivo}
                      </div>
                      <div className="mt-1 text-[10px] text-slate-500">Evidencia: {rg.evidencia_ratio}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {referentes.length > 0 && (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <h3 className="mb-3 text-sm font-bold text-white">Referentes top usados</h3>
              <div className="space-y-2">
                {referentes.map((ref, i) => (
                  <div key={i} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2.5 text-xs">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${ref.plataforma === 'tiktok' ? 'bg-pink-500/15 text-pink-300' : 'bg-red-500/15 text-red-300'}`}>{ref.plataforma}</span>
                        <span className="font-semibold text-white">{ref.autor || 'Autor N/D'}</span>
                        <span className="font-mono text-emerald-400">score {Number(ref.score || 0).toFixed(2)}</span>
                        <span className="font-mono text-slate-400">{ref.duracion_s ?? '-'}s · 1er corte {ref.primer_corte_ms ?? '-'}ms</span>
                      </div>
                      {ref.nota_clave && <div className="mt-1 text-[11px] text-slate-400">{ref.nota_clave}</div>}
                    </div>
                    {ref.url && (
                      <a href={ref.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-sky-400 hover:bg-slate-800">
                        Abrir <IconExternal className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}