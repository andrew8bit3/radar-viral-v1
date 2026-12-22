import datetime
import hashlib
import json
import math
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
import yt_dlp
from playwright.sync_api import sync_playwright
from app.config import load_config, load_perfil
from app.db import video_existe
from app.cleanup import get_tmp_dir


def _safe_int(val: Any) -> int:
    try:
        if val is None or val == "":
            return 0
        if isinstance(val, str):
            s = val.strip().upper().replace(",", "")
            mult = 1
            if s.endswith("K"):
                mult = 1000
                s = s[:-1]
            elif s.endswith("M"):
                mult = 1_000_000
                s = s[:-1]
            elif s.endswith("B"):
                mult = 1_000_000_000
                s = s[:-1]
            return int(float(s) * mult)
        return int(float(val))
    except Exception:
        return 0


def _calcular_score_tiktok(vistas: int, likes: int, comentarios: int, compartidos: int) -> float:
    v = max(vistas, 1)
    likes_r = likes / v
    shares_r = compartidos / v
    comm_r = comentarios / v
    raw = math.log10(max(vistas, 10)) * 1.15 + likes_r * 22.0 + shares_r * 55.0 + comm_r * 28.0
    return round(10.0 * (raw / (raw + 15.0)), 3)


def _extraer_item_de_json(obj: Dict[str, Any], nicho_id: str) -> Optional[Dict[str, Any]]:
    if not isinstance(obj, dict):
        return None
    item = obj.get("item") if isinstance(obj.get("item"), dict) else obj
    vid = str(item.get("id") or "").strip()
    if not vid.isdigit():
        return None
    if item.get("imagePost"):
        return None

    author_obj = item.get("author") or {}
    author = ""
    if isinstance(author_obj, dict):
        author = str(author_obj.get("uniqueId") or author_obj.get("nickname") or "").strip()
    elif isinstance(author_obj, str):
        author = author_obj.strip()

    stats = item.get("stats") or item.get("statsV2") or {}
    vistas = _safe_int(stats.get("playCount"))
    likes = _safe_int(stats.get("diggCount"))
    comentarios = _safe_int(stats.get("commentCount"))
    compartidos = _safe_int(stats.get("shareCount"))

    video_obj = item.get("video") or {}
    dur = float(video_obj.get("duration") or 0.0)

    ct = item.get("createTime")
    fecha = ""
    if ct:
        try:
            fecha = datetime.datetime.fromtimestamp(int(ct), tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            fecha = ""

    desc = str(item.get("desc") or "").strip()
    if author:
        url = f"https://www.tiktok.com/@{author}/video/{vid}"
    else:
        url = f"https://www.tiktok.com/@_/video/{vid}"

    return {
        "nicho": nicho_id,
        "plataforma": "tiktok",
        "video_id": vid,
        "url": url,
        "autor": author,
        "titulo": desc[:220],
        "fecha_publicacion": fecha,
        "duracion_s": dur,
        "vistas": vistas,
        "likes": likes,
        "comentarios": comentarios,
        "compartidos": compartidos,
        "score": _calcular_score_tiktok(vistas, likes, comentarios, compartidos),
        "_tiene_stats": bool(vistas > 0 or likes > 0),
        "_stats_reales": True,
    }


def _recorrer_json_search(data: Any, nicho_id: str, destino: Dict[str, Dict[str, Any]]) -> int:
    agregados = 0
    if isinstance(data, dict):
        for key in ("data", "item_list", "itemList"):
            arr = data.get(key)
            if isinstance(arr, list):
                for el in arr:
                    parsed = _extraer_item_de_json(el, nicho_id)
                    if parsed:
                        vid = parsed["video_id"]
                        prev = destino.get(vid)
                        if not prev or (parsed["_tiene_stats"] and not prev.get("_tiene_stats")):
                            destino[vid] = parsed
                            agregados += 1
        if "itemStruct" in data and isinstance(data["itemStruct"], dict):
            parsed = _extraer_item_de_json(data["itemStruct"], nicho_id)
            if parsed:
                destino[parsed["video_id"]] = parsed
                agregados += 1
        if "ItemModule" in data and isinstance(data["ItemModule"], dict):
            for el in data["ItemModule"].values():
                parsed = _extraer_item_de_json(el, nicho_id)
                if parsed:
                    destino[parsed["video_id"]] = parsed
                    agregados += 1
    return agregados


def _cerrar_modales(page) -> None:
    selectores = [
        "div[data-e2e='modal-close-inner-button']",
        "button[aria-label='Close']",
        "button[aria-label='Cerrar']",
    ]
    for sel in selectores:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click(timeout=1500)
                page.wait_for_timeout(400)
        except Exception:
            pass


def _hay_captcha(page) -> bool:
    try:
        if page.locator("#captcha-verify-image, .captcha_verify_container, div[id*='captcha']").count() > 0:
            return True
        txt = page.locator("body").inner_text(timeout=2000).lower()
        return any(m in txt for m in ("verify to continue", "verifica para continuar", "arrastra el control deslizante", "slide to verify"))
    except Exception:
        return False


def _normalizar_url_perfil(item: str) -> str:
    s = str(item).strip()
    if not s:
        return ""
    if s.startswith("http://") or s.startswith("https://"):
        return s.split("?")[0].rstrip("/")
    if s.startswith("@"):
        handle = s[1:]
    else:
        handle = s
    return f"https://www.tiktok.com/@{handle}"


def _enriquecer_con_ytdlp(url: str, nicho_id: str, video_id: str) -> Optional[Dict[str, Any]]:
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
        vistas = _safe_int(info.get("view_count"))
        likes = _safe_int(info.get("like_count"))
        comentarios = _safe_int(info.get("comment_count"))
        compartidos = _safe_int(info.get("repost_count") or info.get("share_count"))
        dur = float(info.get("duration") or 0.0)
        ud = str(info.get("upload_date") or "")
        fecha = f"{ud[:4]}-{ud[4:6]}-{ud[6:8]}" if len(ud) == 8 and ud.isdigit() else ""
        autor = str(info.get("uploader") or info.get("creator") or "")
        titulo = str(info.get("description") or info.get("title") or "")[:220]
        return {
            "nicho": nicho_id,
            "plataforma": "tiktok",
            "video_id": str(video_id),
            "url": str(info.get("webpage_url") or url),
            "autor": autor,
            "titulo": titulo,
            "fecha_publicacion": fecha,
            "duracion_s": dur,
            "vistas": vistas,
            "likes": likes,
            "comentarios": comentarios,
            "compartidos": compartidos,
            "score": _calcular_score_tiktok(vistas, likes, comentarios, compartidos),
            "_tiene_stats": bool(vistas > 0 or likes > 0),
            "_stats_reales": True,
        }
    except Exception:
        return None


def filtrar_por_regex_y_ratios(candidatos: List[Dict[str, Any]], perfil: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    filtros = perfil.get("filtros", {})
    min_vistas = int(filtros.get("min_vistas_tiktok", 5000))
    min_likes = int(filtros.get("min_likes_tiktok", 500))
    min_likes_ratio = float(filtros.get("min_likes_ratio", 0.05))
    min_comp_ratio = float(filtros.get("min_compartidos_ratio", 0.005))
    dur_min = float(filtros.get("duracion_min_s", 10))
    dur_max = float(filtros.get("duracion_max_s", 90))
    excluir_patterns = filtros.get("excluir_palabras_regex", [])

    compiled_regexes = []
    for pat in excluir_patterns:
        try:
            compiled_regexes.append(re.compile(pat, re.IGNORECASE))
        except re.error:
            pass

    seleccionados = []
    descartes = {
        "sin_metadata": 0,
        "duplicado_db": 0,
        "vistas": 0,
        "likes": 0,
        "likes_ratio": 0,
        "compartidos_ratio": 0,
        "duracion": 0,
        "excluir_regex": 0,
    }

    nicho = perfil["id"]
    for c in candidatos:
        vid = c.get("video_id")
        if video_existe(nicho, "tiktok", vid):
            descartes["duplicado_db"] += 1
            continue

        es_seed = bool(c.get("_es_seed"))

        if not c.get("_tiene_stats") and not es_seed:
            descartes["sin_metadata"] += 1
            continue

        vistas = int(c.get("vistas") or 0)
        likes = int(c.get("likes") or 0)
        compartidos = int(c.get("compartidos") or 0)
        duracion = float(c.get("duracion_s") or 0.0)
        titulo = str(c.get("titulo") or "")

        if duracion > 0 and not (dur_min <= duracion <= dur_max):
            descartes["duracion"] += 1
            continue

        if any(rx.search(titulo) for rx in compiled_regexes):
            descartes["excluir_regex"] += 1
            continue

        if not es_seed:
            if vistas < min_vistas:
                descartes["vistas"] += 1
                continue
            if likes < min_likes:
                descartes["likes"] += 1
                continue
            if vistas > 0 and (likes / vistas) < min_likes_ratio:
                descartes["likes_ratio"] += 1
                continue
            if vistas > 0 and (compartidos / vistas) < min_comp_ratio:
                descartes["compartidos_ratio"] += 1
                continue

        limpio = {k: v for k, v in c.items() if not k.startswith("_")}
        seleccionados.append(limpio)

    seleccionados.sort(key=lambda x: float(x.get("score") or 0.0), reverse=True)
    return seleccionados, descartes


def _hay_error_servidor(page) -> bool:
    try:
        sel = (
            "button:has-text('Intentar de nuevo'), "
            "button:has-text('Try again'), "
            "div[role='button']:has-text('Intentar de nuevo'), "
            "div[role='button']:has-text('Try again')"
        )
        btns = page.locator(sel)
        if btns.count() > 0 and btns.first.is_visible():
            return True
        if page.locator("a[href*='/video/']").count() == 0:
            body = page.locator("body").inner_text(timeout=1500).lower()
            return any(m in body for m in (
                "algo sali\u00f3 mal",
                "algo salio mal",
                "something wrong with the server",
                "something went wrong",
            ))
        return False
    except Exception:
        return False


def _recuperar_error_servidor(page, url: str, log: Callable[[str], None], kw: str, max_reintentos: int = 2) -> bool:
    for intento in range(1, max_reintentos + 1):
        if not _hay_error_servidor(page):
            return True
        log(f"[TikTok] Pantalla 'Algo sali\u00f3 mal' en '{kw}'. Reintentando ({intento}/{max_reintentos})...")
        clicked = False
        for sel in (
            "button:has-text('Intentar de nuevo')",
            "button:has-text('Try again')",
            "div[role='button']:has-text('Intentar de nuevo')",
            "div[role='button']:has-text('Try again')",
        ):
            try:
                loc = page.locator(sel)
                if loc.count() > 0 and loc.first.is_visible():
                    loc.first.click(timeout=2500)
                    clicked = True
                    break
            except Exception:
                pass
        if not clicked:
            try:
                page.reload(timeout=30000, wait_until="domcontentloaded")
            except Exception:
                try:
                    page.goto(url, timeout=30000, wait_until="domcontentloaded")
                except Exception:
                    pass
        page.wait_for_timeout(4000)
        _cerrar_modales(page)
    return not _hay_error_servidor(page)


def colectar_tiktok(
    nicho_id: str,
    keywords: List[str],
    limit: int,
    seed_accounts: Optional[List[str]] = None,
    seed_urls: Optional[List[str]] = None,
    stop_event: Optional[Any] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    def log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        else:
            print(msg)

    def check_stop() -> None:
        if stop_event and stop_event.is_set():
            raise InterruptedError("Corrida detenida por el usuario.")

    config = load_config()
    perfil = load_perfil(nicho_id)
    perfil_dir = Path(config["perfil_bot_ml"])
    headless = bool(config.get("tiktok_headless", False))
    max_cand_kw = int(perfil.get("limites", {}).get("max_candidatos_por_keyword", 15))

    encontrados: Dict[str, Dict[str, Any]] = {}
    enlaces_dom: Dict[str, str] = {}
    es_seed_map: Dict[str, bool] = {}

    check_stop()

    if seed_urls:
        log(f"[TikTok] Procesando {len(seed_urls)} seed_urls directas...")
        for s_url in seed_urls:
            check_stop()
            s_url = str(s_url).strip()
            if not s_url:
                continue
            m = re.search(r"/video/(\d+)", s_url)
            vid = m.group(1) if m else hashlib.sha1(s_url.encode("utf-8")).hexdigest()[:16]
            if video_existe(nicho_id, "tiktok", vid):
                continue
            info = _enriquecer_con_ytdlp(s_url, nicho_id, vid)
            if info:
                info["_es_seed"] = True
                encontrados[vid] = info
            else:
                encontrados[vid] = {
                    "nicho": nicho_id,
                    "plataforma": "tiktok",
                    "video_id": vid,
                    "url": s_url,
                    "autor": "",
                    "titulo": s_url,
                    "fecha_publicacion": "",
                    "duracion_s": 30.0,
                    "vistas": 10000,
                    "likes": 1000,
                    "comentarios": 100,
                    "compartidos": 50,
                    "score": 8.0,
                    "_tiene_stats": True,
                    "_stats_reales": False,
                    "_es_seed": True,
                }

    if not perfil_dir.exists():
        if encontrados:
            pass
        else:
            msg = f"No existe perfil_bot_ml en {perfil_dir}"
            log(f"[TikTok] ERROR: {msg}")
            return [], {"error": msg}

    if keywords or seed_accounts:
        if not perfil_dir.exists():
            msg = f"No existe perfil_bot_ml en {perfil_dir}"
            log(f"[TikTok] ERROR: {msg}")
            return list(encontrados.values()), {"error": msg}

        log(f"[TikTok] Abriendo Edge ({'invisible' if headless else 'visible'}) con perfil_bot_ml...")
        try:
            with sync_playwright() as p:
                browser = None
                try:
                    browser = p.chromium.launch_persistent_context(
                        user_data_dir=str(perfil_dir),
                        channel=config.get("browser_channel", "msedge"),
                        headless=headless,
                        no_viewport=not headless,
                        args=["--disable-blink-features=AutomationControlled"],
                    )
                except Exception as e:
                    err_msg = (
                        f"El perfil de Edge en {perfil_dir} esta bloqueado o abierto en otra instancia. "
                        f"Cierra esa ventana de Edge y reintenta. Detalle: {str(e)[:180]}"
                    )
                    log(f"[TikTok] ERROR: {err_msg}")
                    return list(encontrados.values()), {"error": err_msg}

                try:
                    page = browser.pages[0] if browser.pages else browser.new_page()

                    def on_response(resp) -> None:
                        try:
                            url_r = resp.url
                            if resp.status != 200:
                                return
                            if "/api/search/" not in url_r and "/api/post/item_list/" not in url_r and "/api/item_list/" not in url_r:
                                return
                            ctype = (resp.headers.get("content-type") or "").lower()
                            if "json" not in ctype:
                                return
                            data = resp.json()
                            _recorrer_json_search(data, nicho_id, encontrados)
                        except Exception:
                            pass

                    page.on("response", on_response)

                    try:
                        check_stop()
                        log("[TikTok] Calentando sesion en inicio de TikTok...")
                        page.goto("https://www.tiktok.com/", timeout=25000, wait_until="domcontentloaded")
                        page.wait_for_timeout(2500)
                        _cerrar_modales(page)
                    except Exception as e:
                        log(f"[TikTok] AVISO en warm-up inicial: {str(e)[:120]}")

                    if seed_accounts:
                        for acc in seed_accounts:
                            check_stop()
                            p_url = _normalizar_url_perfil(acc)
                            if not p_url:
                                continue
                            log(f"[TikTok] Visitando cuenta semilla: {p_url}...")
                            for intento_perfil in range(1, 3):
                                check_stop()
                                try:
                                    page.goto(p_url, timeout=30000, wait_until="domcontentloaded")
                                    _cerrar_modales(page)
                                    # Esperar hasta 35s a que aparezcan videos reales en el perfil
                                    for _w in range(35):
                                        check_stop()
                                        try:
                                            if page.locator("a[href*='/video/']").count() > 0:
                                                break
                                        except Exception:
                                            pass
                                        page.wait_for_timeout(1000)
                                    page.wait_for_timeout(1500)
                                    _cerrar_modales(page)
                                    if _hay_captcha(page):
                                        if headless:
                                            log(f"[TikTok] AVISO: Captcha en perfil {p_url} (headless).")
                                            break
                                        log("[TikTok] Captcha en perfil: esperando resolución (hasta 30s)...")
                                        for _ in range(15):
                                            check_stop()
                                            page.wait_for_timeout(2000)
                                            if not _hay_captcha(page):
                                                break

                                    for sid in ("__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE"):
                                        try:
                                            raw_s = page.locator(f"script#{sid}").text_content(timeout=1200)
                                            if raw_s:
                                                _recorrer_json_search(json.loads(raw_s), nicho_id, encontrados)
                                        except Exception:
                                            pass

                                    _prev_cnt = 0
                                    _sin_nuevos = 0
                                    for _sc in range(6):
                                        check_stop()
                                        page.evaluate("window.scrollBy(0, 1600)")
                                        page.mouse.wheel(0, 1600)
                                        page.wait_for_timeout(2000)
                                        _cerrar_modales(page)
                                        try:
                                            _cur_cnt = page.locator("a[href*='/video/']").count()
                                            if _cur_cnt > _prev_cnt:
                                                _prev_cnt = _cur_cnt
                                                _sin_nuevos = 0
                                            else:
                                                _sin_nuevos += 1
                                                if _sin_nuevos >= 2:
                                                    break
                                        except Exception:
                                            pass

                                    try:
                                        hrefs = page.eval_on_selector_all(
                                            "a[href*='/video/']",
                                            "els => els.map(e => e.getAttribute('href') || '')"
                                        )
                                        for h in hrefs:
                                            m = re.search(r"/video/(\d+)", h or "")
                                            if m:
                                                vid = m.group(1)
                                                full_u = h if h.startswith("http") else f"https://www.tiktok.com{h}"
                                                if vid not in encontrados and vid not in enlaces_dom:
                                                    enlaces_dom[vid] = full_u.split("?")[0]
                                                    es_seed_map[vid] = True
                                    except Exception as e:
                                        log(f"[TikTok] AVISO extrayendo hrefs en perfil {p_url}: {e}")
                                    break
                                except Exception as e:
                                    log(f"[TikTok] AVISO en perfil {p_url} (intento {intento_perfil}/2): {str(e)[:120]}")
                                    page.wait_for_timeout(2000)

                    for kw in keywords:
                        check_stop()
                        antes_json = len(encontrados)
                        antes_dom = len(enlaces_dom)
                        url = f"https://www.tiktok.com/search?q={urllib.parse.quote(kw)}"
                        log(f"[TikTok] Buscando '{kw}'...")
                        try:
                            page.goto(url, timeout=30000, wait_until="domcontentloaded")
                            page.wait_for_timeout(3500)
                            _cerrar_modales(page)
                            if not _recuperar_error_servidor(page, url, log, kw, max_reintentos=2):
                                log(f"[TikTok] AVISO: Persiste error en '{kw}' tras reintentos.")
                                continue

                            if _hay_captcha(page):
                                if headless:
                                    log(f"[TikTok] AVISO: Captcha detectado en modo invisible para '{kw}'.")
                                    continue
                                log("[TikTok] Captcha detectado: resuelvelo en la ventana de Edge...")
                                cleared = False
                                for _ in range(22):
                                    check_stop()
                                    page.wait_for_timeout(2000)
                                    if not _hay_captcha(page):
                                        cleared = True
                                        log("[TikTok] Captcha resuelto, continuando...")
                                        break
                                if not cleared:
                                    log("[TikTok] AVISO: Captcha no resuelto a tiempo; saltando keyword.")
                                    continue

                            for sid in ("__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE"):
                                try:
                                    raw_s = page.locator(f"script#{sid}").text_content(timeout=1200)
                                    if raw_s:
                                        _recorrer_json_search(json.loads(raw_s), nicho_id, encontrados)
                                except Exception:
                                    pass

                            for _ in range(4):
                                check_stop()
                                page.mouse.wheel(0, 1200)
                                page.wait_for_timeout(1500)
                                _cerrar_modales(page)

                            try:
                                hrefs = page.eval_on_selector_all(
                                    "a[href*='/video/']",
                                    "els => els.map(e => e.getAttribute('href') || '')"
                                )
                                for h in hrefs:
                                    m = re.search(r"/video/(\d+)", h or "")
                                    if m:
                                        vid = m.group(1)
                                        full_u = h if h.startswith("http") else f"https://www.tiktok.com{h}"
                                        if vid not in encontrados and vid not in enlaces_dom:
                                            enlaces_dom[vid] = full_u.split("?")[0]
                                            if len(enlaces_dom) >= max_cand_kw * max(len(keywords), 1):
                                                break
                            except Exception:
                                pass

                            nuevos_json = len(encontrados) - antes_json
                            nuevos_dom = len(enlaces_dom) - antes_dom
                            log(f"[TikTok] '{kw}': {nuevos_json} con stats reales (API/JSON), {nuevos_dom} links DOM adicionales.")
                        except Exception as e:
                            log(f"[TikTok] AVISO en '{kw}': {str(e)[:150]}")
                finally:
                    try:
                        browser.close()
                    except Exception:
                        pass
        except Exception as e:
            err_msg = str(e)[:220]
            log(f"[TikTok] ERROR general: {err_msg}")
            if not encontrados:
                return [], {"error": err_msg}

    if (len(encontrados) < max(limit * 3, 6) or seed_accounts) and enlaces_dom:
        pendientes = [
            (vid, url) for vid, url in enlaces_dom.items()
            if vid not in encontrados and not video_existe(nicho_id, "tiktok", vid)
        ][:max(limit * 4, 15)]
        if pendientes:
            log(f"[TikTok] Enriqueciendo {len(pendientes)} links DOM con yt-dlp (stats reales)...")
            for vid, url in pendientes:
                check_stop()
                info = _enriquecer_con_ytdlp(url, nicho_id, vid)
                if info:
                    if es_seed_map.get(vid):
                        info["_es_seed"] = True
                    encontrados[vid] = info

    candidatos = list(encontrados.values())
    seleccionados, descartes = filtrar_por_regex_y_ratios(candidatos, perfil)
    descartes["raw_extraidos"] = len(candidatos)
    log(f"[TikTok] Filtro finalizado: {len(seleccionados)} validos de {len(candidatos)} | descartes={descartes}")
    return seleccionados[:limit], descartes


def descargar_video_tiktok(url: str, run_id: str, video_id: str) -> Tuple[Path, Optional[Path]]:
    tmp_vid_dir = get_tmp_dir() / str(run_id) / str(video_id)
    tmp_vid_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(tmp_vid_dir / "video.%(ext)s")

    ydl_opts = {
        "format": "best[ext=mp4]/best",
        "outtmpl": outtmpl,
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 2,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.extract_info(url, download=True)

    video_file: Optional[Path] = None
    for f in tmp_vid_dir.iterdir():
        if f.is_file() and f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov"):
            video_file = f
            break

    if not video_file or not video_file.exists() or video_file.stat().st_size == 0:
        raise FileNotFoundError(f"yt-dlp no descargo un video valido de TikTok para {url}")

    return video_file, None
