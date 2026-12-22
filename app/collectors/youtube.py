import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
import yt_dlp
from app.config import load_perfil
from app.db import video_existe
from app.cleanup import get_tmp_dir


def _calcular_score_youtube(vistas: int, likes: int, comentarios: int) -> float:
    v = max(vistas, 1)
    likes_r = likes / v
    comm_r = comentarios / v
    raw = math.log10(max(vistas, 10)) * 1.15 + likes_r * 25.0 + comm_r * 35.0
    return round(10.0 * (raw / (raw + 15.0)), 3)


def _enriquecer_youtube(url: str, nicho_id: str, vid_id: str) -> Optional[Dict[str, Any]]:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "socket_timeout": 20,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            return None
        vistas = int(info.get("view_count") or 0)
        likes = int(info.get("like_count") or 0)
        comentarios = int(info.get("comment_count") or 0)
        dur = float(info.get("duration") or 0.0)
        width = int(info.get("width") or 0)
        height = int(info.get("height") or 0)
        if not (width and height):
            for fmt in info.get("formats") or []:
                fw = int(fmt.get("width") or 0)
                fh = int(fmt.get("height") or 0)
                if fw and fh and fmt.get("vcodec") != "none":
                    width, height = fw, fh
                    break

        ud = str(info.get("upload_date") or "")
        fecha = f"{ud[:4]}-{ud[4:6]}-{ud[6:8]}" if len(ud) == 8 and ud.isdigit() else ""
        return {
            "nicho": nicho_id,
            "plataforma": "youtube",
            "video_id": str(vid_id),
            "url": str(info.get("webpage_url") or url),
            "autor": str(info.get("uploader") or info.get("channel") or "Desconocido"),
            "titulo": str(info.get("title") or "")[:220],
            "fecha_publicacion": fecha,
            "duracion_s": dur,
            "vistas": vistas,
            "likes": likes,
            "comentarios": comentarios,
            "compartidos": 0,
            "score": _calcular_score_youtube(vistas, likes, comentarios),
            "_width": width,
            "_height": height,
            "_stats_reales": True,
        }
    except Exception:
        return None


