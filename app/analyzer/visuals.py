import subprocess
from pathlib import Path
from typing import List, Optional, Tuple
from PIL import Image, ImageDraw
from app.config import load_config


def _extraer_frame(ffmpeg_bin: str, video_path: Path, t: float, out_path: Path) -> bool:
    cmd = [
        ffmpeg_bin,
        "-ss", f"{max(0.0, t):.3f}",
        "-i", str(video_path),
        "-vframes", "1",
        "-q:v", "3",
        str(out_path),
        "-y",
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True)
        return out_path.exists() and out_path.stat().st_size > 0
    except Exception:
        return False


def _resize_max(img: Image.Image, max_dim: int) -> Image.Image:
    w, h = img.size
    if max(w, h) <= max_dim:
        return img.copy()
    scale = max_dim / float(max(w, h))
    return img.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.LANCZOS)


def extraer_frames_hook_y_storyboard(
    video_path: Path,
    run_id: str,
    video_id: str,
    duracion_s: float,
) -> Tuple[List[Path], Optional[Path]]:
    config = load_config()
    ffmpeg_bin = config.get("ffmpeg_bin", "ffmpeg")

    tmp_dir = video_path.parent / "storyboard"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, float(duracion_s or 1.0))

    # 1. Frames del hook (0.0 - 3.0s) manteniendo aspect ratio nativo
    raw_hook_times = [0.0, 0.5, 1.0, 1.5, 2.0, 3.0]
    hook_times: List[float] = []
    for t in raw_hook_times:
        tc = round(min(t, max(0.0, dur - 0.15)), 2)
        if not hook_times or tc > hook_times[-1] + 0.05:
            hook_times.append(tc)

    hook_frames: List[Path] = []
    for i, t in enumerate(hook_times):
        out_path = tmp_dir / f"hook_{i}_{t:.1f}s.jpg"
        if _extraer_frame(ffmpeg_bin, video_path, t, out_path):
            try:
                with Image.open(out_path) as im:
                    thumb = _resize_max(im.convert("RGB"), 540)
                    thumb.save(out_path, "JPEG", quality=82)
                hook_frames.append(out_path)
            except Exception:
                pass

    # 2. Storyboard de TODO el video (cuadricula 3x3 = 9 frames con etiqueta timestamp)
    n_tiles = 9
    step = (dur - 0.2) / max(1, n_tiles - 1) if dur > 0.6 else 0.0
    sb_entries: List[Tuple[float, Image.Image]] = []
    for i in range(n_tiles):
        t = round(max(0.0, min(dur - 0.12, i * step)), 2)
        p_tile = tmp_dir / f"sb_{i}.jpg"
        if _extraer_frame(ffmpeg_bin, video_path, t, p_tile):
            try:
                with Image.open(p_tile) as im:
                    sb_entries.append((t, _resize_max(im.convert("RGB"), 360)))
            except Exception:
                pass
            try:
                p_tile.unlink(missing_ok=True)
            except Exception:
                pass

    storyboard_path: Optional[Path] = None
    if sb_entries:
        tile_w, tile_h = sb_entries[0][1].size
        cols = 3
        rows = (len(sb_entries) + cols - 1) // cols
        gap = 4
        canvas = Image.new("RGB", (cols * tile_w + (cols - 1) * gap, rows * tile_h + (rows - 1) * gap), (15, 23, 42))
        draw = ImageDraw.Draw(canvas)

        for idx, (ts, im) in enumerate(sb_entries):
            r = idx // cols
            c = idx % cols
            x = c * (tile_w + gap)
            y = r * (tile_h + gap)
            if im.size != (tile_w, tile_h):
                im = im.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
            canvas.paste(im, (x, y))
            label = f"{ts:.1f}s"
            tw = 8 * len(label) + 10
            draw.rectangle([x + 6, y + 6, x + 6 + tw, y + 26], fill=(0, 0, 0))
            draw.text((x + 11, y + 10), label, fill=(255, 255, 255))

        storyboard_path = tmp_dir / "storyboard.jpg"
        canvas.save(storyboard_path, "JPEG", quality=85)

    return hook_frames, storyboard_path


def detectar_mime_pillow(img_path: Path) -> str:
    try:
        with Image.open(img_path) as img:
            fmt = (img.format or "JPEG").lower()
            if fmt == "jpg":
                fmt = "jpeg"
            return f"image/{fmt}"
    except Exception:
        return "image/jpeg"