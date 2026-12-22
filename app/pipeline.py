import inspect
import json
import time
import uuid
from typing import Any, Callable, Dict, List, Optional
from app.config import load_perfil
from app.db import init_db, crear_corrida, actualizar_corrida, insertar_video, guardar_analisis, guardar_receta
from app.cleanup import limpiar_tmp_completo, limpiar_video_tmp
from app.collectors.tiktok import colectar_tiktok, descargar_video_tiktok
from app.collectors.youtube import colectar_youtube, descargar_video_youtube
from app.analyzer.media import (
    obtener_info_ffprobe,
    detectar_cortes_ffmpeg,
    analizar_audio_rms_numpy,
    calcular_sincronia_corte_beat,
    transcribir_whisper,
)
from app.analyzer.visuals import extraer_frames_hook_y_storyboard
from app.analyzer.reverse_eng import analizar_video_multimodal
from app.consolidator import consolidar_receta


def _utc_now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())


def _safe_update_corrida(corrida_id: int, **kwargs: Any) -> None:
    try:
        actualizar_corrida(corrida_id, **kwargs)
    except TypeError:
        sig = inspect.signature(actualizar_corrida)
        filtered = {k: v for k, v in kwargs.items() if k in sig.parameters}
        if filtered:
            actualizar_corrida(corrida_id, **filtered)


