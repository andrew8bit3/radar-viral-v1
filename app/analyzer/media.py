import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from app.config import load_config

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None

_WHISPER_CACHE: Dict[str, Any] = {
    "loaded": False,
    "model": None,
    "origen": "no_cargado",
}


def obtener_info_ffprobe(video_path: Path) -> Dict[str, Any]:
    config = load_config()
    ffprobe_bin = config.get("ffprobe_bin", "ffprobe")

    cmd = [
        ffprobe_bin,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)

    duration = float((data.get("format") or {}).get("duration") or 0.0)
    video_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)

    fps_str = str(video_stream.get("r_frame_rate") or "30/1")
    if "/" in fps_str:
        num, den = fps_str.split("/", 1)
        fps = float(num) / float(den) if float(den) > 0 else 30.0
    else:
        fps = float(fps_str) if fps_str else 30.0

    aspect_ratio = video_stream.get("display_aspect_ratio")
    if not aspect_ratio or aspect_ratio == "0:1":
        if width and height:
            aspect_ratio = f"{width}:{height}"
        else:
            aspect_ratio = "desconocido"

    return {
        "duration_s": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 2),
        "aspect_ratio": aspect_ratio,
        "has_audio": has_audio,
    }


def detectar_cortes_ffmpeg(video_path: Path, threshold: float = 0.3) -> List[float]:
    config = load_config()
    ffmpeg_bin = config.get("ffmpeg_bin", "ffmpeg")

    cmd = [
        ffmpeg_bin,
        "-i", str(video_path),
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null",
        "-",
    ]
    cortes: List[float] = []
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        for line in res.stderr.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
                if m:
                    cortes.append(float(m.group(1)))
    except Exception:
        return []

    cortes.sort()
    # Deduplicar flashes/transiciones dobles separadas por < 150ms
    limpios: List[float] = []
    for t in cortes:
        if t <= 0.05:
            continue
        if not limpios or (t - limpios[-1]) >= 0.15:
            limpios.append(round(t, 3))
    return limpios


