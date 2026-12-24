import datetime
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from app.config import load_config, load_perfil
from app.db import get_db_connection
from app.ai_client import llamar_gemini_con_meta, extraer_json_robusto


def _calc_plano_medio(cortes_s: List[float], inicio: float, fin: float) -> Optional[float]:
    if fin <= inicio:
        return None
    internos = [t for t in cortes_s if inicio < t < fin]
    puntos = [inicio] + internos + [fin]
    segs = [puntos[i + 1] - puntos[i] for i in range(len(puntos) - 1) if puntos[i + 1] > puntos[i]]
    return float(np.mean(segs)) if segs else None


def _next_version_y_total(nicho_id: str) -> Tuple[int, int]:
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM recetas WHERE nicho = ?", (nicho_id,))
        version = int(cur.fetchone()[0] or 1)
        cur.execute("SELECT COUNT(*) FROM videos WHERE nicho = ?", (nicho_id,))
        total_vistos = int(cur.fetchone()[0] or 0)
        conn.close()
        return version, total_vistos
    except Exception:
        return 1, 0


def _validar_contrato(receta: Dict[str, Any]) -> None:
    config = load_config()
    contrato_path = Path(config["contrato_path"])
    if not contrato_path.exists():
        return
    contrato = json.loads(contrato_path.read_text(encoding="utf-8"))

    def _chk(ref: Any, act: Any, ruta: str = "") -> None:
        if isinstance(ref, dict):
            if not isinstance(act, dict):
                raise ValueError(f"Contrato invalido en {ruta}: se esperaba dict")
            for k, v in ref.items():
                if k not in act:
                    raise ValueError(f"Falta clave obligatoria en receta.json: {ruta}.{k}".strip("."))
                _chk(v, act[k], f"{ruta}.{k}" if ruta else k)

    _chk(contrato, receta)


