import shutil
from pathlib import Path
from app.config import load_config

def get_tmp_dir() -> Path:
    config = load_config()
    p = Path(config["tmp_dir"])
    p.mkdir(parents=True, exist_ok=True)
    return p

def calcular_bytes_directorio(dir_path: Path) -> int:
    total = 0
    if not dir_path.exists():
        return 0
    for p in dir_path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except Exception:
                pass
    return total

def limpiar_tmp_completo() -> int:
    tmp = get_tmp_dir()
    total_bytes = calcular_bytes_directorio(tmp)
    for child in tmp.iterdir():
        try:
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            elif child.is_file():
                child.unlink()
        except Exception:
            pass
    return total_bytes

def limpiar_video_tmp(run_id: str, video_id: str) -> int:
    tmp = get_tmp_dir()
    video_dir = tmp / str(run_id) / str(video_id)
    bytes_limpiados = calcular_bytes_directorio(video_dir)
    if video_dir.exists():
        try:
            shutil.rmtree(video_dir, ignore_errors=True)
        except Exception:
            pass
    return bytes_limpiados