def _intercalar_por_plataforma(tt: List[Dict[str, Any]], yt: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    i = 0
    while len(out) < limit and (i < len(tt) or i < len(yt)):
        if i < len(tt) and len(out) < limit:
            out.append(tt[i])
        if i < len(yt) and len(out) < limit:
            out.append(yt[i])
        i += 1
    return out


def ejecutar_corrida(
    nicho_id: str,
    limit: int = 3,
    plataformas: List[str] = ["tiktok", "youtube"],
    custom_keywords: Optional[List[str]] = None,
    dry_run: bool = False,
    search_mode: str = "auto",
    progress_callback: Optional[Callable[[str], None]] = None,
    stop_event: Optional[Any] = None,
    on_corrida_created: Optional[Callable[[int], None]] = None,
) -> Dict[str, Any]:
    def log_prog(msg: str) -> None:
        if progress_callback:
            progress_callback(msg)
        else:
            print(f"[Pipeline] {msg}")

    def check_stop() -> None:
        if stop_event and stop_event.is_set():
            raise InterruptedError("Corrida detenida por el usuario.")

    init_db()
    check_stop()
    total_bytes_limp = limpiar_tmp_completo()
    log_prog(f"Barrido inicial _tmp/: limpiados {total_bytes_limp} bytes.")

    run_id = str(uuid.uuid4())[:8]
    perfil = load_perfil(nicho_id)
    keywords = custom_keywords if custom_keywords else perfil.get("keywords", [])
    tipo_analisis = perfil.get("tipo_analisis")
    corrida_id = crear_corrida(nicho_id, json.dumps(keywords, ensure_ascii=False))
    if on_corrida_created:
        try:
            on_corrida_created(corrida_id)
        except Exception:
            pass

    tt_vids: List[Dict[str, Any]] = []
    yt_vids: List[Dict[str, Any]] = []
    descartes_totales: Dict[str, Any] = {}
    errores_colectores: List[str] = []

    try:
        check_stop()
        if "tiktok" in plataformas:
            log_prog(f"Colectando TikTok para nicho '{nicho_id}'...")
            seed_accounts = perfil.get("seed_accounts") or []
            seed_urls = perfil.get("seed_urls") or []
            mode = (search_mode or "auto").strip().lower()
            eff_keywords = [] if mode == "seeds_only" else keywords
            eff_seeds = [] if mode == "keywords_only" else seed_accounts
            eff_urls = [] if mode == "keywords_only" else seed_urls
            log_prog(f"Modo TikTok: {mode} (seeds={len(eff_seeds)}, keywords={len(eff_keywords)})")
            tt_vids, tk_desc = colectar_tiktok(
                nicho_id,
                eff_keywords,
                limit,
                seed_accounts=eff_seeds,
                seed_urls=eff_urls,
                stop_event=stop_event,
                log_cb=log_prog,
            )
            descartes_totales["tiktok"] = tk_desc
            if tk_desc.get("error"):
                errores_colectores.append(f"TikTok: {tk_desc['error']}")

        check_stop()
        if "youtube" in plataformas:
            log_prog(f"Colectando YouTube para nicho '{nicho_id}'...")
            yt_vids, yt_desc = colectar_youtube(nicho_id, keywords, limit, custom_keywords, log_cb=log_prog)
            descartes_totales["youtube"] = yt_desc
            if yt_desc.get("error"):
                errores_colectores.append(f"YouTube: {yt_desc['error']}")

        check_stop()
        seleccion = _intercalar_por_plataforma(tt_vids, yt_vids, max(1, int(limit)))
        raw_total = sum(int((d or {}).get("raw_extraidos", 0)) for d in descartes_totales.values() if isinstance(d, dict))

        _safe_update_corrida(
            corrida_id,
            videos_encontrados=max(raw_total, len(seleccion)),
            videos_seleccionados=len(seleccion),
        )
        log_prog(f"Candidatos seleccionados para analisis: {len(seleccion)} (raw vistos: {raw_total})")

        check_stop()
        if dry_run:
            for idx, c in enumerate(seleccion, start=1):
                check_stop()
                log_prog(
                    f"  [DRY-RUN {idx}] {c['plataforma'].upper()} | {c.get('vistas', 0)} vistas | "
                    f"{c.get('likes', 0)} likes | {c.get('duracion_s', 0)}s | @{c.get('autor', '')} | {c.get('url', '')}"
                )
            bytes_fin = limpiar_tmp_completo()
            total_bytes_limp += bytes_fin
            _safe_update_corrida(
                corrida_id,
                estado="completado",
                bytes_tmp_limpiados=total_bytes_limp,
                resumen_error="; ".join(errores_colectores) if errores_colectores else None,
                finalizada_en=_utc_now(),
            )
            log_prog(f"Barrido final _tmp/: _tmp/ en 0 MB (limpiados {bytes_fin} bytes).")
            return {
                "corrida_id": corrida_id,
                "candidatos": len(seleccion),
                "dry_run": True,
                "descartes": descartes_totales,
            }

        videos_analizados_data: List[Dict[str, Any]] = []
        total_sel = len(seleccion)

        for idx, cand in enumerate(seleccion, start=1):
            check_stop()
            vid = cand["video_id"]
            plat = cand["plataforma"]
            url = cand["url"]
            log_prog(f"[{idx}/{total_sel}] Procesando {plat} - {vid} ({str(cand.get('titulo') or '')[:42]})")

            video_pk = insertar_video(cand)
            if not video_pk:
                log_prog(f"  AVISO: No se pudo registrar video {vid} en DB (posible duplicado).")
                continue

            try:
                check_stop()
                log_prog(f"  Descargando video real de {plat} con yt-dlp...")
                if plat == "youtube":
                    downloaded_file, sub_file = descargar_video_youtube(url, run_id, vid)
                else:
                    downloaded_file, sub_file = descargar_video_tiktok(url, run_id, vid)

                check_stop()
                info = obtener_info_ffprobe(downloaded_file)
                duracion = float(info.get("duration_s") or cand.get("duracion_s") or 0.0)
                log_prog(f"  Midendo cortes FFmpeg y audio NumPy ({duracion:.1f}s, {info.get('width')}x{info.get('height')})...")
                cortes_s = detectar_cortes_ffmpeg(downloaded_file)
                audio_stats = analizar_audio_rms_numpy(downloaded_file)
                sync_pct = calcular_sincronia_corte_beat(cortes_s, audio_stats.get("onsets_s") or [])

                check_stop()
                w_meta: Dict[str, Any] = {}
                transcripcion = transcribir_whisper(downloaded_file, sub_file, meta_out=w_meta)
                log_prog(
                    f"  Whisper [{w_meta.get('origen', '?')}]: {len(transcripcion)} segmentos | "
                    f"cortes={len(cortes_s)} | onsets={audio_stats.get('beats_count', 0)} | sync_beat={sync_pct}%"
                )

                metricas_duras = {
                    "duracion_s": duracion,
                    "width": info.get("width", 0),
                    "height": info.get("height", 0),
                    "fps": info.get("fps", 0),
                    "aspect_ratio": info.get("aspect_ratio", ""),
                    "cortes_s": cortes_s,
                    "cortes_totales": len(cortes_s),
                    "primer_corte_ms": int(round(cortes_s[0] * 1000)) if cortes_s else None,
                    "onsets_s": audio_stats.get("onsets_s") or [],
                    "beats_count": audio_stats.get("beats_count", 0),
                    "rms_medio": audio_stats.get("rms_medio", 0.0),
                    "silencios_pct": audio_stats.get("silencios_pct", 0.0),
                    "silencios": audio_stats.get("silencios") or [],
                    "cortes_en_beat_pct": sync_pct,
                    "whisper_origen": w_meta.get("origen", "desconocido"),
                    "transcripcion": transcripcion,
                }

                check_stop()
                hook_frames, storyboard = extraer_frames_hook_y_storyboard(downloaded_file, run_id, vid, duracion)
                try:
                    import shutil as _sh, pathlib as _pl
                    _sb_dir = _pl.Path(__file__).resolve().parent.parent / "salidas" / nicho_id / "storyboards"
                    _sb_dir.mkdir(parents=True, exist_ok=True)
                    _autor = str(info.get("autor") or "ref").replace("@", "").strip()
                    if storyboard and _pl.Path(storyboard).exists():
                        _sh.copy2(storyboard, _sb_dir / f"{_autor}_{vid}_storyboard.jpg")
                    if hook_frames:
                        for _hi, _hf in enumerate(hook_frames[:2]):
                            if _hf and _pl.Path(_hf).exists():
                                _sh.copy2(_hf, _sb_dir / f"{_autor}_{vid}_hook{_hi+1}.jpg")
                except Exception as _sbe:
                    log_prog(f"  [Aviso] No se pudo guardar storyboard: {_sbe}")

                log_prog(f"  Analizando hook ({len(hook_frames)} frames) y storyboard 3x3 con Gemini...")
                analisis_ia, modelo_usado = analizar_video_multimodal(
                    info, metricas_duras, transcripcion, hook_frames, storyboard,
                    nicho_contexto=perfil.get("contexto_reglas", ""),
                    tipo_analisis=tipo_analisis,
                )
                log_prog(f"  Gemini respondio con modelo: {modelo_usado}")

                guardar_analisis(
                    video_pk,
                    corrida_id,
                    json.dumps(metricas_duras, ensure_ascii=False),
                    json.dumps(analisis_ia, ensure_ascii=False),
                    modelo_usado,
                )

                videos_analizados_data.append({
                    **cand,
                    "duracion_s": duracion,
                    "metricas_duras": metricas_duras,
                    "analisis_ia": analisis_ia,
                })
                _safe_update_corrida(corrida_id, videos_analizados=len(videos_analizados_data))

            except Exception as e:
                log_prog(f"  ERROR procesando {plat} {vid}: {e}")
                errores_colectores.append(f"{vid}: {str(e)[:120]}")
            finally:
                bytes_limp = limpiar_video_tmp(run_id, vid)
                total_bytes_limp += bytes_limp
                log_prog(f"  Limpieza _tmp video {vid}: {bytes_limp} bytes liberados.")

        check_stop()
        if videos_analizados_data:
            log_prog(f"Consolidando receta real con {len(videos_analizados_data)} video(s)...")
            receta_json_str, receta_md = consolidar_receta(
                nicho_id, corrida_id, videos_analizados_data, tipo_analisis=tipo_analisis
            )
            guardar_receta(nicho_id, corrida_id, receta_json_str, receta_md)
            log_prog(f"Receta guardada en salidas/{nicho_id}/receta.json y receta.md")

        bytes_fin = limpiar_tmp_completo()
        total_bytes_limp += bytes_fin
        estado_final = "error" if (not videos_analizados_data and errores_colectores) else "completado"
        _safe_update_corrida(
            corrida_id,
            estado=estado_final,
            bytes_tmp_limpiados=total_bytes_limp,
            resumen_error="; ".join(errores_colectores)[:400] if errores_colectores else None,
            finalizada_en=_utc_now(),
        )
        log_prog(f"Barrido final _tmp/: _tmp/ en 0 MB (total liberado en corrida: {total_bytes_limp / (1024 * 1024):.2f} MB).")

        return {
            "corrida_id": corrida_id,
            "videos_encontrados": max(raw_total, len(seleccion)),
            "videos_analizados": len(videos_analizados_data),
            "descartes": descartes_totales,
        }

    except Exception as e:
        bytes_fin = limpiar_tmp_completo()
        total_bytes_limp += bytes_fin
        is_interrupted = isinstance(e, InterruptedError)
        estado_val = "cancelada" if is_interrupted else "error"
        res_err = "Detenida por usuario" if is_interrupted else str(e)[:400]
        _safe_update_corrida(
            corrida_id,
            estado=estado_val,
            bytes_tmp_limpiados=total_bytes_limp,
            resumen_error=res_err,
            finalizada_en=_utc_now(),
        )
        raise