def consolidar_receta(
    nicho_id: str,
    corrida_id: int,
    videos_analizados_data: List[Dict[str, Any]],
    tipo_analisis: Optional[str] = None,
) -> Tuple[str, str]:
    config = load_config()
    perfil = load_perfil(nicho_id)
    salidas_dir = Path(config["salidas_dir"]) / nicho_id
    salidas_dir.mkdir(parents=True, exist_ok=True)

    n = len(videos_analizados_data)
    version, total_vistos = _next_version_y_total(nicho_id)
    total_vistos = max(total_vistos, n)
    generada_en = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    videos_reales = [v for v in videos_analizados_data if v.get("_stats_reales") is not False]
    muestras_reales = len(videos_reales)
    confianza = "alta" if n >= 6 and muestras_reales >= 4 else ("media" if n >= 3 and muestras_reales >= 2 else "baja")

    duraciones = [float((v.get("metricas_duras") or {}).get("duracion_s") or v.get("duracion_s") or 0.0) for v in videos_analizados_data]
    duraciones = [d for d in duraciones if d > 0]
    cortes_totales_list = [int((v.get("metricas_duras") or {}).get("cortes_totales") or 0) for v in videos_analizados_data]
    primer_corte_list = [
        int(v["metricas_duras"]["primer_corte_ms"])
        for v in videos_analizados_data
        if (v.get("metricas_duras") or {}).get("primer_corte_ms") is not None
    ]
    sync_beat_list = [
        float(v["metricas_duras"]["cortes_en_beat_pct"])
        for v in videos_analizados_data
        if (v.get("metricas_duras") or {}).get("cortes_en_beat_pct") is not None
    ]
    sil_pct_list = [
        float(v["metricas_duras"]["silencios_pct"])
        for v in videos_analizados_data
        if (v.get("metricas_duras") or {}).get("silencios_pct") is not None
    ]
    scores_list = [float(v.get("score") or 0.0) for v in videos_reales if v.get("score") is not None]

    planos_hook, planos_cuerpo, planos_cierre, cadencias = [], [], [], []
    for v in videos_analizados_data:
        md = v.get("metricas_duras") or {}
        dur = float(md.get("duracion_s") or v.get("duracion_s") or 0.0)
        cortes_s = sorted(float(x) for x in (md.get("cortes_s") or []))
        if dur > 0:
            cadencias.append(dur / max(1, len(cortes_s) + 1))
            ph = _calc_plano_medio(cortes_s, 0.0, min(3.0, dur))
            if ph is not None:
                planos_hook.append(ph)
            if dur > 6.0:
                pc = _calc_plano_medio(cortes_s, 3.0, dur - 3.0)
                if pc is not None:
                    planos_cuerpo.append(pc)
            if dur > 3.0:
                pz = _calc_plano_medio(cortes_s, max(0.0, dur - 3.0), dur)
                if pz is not None:
                    planos_cierre.append(pz)

    if n == 0 or not duraciones:
        duracion_optima = {"min": None, "mediana": None, "max": None, "iqr": "sin_muestra"}
    else:
        duracion_optima = {
            "min": round(float(np.min(duraciones)), 1),
            "mediana": round(float(np.median(duraciones)), 1),
            "max": round(float(np.max(duraciones)), 1),
            "iqr": round(float(np.percentile(duraciones, 75) - np.percentile(duraciones, 25)), 1) if len(duraciones) >= 2 else 0.0,
        }

    if not cortes_totales_list:
        cortes_mediana = None
        cortes_iqr = "sin_muestra"
    else:
        cortes_mediana = int(round(float(np.median(cortes_totales_list))))
        cortes_iqr = int(round(float(np.percentile(cortes_totales_list, 75) - np.percentile(cortes_totales_list, 25)))) if len(cortes_totales_list) >= 2 else 0

    if not primer_corte_list:
        primer_corte_ms = {"p25": None, "mediana": None, "p75": None, "iqr": "sin_muestra"}
    else:
        primer_corte_ms = {
            "p25": int(round(float(np.percentile(primer_corte_list, 25)))),
            "mediana": int(round(float(np.percentile(primer_corte_list, 50)))),
            "p75": int(round(float(np.percentile(primer_corte_list, 75)))),
            "iqr": int(round(float(np.percentile(primer_corte_list, 75) - np.percentile(primer_corte_list, 25)))) if len(primer_corte_list) >= 2 else 0,
        }

    ph_med = round(float(np.median(planos_hook)), 2) if planos_hook else None
    ph_iqr = round(float(np.percentile(planos_hook, 75) - np.percentile(planos_hook, 25)), 2) if len(planos_hook) >= 2 else "sin_muestra"
    pc_med = round(float(np.median(planos_cuerpo)), 2) if planos_cuerpo else None
    pc_iqr = round(float(np.percentile(planos_cuerpo, 75) - np.percentile(planos_cuerpo, 25)), 2) if len(planos_cuerpo) >= 2 else "sin_muestra"
    pz_med = round(float(np.median(planos_cierre)), 2) if planos_cierre else None
    pz_iqr = round(float(np.percentile(planos_cierre, 75) - np.percentile(planos_cierre, 25)), 2) if len(planos_cierre) >= 2 else "sin_muestra"

    dur_media_plano = {
        "hook_0_3s": {"mediana": ph_med, "iqr": ph_iqr},
        "cuerpo": {"mediana": pc_med, "iqr": pc_iqr},
        "cierre": {"mediana": pz_med, "iqr": pz_iqr},
    }

    if not cadencias:
        cadencia_resets = {"mediana": None, "iqr": "sin_muestra"}
    else:
        cadencia_resets = {
            "mediana": round(float(np.median(cadencias)), 2),
            "iqr": round(float(np.percentile(cadencias, 75) - np.percentile(cadencias, 25)), 2) if len(cadencias) >= 2 else 0.0,
        }

    if not sync_beat_list:
        cortes_en_beat_pct = {"mediana": None, "iqr": "sin_muestra"}
    else:
        cortes_en_beat_pct = {
            "mediana": round(float(np.median(sync_beat_list)), 1),
            "iqr": round(float(np.percentile(sync_beat_list, 75) - np.percentile(sync_beat_list, 25)), 1) if len(sync_beat_list) >= 2 else 0.0,
        }

    if not sil_pct_list:
        silencios_tacticos_pct = {"mediana": None, "iqr": "sin_muestra"}
    else:
        silencios_tacticos_pct = {
            "mediana": round(float(np.median(sil_pct_list)), 1),
            "iqr": round(float(np.percentile(sil_pct_list, 75) - np.percentile(sil_pct_list, 25)), 1) if len(sil_pct_list) >= 2 else 0.0,
        }

    score_stats = {
        "mediana": round(float(np.median(scores_list)), 2) if scores_list else None,
        "iqr": round(float(np.percentile(scores_list, 75) - np.percentile(scores_list, 25)), 2) if len(scores_list) >= 2 else "sin_muestra",
    }

    ia_validos = [v.get("analisis_ia") or {} for v in videos_analizados_data if not (v.get("analisis_ia") or {}).get("error_ia")]
    denom_ia = max(1, len(ia_validos))
    usa_loop_pct = int(round(100 * sum(1 for a in ia_validos if a.get("usa_loop")) / denom_ia)) if ia_validos else 0
    caja_fondo_pct = int(round(100 * sum(1 for a in ia_validos if a.get("subtitulos_con_caja_fondo")) / denom_ia)) if ia_validos else 0
    zoom_list = [int(a.get("zoom_punch_estimados") or 0) for a in ia_validos if a.get("zoom_punch_estimados") is not None]
    zoom_mediana = int(round(float(np.median(zoom_list)))) if zoom_list else 0

    trans_counter: Counter = Counter()
    for a in ia_validos:
        for tr in set(a.get("transiciones_observadas") or []):
            trans_counter[str(tr)] += 1
    transiciones_calc = [
        {"tipo": k, "frecuencia_pct": int(round(100 * cnt / denom_ia)), "duracion_frames_60fps": 0 if "seco" in k else 6}
        for k, cnt in trans_counter.most_common(4)
    ]

    plataformas_inc = sorted(list({str(v.get("plataforma") or "") for v in videos_analizados_data if v.get("plataforma")}))
    videos_reales = [v for v in videos_analizados_data if v.get("_stats_reales") is not False]
    referentes_top = []
    for v in sorted(videos_reales, key=lambda x: float(x.get("score") or 0), reverse=True)[:5]:
        md = v.get("metricas_duras") or {}
        ia = v.get("analisis_ia") or {}
        referentes_top.append({
            "plataforma": str(v.get("plataforma") or "tiktok"),
            "url": str(v.get("url") or ""),
            "autor": str(v.get("autor") or "Desconocido"),
            "score": float(v.get("score") or 0.0),
            "duracion_s": round(float(md.get("duracion_s") or v.get("duracion_s") or 0.0), 1),
            "primer_corte_ms": int(md["primer_corte_ms"]) if md.get("primer_corte_ms") is not None else 0,
            "nota_clave": str(ia.get("nota_clave") or ia.get("hook_analisis") or "")[:140],
        })

    resumen_inputs = []
    for v in videos_analizados_data:
        md = v.get("metricas_duras") or {}
        ia = v.get("analisis_ia") or {}
        resumen_inputs.append({
            "plataforma": v.get("plataforma"),
            "duracion_s": md.get("duracion_s"),
            "cortes_totales": md.get("cortes_totales"),
            "primer_corte_ms": md.get("primer_corte_ms"),
            "cortes_en_beat_pct": md.get("cortes_en_beat_pct"),
            "analisis": {k: ia.get(k) for k in (
                "hook_tipo", "hook_analisis", "hook_visual", "hook_texto_pantalla",
                "hook_audio_inicio", "primer_estimulo_ms", "patrones_visuales",
                "subtitulos_zona", "subtitulos_palabras_por_golpe", "subtitulos_animacion",
                "overlays_observados", "audio_voz_vs_musica", "sfx_observados",
                "cta_tipo", "cta_inicio_antes_fin_s", "cta_estructura",
                "errores_evitar", "reglas_accionables"
            ) if k in ia},
        })

    prompt_synth = f"""
Eres director de edicion de videos cortos. Sintetiza SOLO los patrones reales observados en {n} video(s) del nicho "{perfil.get('nombre', nicho_id)}".
Contexto del nicho: {perfil.get('contexto_reglas', '')}
NO inventes metricas ni asumas un nicho distinto. Basate UNICAMENTE en los analisis recibidos abajo.

Analisis por video:
{json.dumps(resumen_inputs, ensure_ascii=False, indent=2)}

En reglas_accionables_claude_code devuelve entre 5 y 8 reglas concretas (cubriendo hook, ritmo/cortes, visual/encuadre, texto/subtitulos, audio/SFX y cierre/CTA), basadas estrictamente en la evidencia medida.
Devuelve UNICAMENTE JSON valido con esta estructura exacta:
{{
  "resumen_ejecutivo": {{
    "que_gana_en_este_nicho": "Sintesis directa basada en los videos analizados",
    "errores_que_matan_retencion": ["error concreto 1", "error 2"]
  }},
  "hook_0_3s": {{
    "ventana_critica_ms": 1500,
    "patrones_repetidos": [
      {{
        "patron": "Nombre corto del patron real",
        "frecuencia_n": 1,
        "total": {n},
        "porcentaje": 100,
        "primer_estimulo_ms": 300,
        "visual": "Que se ve realmente",
        "texto_pantalla": "Patron de texto o 'ninguno'",
        "audio_inicio": "Patron de audio inicial"
      }}
    ],
    "estructuras_apertura": ["estructura real 1"]
  }},
  "estructura_timeline": [
    {{
      "fase": "hook",
      "rango_pct_inicio": 0,
      "rango_pct_fin": 15,
      "duracion_tipica_s": 3.0,
      "objetivo": "Objetivo real",
      "tipo_planos": ["plano 1"],
      "energia_audio": "alta"
    }},
    {{
      "fase": "desarrollo",
      "rango_pct_inicio": 15,
      "rango_pct_fin": 85,
      "duracion_tipica_s": 15.0,
      "objetivo": "Objetivo real",
      "tipo_planos": ["plano 2"],
      "energia_audio": "media"
    }},
    {{
      "fase": "cta",
      "rango_pct_inicio": 85,
      "rango_pct_fin": 100,
      "duracion_tipica_s": 3.0,
      "objetivo": "Objetivo real",
      "tipo_planos": ["plano final"],
      "energia_audio": "alta"
    }}
  ],
  "tipografia_y_subtitulos": {{
    "zona_pantalla": "Observada",
    "palabras_por_golpe": "Observada",
    "animacion_entrada": "Observada",
    "resaltado_palabra_activa": false
  }},
  "elementos_fijos": ["overlay repetido real"],
  "ratio_voz_vs_musica": "Observado",
  "sfx_clave": [{{"momento": "ej. inicio", "uso": "descripcion", "frecuencia_pct": 100}}],
  "patrones_cta": [{{"tipo": "tipo observado", "inicio_antes_del_fin_s": 3.0, "frecuencia_pct": 100, "estructura": "estructura observada"}}],
  "reglas_accionables_claude_code": [
    {{
      "id": "R01",
      "categoria": "hook",
      "regla": "Regla accionable basada en los videos",
      "valor_objetivo": "Objetivo concreto",
      "evidencia_ratio": "1/{n}",
      "prioridad": "alta"
    }}
  ]
}}
"""

    synth: Dict[str, Any] = {}
    if ia_validos:
        try:
            txt_s, _ = llamar_gemini_con_meta(prompt=prompt_synth)
            synth = extraer_json_robusto(txt_s)
        except Exception:
            synth = {}

    dur_med = duracion_optima["mediana"] or 20.0
    fallback_patrones = [
        {
            "patron": str(a.get("hook_tipo") or "Apertura directa"),
            "frecuencia_n": 1,
            "total": n,
            "porcentaje": int(round(100 / max(1, n))),
            "primer_estimulo_ms": int(a.get("primer_estimulo_ms") or 0),
            "visual": str(a.get("hook_visual") or a.get("hook_analisis") or "-")[:160],
            "texto_pantalla": str(a.get("hook_texto_pantalla") or "-"),
            "audio_inicio": str(a.get("hook_audio_inicio") or "-"),
        }
        for a in ia_validos[:3]
    ]
    reglas_raw = list(synth.get("reglas_accionables_claude_code") or [])
    if len(reglas_raw) < 3:
        vistos_r = {str(r.get("regla") or "").strip().lower() for r in reglas_raw}
        for a in ia_validos:
            for r in (a.get("reglas_accionables") or []):
                txt_r = str(r.get("regla") or "").strip()
                if not txt_r or txt_r.lower() in vistos_r:
                    continue
                vistos_r.add(txt_r.lower())
                reglas_raw.append({
                    "id": f"R{len(reglas_raw) + 1:02d}",
                    "categoria": str(r.get("categoria") or "ritmo"),
                    "regla": txt_r,
                    "valor_objetivo": str(r.get("valor_objetivo") or ""),
                    "evidencia_ratio": f"1/{n}",
                    "prioridad": str(r.get("prioridad") or "media"),
                })
                if len(reglas_raw) >= 8:
                    break
            if len(reglas_raw) >= 8:
                break

    errores_fb: List[str] = []
    for a in ia_validos:
        for er in (a.get("errores_evitar") or []):
            if er and er not in errores_fb:
                errores_fb.append(str(er))

    first_ia = ia_validos[0] if ia_validos else {}
    res_ej = synth.get("resumen_ejecutivo") or {
        "que_gana_en_este_nicho": str(first_ia.get("nota_clave") or f"Basado en {n} video(s) medido(s) de {nicho_id}."),
        "errores_que_matan_retencion": errores_fb[:4] or ["Sin suficientes videos para inferir errores recurrentes"],
    }
    if not videos_reales and n > 0:
        if isinstance(res_ej, dict):
            res_ej["que_gana_en_este_nicho"] += " [Aviso: No hay muestras de estadísticas reales; se excluyen de promedios y métricas agregadas de engagement]."

    receta_dict: Dict[str, Any] = {
        "schema_version": "1.0",
        "meta": {
            "nicho": nicho_id,
            "version": version,
            "generada_en": generada_en,
            "videos_vistos_total": total_vistos,
            "videos_top_analizados": n,
            "n": n,
            "muestras_reales": len(videos_reales),
            "plataformas_incluidas": plataformas_inc or perfil.get("plataformas", []),
            "confianza_global": "baja" if (n < 3 or not videos_reales) else confianza,
            "score_stats": score_stats,
        },
        "resumen_ejecutivo": res_ej,
        "metricas_ritmo": {
            "duracion_optima_s": duracion_optima,
            "cortes_totales_mediana": cortes_mediana,
            "cortes_totales_iqr": cortes_iqr,
            "primer_corte_ms": primer_corte_ms,
            "duracion_media_plano_s": dur_media_plano,
            "cadencia_resets_visuales_s": cadencia_resets,
            "cortes_en_beat_pct": cortes_en_beat_pct,
            "silencios_tacticos_pct": silencios_tacticos_pct,
        },
        "hook_0_3s": synth.get("hook_0_3s") or {
            "ventana_critica_ms": 1500,
            "patrones_repetidos": fallback_patrones,
            "estructuras_apertura": [str(a.get("hook_tipo")) for a in ia_validos if a.get("hook_tipo")][:3],
        },
        "estructura_timeline": synth.get("estructura_timeline") or [
            {"fase": "hook", "rango_pct_inicio": 0, "rango_pct_fin": 15, "duracion_tipica_s": round(min(3.0, dur_med * 0.15), 1), "objetivo": "Captar atencion inicial", "tipo_planos": [], "energia_audio": "alta"},
            {"fase": "desarrollo", "rango_pct_inicio": 15, "rango_pct_fin": 85, "duracion_tipica_s": round(dur_med * 0.70, 1), "objetivo": "Desarrollo principal", "tipo_planos": [], "energia_audio": "media"},
            {"fase": "cta", "rango_pct_inicio": 85, "rango_pct_fin": 100, "duracion_tipica_s": round(dur_med * 0.15, 1), "objetivo": "Cierre / accion", "tipo_planos": [], "energia_audio": "alta"},
        ],
        "animaciones_y_visual": {
            "transiciones_dominantes": transiciones_calc,
            "tipografia_y_subtitulos": {
                "zona_pantalla": str((synth.get("tipografia_y_subtitulos") or {}).get("zona_pantalla") or first_ia.get("subtitulos_zona") or "No observado"),
                "palabras_por_golpe": str((synth.get("tipografia_y_subtitulos") or {}).get("palabras_por_golpe") or first_ia.get("subtitulos_palabras_por_golpe") or "No observado"),
                "animacion_entrada": str((synth.get("tipografia_y_subtitulos") or {}).get("animacion_entrada") or first_ia.get("subtitulos_animacion") or "No observado"),
                "resaltado_palabra_activa": bool((synth.get("tipografia_y_subtitulos") or {}).get("resaltado_palabra_activa", False)),
                "con_caja_fondo_pct": caja_fondo_pct,
            },
            "overlays_y_movimiento": {
                "zoom_punch_por_video_mediana": zoom_mediana,
                "escala_min_sugerida": 1.05,
                "elementos_fijos": synth.get("elementos_fijos") or (first_ia.get("overlays_observados") or [])[:5],
            },
        },
        "audio_y_sincronia": {
            "ratio_voz_vs_musica": str(synth.get("ratio_voz_vs_musica") or first_ia.get("audio_voz_vs_musica") or "No determinado"),
            "cortes_en_beat_pct": cortes_en_beat_pct,
            "silencios_tacticos_pct": silencios_tacticos_pct,
            "sfx_clave": synth.get("sfx_clave") or [],
        },
        "cierre_y_cta": {
            "patrones_cta": synth.get("patrones_cta") or (
                [{
                    "tipo": str(first_ia.get("cta_tipo") or "cierre"),
                    "inicio_antes_del_fin_s": float(first_ia.get("cta_inicio_antes_fin_s") or 3.0),
                    "frecuencia_pct": int(round(100 / max(1, n))),
                    "estructura": str(first_ia.get("cta_estructura") or first_ia.get("cierre_cta") or ""),
                }] if first_ia.get("cierre_cta") else []
            ),
            "usa_loop_pct": usa_loop_pct,
        },
        "reglas_accionables_claude_code": reglas_raw,
        "referentes_top": referentes_top,
    }

    _validar_contrato(receta_dict)

    lines = [
        f"# Formula Viral: {perfil.get('nombre', nicho_id)} (v{version})",
        "",
        f"- **Nicho:** `{nicho_id}`",
        f"- **Generada:** `{generada_en}`",
        f"- **Contexto muestral:** n = {n} (muestras reales con stats: {muestras_reales}), Confianza: `{confianza}`, Dispersión (duración IQR): {duracion_optima.get('iqr', 'sin_muestra')}s",
        f"- **Confianza global:** `{confianza}` ({n} analizados / {total_vistos} vistos en DB)",
        f"- **Plataformas:** {', '.join(receta_dict['meta']['plataformas_incluidas']) or '-'}",
    ]
    if n < 5 or muestras_reales == 0:
        lines.append("")
        lines.append(f"> **⚠️ Nota de Limitaciones:** Muestra chica (n={n}, muestras reales={muestras_reales}). Los valores presentados son indicativos y no deben considerarse una verdad estadística universal.")
    lines.append("")
    lines.extend([
        "## Resumen Ejecutivo",
        receta_dict["resumen_ejecutivo"].get("que_gana_en_este_nicho", ""),
        "",
        "### Errores que matan retencion",
    ])
    for e in receta_dict["resumen_ejecutivo"].get("errores_que_matan_retencion", []):
        lines.append(f"- {e}")

    if tipo_analisis == "animacion_narrativa":
        lines += [
            "",
            "## Plantilla traducible a escenas de Remotion",
            "- **Duración sugerida (35–60s):** Adaptar gancho y ritmo de los videos analizados al guion narrativo del nicho seleccionado.",
            "- **Estructura por Beats:**",
            "  - *Setup (0–5s):* Gancho visual fuerte + pregunta o premisa inmersiva (estilo low poly / 3D animado).",
            "  - *Escalada (5–25s):* Desarrollo narrativo con cambios de plano cada 2–3s y subtítulos dinámicos de alto contraste.",
            "  - *Giro (25–45s):* Clímax de la historia o revelación principal.",
            "  - *Cliffhanger / Cierre (45–60s):* 'PART 1' o loop narrativo para maximizar retención y repetición.",
            "- **Encuadre y Escenografía:** Plano medio / cámara estática con zoom lento y elementos visuales reutilizables.",
        ]

    def _fmt_stat(val: Any, unit: str = "") -> str:
        if isinstance(val, dict):
            med = val.get("mediana")
            iqr = val.get("iqr")
            if med is None:
                return "N/D"
            if iqr is not None and iqr != "sin_muestra":
                return f"{med}{unit} (IQR {iqr})"
            return f"{med}{unit}"
        return "N/D" if val is None else f"{val}{unit}"

    lines += [
        "",
        "## Metricas de Ritmo (medidas en Python/FFmpeg)",
        f"- **Duracion optima:** {duracion_optima['mediana']}s (min {duracion_optima['min']}s - max {duracion_optima['max']}s)",
        f"- **Primer corte (ms):** mediana `{primer_corte_ms['mediana']}` (p25 `{primer_corte_ms['p25']}` / p75 `{primer_corte_ms['p75']}`)",
        f"- **Cortes totales (mediana):** {cortes_mediana}",
        f"- **Plano medio (hook / cuerpo / cierre):** {_fmt_stat(dur_media_plano['hook_0_3s'], 's')} / {_fmt_stat(dur_media_plano['cuerpo'], 's')} / {_fmt_stat(dur_media_plano['cierre'], 's')}",
        f"- **Cadencia resets visuales:** cada {_fmt_stat(cadencia_resets, 's')}",
        f"- **Cortes en beat:** {_fmt_stat(cortes_en_beat_pct, '%')} | **Silencios:** {_fmt_stat(silencios_tacticos_pct, '%')} | **Loop cierre:** {usa_loop_pct}%",
        "",
        "## Patrones de Hook (0-3s)",
    ]
    for p in receta_dict["hook_0_3s"].get("patrones_repetidos", []):
        lines.append(f"- **{p.get('patron')}** ({p.get('frecuencia_n')}/{p.get('total')} - {p.get('porcentaje')}%): Visual: {p.get('visual')} | Texto: {p.get('texto_pantalla')} | Audio: {p.get('audio_inicio')}")

    lines += ["", "## Reglas Accionables para Claude Code"]
    for rg in receta_dict["reglas_accionables_claude_code"]:
        lines.append(f"- **[{rg.get('id')}] ({str(rg.get('categoria', '')).upper()} | {rg.get('prioridad')}):** {rg.get('regla')} -> Objetivo: `{rg.get('valor_objetivo')}` (Evidencia: {rg.get('evidencia_ratio')})")

    lines += ["", "## Referentes Top"]
    for rf in referentes_top:
        lines.append(f"- [{rf['plataforma'].upper()}] **{rf['autor']}** (score `{rf['score']}`, {rf['duracion_s']}s, 1er corte `{rf['primer_corte_ms']}ms`) - {rf['url']}")

    md_content = "\n".join(lines) + "\n"
    json_str = json.dumps(receta_dict, ensure_ascii=False, indent=2)

    for target, data_str in ((salidas_dir / "receta.json", json_str), (salidas_dir / "receta.md", md_content)):
        fd, tmp_file = tempfile.mkstemp(dir=str(salidas_dir), text=True)
        os.close(fd)
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                f.write(data_str)
            os.replace(tmp_file, target)
        except Exception:
            try:
                os.unlink(tmp_file)
            except Exception:
                pass
            raise

    return json_str, md_content