def colectar_youtube(
    nicho_id: str,
    keywords: List[str],
    limit: int,
    custom_keywords: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    def log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        else:
            print(msg)

    perfil = load_perfil(nicho_id)
    search_queries = custom_keywords if custom_keywords else (keywords or perfil.get("keywords", []))
    filtros = perfil.get("filtros", {})
    min_vistas = int(filtros.get("min_vistas_youtube", 10000))
    dur_min = float(filtros.get("duracion_min_s", 10))
    dur_max = float(filtros.get("duracion_max_s", 90))
    solo_vertical = bool(filtros.get("youtube_solo_vertical", True))
    excluir_patterns = filtros.get("excluir_palabras_regex", [])
    compiled_regexes = []
    for pat in excluir_patterns:
        try:
            compiled_regexes.append(re.compile(pat, re.IGNORECASE))
        except re.error:
            pass

    descartes: Dict[str, Any] = {
        "raw_extraidos": 0,
        "duplicado_db": 0,
        "vistas": 0,
        "duracion": 0,
        "horizontal": 0,
        "excluir_regex": 0,
        "sin_metadata": 0,
    }

    seen_ids = set()
    preseleccion: List[Dict[str, Any]] = []

    ydl_opts_flat = {
        "extract_flat": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
    }

    with yt_dlp.YoutubeDL(ydl_opts_flat) as ydl:
        for query in search_queries:
            q_busqueda = f"{query} #shorts" if (solo_vertical and "#short" not in query.lower()) else query
            try:
                res = ydl.extract_info(f"ytsearch20:{q_busqueda}", download=False)
                entries = (res or {}).get("entries") or []
                log(f"[YouTube] '{q_busqueda}': {len(entries)} resultados planos.")
                for entry in entries:
                    if not entry:
                        continue
                    vid_id = str(entry.get("id") or "").strip()
                    if not vid_id or vid_id in seen_ids:
                        continue
                    seen_ids.add(vid_id)
                    descartes["raw_extraidos"] += 1

                    if video_existe(nicho_id, "youtube", vid_id):
                        descartes["duplicado_db"] += 1
                        continue

                    title = str(entry.get("title") or "")
                    if any(rx.search(title) for rx in compiled_regexes):
                        descartes["excluir_regex"] += 1
                        continue

                    dur_raw = entry.get("duration")
                    vc_raw = entry.get("view_count")
                    if dur_raw is not None and not (dur_min <= float(dur_raw) <= dur_max):
                        descartes["duracion"] += 1
                        continue
                    if vc_raw is not None and int(vc_raw) < min_vistas:
                        descartes["vistas"] += 1
                        continue

                    url = entry.get("url") or f"https://www.youtube.com/watch?v={vid_id}"
                    if not str(url).startswith("http"):
                        url = f"https://www.youtube.com/watch?v={vid_id}"

                    preseleccion.append({
                        "video_id": vid_id,
                        "url": str(url),
                        "autor": str(entry.get("uploader") or entry.get("channel") or "Desconocido"),
                        "titulo": title[:220],
                        "duracion_s": float(dur_raw) if dur_raw is not None else None,
                        "vistas": int(vc_raw) if vc_raw is not None else None,
                    })
            except Exception as e:
                log(f"[YouTube] AVISO en '{q_busqueda}': {str(e)[:150]}")

    preseleccion.sort(
        key=lambda x: (1 if "/shorts/" in x["url"].lower() else 0, int(x["vistas"] or 0)),
        reverse=True,
    )
    a_enriquecer = preseleccion[:max(limit * 6, 12)]

    seleccionados: List[Dict[str, Any]] = []
    if a_enriquecer:
        log(f"[YouTube] Enriqueciendo {len(a_enriquecer)} candidatos (filtro {'vertical' if solo_vertical else 'libre'})...")
    for item in a_enriquecer:
        real = _enriquecer_youtube(item["url"], nicho_id, item["video_id"])
        if not real:
            descartes["sin_metadata"] += 1
            continue
        w = real.pop("_width", 0)
        h = real.pop("_height", 0)
        if solo_vertical:
            es_short_url = "/shorts/" in str(real.get("url") or "").lower()
            if (w and h and w > h) or (not (w and h) and not es_short_url):
                descartes["horizontal"] += 1
                continue
        if real["vistas"] < min_vistas:
            descartes["vistas"] += 1
            continue
        if not (dur_min <= real["duracion_s"] <= dur_max):
            descartes["duracion"] += 1
            continue
        if any(rx.search(real["titulo"]) for rx in compiled_regexes):
            descartes["excluir_regex"] += 1
            continue
        seleccionados.append(real)

    seleccionados.sort(key=lambda x: float(x.get("score") or 0.0), reverse=True)
    log(f"[YouTube] Filtro finalizado: {len(seleccionados)} validos de {descartes['raw_extraidos']} | descartes={descartes}")
    return seleccionados[:limit], descartes


def descargar_video_youtube(url: str, run_id: str, video_id: str) -> Tuple[Path, Optional[Path]]:
    tmp_vid_dir = get_tmp_dir() / str(run_id) / str(video_id)
    tmp_vid_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(tmp_vid_dir / "video.%(ext)s")

    ydl_opts = {
        "format": "bestvideo[height<=1920][width<=1920]+bestaudio/best[height<=1920][width<=1920]/best",
        "merge_output_format": "mp4",
        "outtmpl": outtmpl,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["es", "es-419", "es-ES", "en", "en-US"],
        "skip_download": False,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 2,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.extract_info(url, download=True)

    downloaded_file: Optional[Path] = None
    sub_candidates: List[Path] = []
    for f in tmp_vid_dir.iterdir():
        if not f.is_file():
            continue
        suf = f.suffix.lower()
        if suf in (".mp4", ".mkv", ".webm", ".mov", ".avi") and not downloaded_file:
            downloaded_file = f
        elif suf in (".vtt", ".srt"):
            sub_candidates.append(f)

    sub_file: Optional[Path] = None
    if sub_candidates:
        es_subs = [s for s in sub_candidates if ".es" in s.name.lower()]
        sub_file = es_subs[0] if es_subs else sub_candidates[0]

    if not downloaded_file or not downloaded_file.exists() or downloaded_file.stat().st_size == 0:
        raise FileNotFoundError(f"No se pudo descargar el archivo de video para {url}")

    return downloaded_file, sub_file