def analizar_audio_rms_numpy(video_path: Path) -> Dict[str, Any]:
    config = load_config()
    ffmpeg_bin = config.get("ffmpeg_bin", "ffmpeg")

    cmd = [
        ffmpeg_bin,
        "-i", str(video_path),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        "-f", "s16le",
        "pipe:1",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode != 0 or not res.stdout:
            return {
                "rms_medio": 0.0,
                "silencios_pct": 100.0,
                "silencios": [],
                "onsets_s": [],
                "beats_count": 0,
            }
        audio_data = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        if len(audio_data) == 0:
            return {
                "rms_medio": 0.0,
                "silencios_pct": 100.0,
                "silencios": [],
                "onsets_s": [],
                "beats_count": 0,
            }

        win_s = 0.05  # 50 ms
        win_len = int(16000 * win_s)
        num_wins = len(audio_data) // win_len
        if num_wins <= 1:
            return {
                "rms_medio": round(float(np.sqrt(np.mean(audio_data ** 2))), 4),
                "silencios_pct": 0.0,
                "silencios": [],
                "onsets_s": [],
                "beats_count": 0,
            }

        reshaped = audio_data[:num_wins * win_len].reshape((num_wins, win_len))
        rms = np.sqrt(np.mean(reshaped ** 2, axis=1))
        rms_medio = float(np.mean(rms))
        sil_thr = max(0.012, rms_medio * 0.15)
        is_sil = rms < sil_thr
        silencios_pct = round(float(np.mean(is_sil)) * 100.0, 2)

        # Intervalos contiguos de silencio >= 0.35s
        silencios: List[List[float]] = []
        inicio_idx: Optional[int] = None
        for idx, flag in enumerate(is_sil):
            if flag and inicio_idx is None:
                inicio_idx = idx
            elif not flag and inicio_idx is not None:
                dur = (idx - inicio_idx) * win_s
                if dur >= 0.35:
                    silencios.append([round(inicio_idx * win_s, 2), round(idx * win_s, 2)])
                inicio_idx = None
        if inicio_idx is not None:
            dur = (num_wins - inicio_idx) * win_s
            if dur >= 0.35:
                silencios.append([round(inicio_idx * win_s, 2), round(num_wins * win_s, 2)])

        # Onsets reales via flujo de energia positivo con separacion minima de 0.25s
        diff = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
        flux_thr = float(np.mean(diff) + 1.4 * np.std(diff))
        onsets_s: List[float] = []
        min_gap_s = 0.25
        for i in range(1, len(diff) - 1):
            if diff[i] > flux_thr and diff[i] >= diff[i - 1] and diff[i] >= diff[i + 1]:
                t = round(i * win_s, 3)
                if not onsets_s or (t - onsets_s[-1]) >= min_gap_s:
                    onsets_s.append(t)

        return {
            "rms_medio": round(rms_medio, 4),
            "silencios_pct": silencios_pct,
            "silencios": silencios,
            "onsets_s": onsets_s,
            "beats_count": len(onsets_s),
        }
    except Exception:
        return {
            "rms_medio": 0.0,
            "silencios_pct": 0.0,
            "silencios": [],
            "onsets_s": [],
            "beats_count": 0,
        }


def calcular_sincronia_corte_beat(cortes_s: List[float], onsets_s: List[float], tolerancia_s: float = 0.20) -> Optional[float]:
    if not cortes_s or not onsets_s:
        return None
    hits = 0
    for c in cortes_s:
        if any(abs(c - o) <= tolerancia_s for o in onsets_s):
            hits += 1
    return round((hits / len(cortes_s)) * 100.0, 1)


def _time_to_ms(t_str: str) -> int:
    clean = t_str.strip().split()[0].replace(",", ".")
    parts = clean.split(":")
    try:
        if len(parts) == 3:
            sec = float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
        elif len(parts) == 2:
            sec = float(parts[0]) * 60 + float(parts[1])
        else:
            sec = float(parts[0])
        return int(round(sec * 1000))
    except Exception:
        return 0


def _parsear_vtt(sub_file: Path) -> List[Dict[str, Any]]:
    content = sub_file.read_text(encoding="utf-8", errors="ignore")
    content = re.sub(r"\r\n", "\n", content)
    blocks = content.split("\n\n")
    subs: List[Dict[str, Any]] = []
    ultimo_txt = ""
    for b in blocks:
        lines = [ln.strip() for ln in b.splitlines() if ln.strip()]
        idx_arrow = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if idx_arrow is None or idx_arrow + 1 >= len(lines):
            continue
        t_left, t_right = lines[idx_arrow].split("-->", 1)
        ini_ms = _time_to_ms(t_left)
        fin_ms = _time_to_ms(t_right)
        raw_txt = " ".join(lines[idx_arrow + 1:])
        txt = re.sub(r"<[^>]+>", "", raw_txt).strip()
        if not txt or txt == ultimo_txt:
            continue
        ultimo_txt = txt
        subs.append({
            "inicio_ms": ini_ms,
            "fin_ms": fin_ms,
            "start": round(ini_ms / 1000.0, 2),
            "end": round(fin_ms / 1000.0, 2),
            "texto": txt,
        })
    return subs


def _cargar_whisper() -> Tuple[Any, str]:
    if _WHISPER_CACHE["loaded"]:
        return _WHISPER_CACHE["model"], _WHISPER_CACHE["origen"]

    _WHISPER_CACHE["loaded"] = True
    if WhisperModel is None:
        _WHISPER_CACHE["origen"] = "no_instalado"
        return None, "no_instalado"

    config = load_config()
    model_name = config.get("whisper_model", "small")
    prefer = str(config.get("whisper_device_prefer", "auto")).lower()

    intentos = [("cuda", "float16"), ("cpu", "int8")] if prefer == "auto" else (
        [("cpu", "int8")] if prefer == "cpu" else [("cuda", "float16"), ("cpu", "int8")]
    )
    for device, ctype in intentos:
        try:
            mdl = WhisperModel(model_name, device=device, compute_type=ctype)
            _WHISPER_CACHE["model"] = mdl
            _WHISPER_CACHE["origen"] = f"{device}/{ctype}"
            return mdl, _WHISPER_CACHE["origen"]
        except Exception:
            continue

    _WHISPER_CACHE["origen"] = "error_carga"
    return None, "error_carga"


def _cargar_audio_pcm16k(video_path: Path) -> np.ndarray:
    config = load_config()
    ffmpeg_bin = config.get("ffmpeg_bin", "ffmpeg")
    cmd = [
        ffmpeg_bin,
        "-i", str(video_path),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        "-f", "s16le",
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="ignore").strip()
        if any(m in err.lower() for m in ("does not contain any stream", "no audio stream")):
            return np.zeros(0, dtype=np.float32)
        raise RuntimeError(f"ffmpeg pcm fallo: {err[-180:]}")
    if not res.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _segmentos_a_lista(segments) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for seg in segments:
        txt_s = (seg.text or "").strip()
        if not txt_s:
            continue
        ini_ms = int(round(seg.start * 1000))
        fin_ms = int(round(seg.end * 1000))
        out.append({
            "inicio_ms": ini_ms,
            "fin_ms": fin_ms,
            "start": round(seg.start, 2),
            "end": round(seg.end, 2),
            "texto": txt_s,
        })
    return out


def _correr_whisper(model, audio_np: np.ndarray) -> Tuple[List[Dict[str, Any]], str]:
    try:
        segs, _ = model.transcribe(audio_np, beam_size=3, vad_filter=True)
        return _segmentos_a_lista(segs), ""
    except Exception as e_vad:
        low = str(e_vad).lower()
        if any(k in low for k in ("vad", "onnx", "silero")):
            segs, _ = model.transcribe(audio_np, beam_size=3, vad_filter=False)
            return _segmentos_a_lista(segs), "sin_vad"
        raise


def _vtt_fallback(sub_file: Optional[Path], meta_out: Optional[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    if sub_file and sub_file.exists():
        subs = _parsear_vtt(sub_file)
        if subs:
            if meta_out is not None:
                meta_out["origen"] = "vtt_fallback"
            return subs
    return None


def transcribir_whisper(
    video_path: Path,
    sub_file: Optional[Path] = None,
    meta_out: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    errores: List[str] = []

    try:
        audio_np = _cargar_audio_pcm16k(video_path)
    except Exception as e_aud:
        errores.append(f"audio: {str(e_aud)[:120]}")
        try:
            fb = _vtt_fallback(sub_file, meta_out)
            if fb:
                return fb
        except Exception as e_vtt:
            errores.append(f"vtt: {str(e_vtt)[:80]}")
        if meta_out is not None:
            meta_out["origen"] = f"whisper_fallo ({' | '.join(errores)})"
        return []

    if audio_np.size < 1600:
        try:
            fb = _vtt_fallback(sub_file, meta_out)
            if fb:
                return fb
        except Exception:
            pass
        if meta_out is not None:
            meta_out["origen"] = "sin pista de audio o muy corto"
        return []

    model, origen = _cargar_audio_model_safe() if False else _cargar_whisper()

    if model is not None:
        try:
            res, nota = _correr_whisper(model, audio_np)
            if res:
                if meta_out is not None:
                    meta_out["origen"] = f"{origen}{'/' + nota if nota else ''}"
                return res
            fb = _vtt_fallback(sub_file, meta_out)
            if fb:
                return fb
            if meta_out is not None:
                meta_out["origen"] = f"{origen}{'/' + nota if nota else ''} | sin voz detectada"
            return []
        except Exception as e_gpu:
            errores.append(f"{origen}: {str(e_gpu)[:120]}")
            if origen.startswith("cuda") and WhisperModel is not None:
                try:
                    config = load_config()
                    mdl_cpu = WhisperModel(config.get("whisper_model", "small"), device="cpu", compute_type="int8")
                    _WHISPER_CACHE["model"] = mdl_cpu
                    _WHISPER_CACHE["origen"] = "cpu/int8"
                    res, nota = _correr_whisper(mdl_cpu, audio_np)
                    if res:
                        if meta_out is not None:
                            meta_out["origen"] = f"cpu/int8 fallback{'/' + nota if nota else ''}"
                        return res
                    fb = _vtt_fallback(sub_file, meta_out)
                    if fb:
                        return fb
                    if meta_out is not None:
                        meta_out["origen"] = f"cpu/int8 fallback{'/' + nota if nota else ''} | sin voz detectada"
                    return []
                except Exception as e_cpu:
                    errores.append(f"cpu/int8: {str(e_cpu)[:120]}")

    try:
        fb = _vtt_fallback(sub_file, meta_out)
        if fb:
            return fb
    except Exception as e_vtt:
        errores.append(f"vtt: {str(e_vtt)[:80]}")

    if meta_out is not None:
        detalle = " | ".join(errores) if errores else origen
        meta_out["origen"] = f"whisper_fallo ({detalle})"
    return []
