import json
from pathlib import Path
from typing import Any, Dict

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_LOCAL_PATH = ROOT_DIR / "data" / "config_local.json"
PERFILES_DIR = ROOT_DIR / "data" / "perfiles"

def load_config() -> Dict[str, Any]:
    config = {
        "app_host": "127.0.0.1",
        "app_port": 8765,
        "db_path": str(ROOT_DIR / "data" / "radar.db"),
        "perfiles_dir": str(PERFILES_DIR),
        "salidas_dir": str(ROOT_DIR / "salidas"),
        "tmp_dir": str(ROOT_DIR / "_tmp"),
        "contrato_path": str(ROOT_DIR / "app" / "receta_contrato.json"),
        "perfil_bot_ml": str(ROOT_DIR / "data" / "perfil_bot_ml"),
        "rotador_keys_txt": str(ROOT_DIR / "data" / "keys.txt"),
        "rotador_py_ref": str(ROOT_DIR / "app" / "ai_client.py"),
        "fallback_env_gemini": str(ROOT_DIR / ".env"),
        "browser_channel": "msedge",
        "ffmpeg_bin": "ffmpeg",
        "ffprobe_bin": "ffprobe",
        "whisper_model": "small",
        "whisper_device_prefer": "auto",
        "gemini_models_preferidos": [
            "gemini-3.5-flash-lite",
            "gemini-3.6-flash"
        ],
        "max_recetas_historial": 5,
        "tiktok_headless": False
    }
    if CONFIG_LOCAL_PATH.exists():
        try:
            local_data = json.loads(CONFIG_LOCAL_PATH.read_text(encoding="utf-8"))
            if isinstance(local_data, dict):
                config.update(local_data)
        except Exception:
            pass
    return config

def load_perfil(nicho_id: str) -> Dict[str, Any]:
    perfil_path = PERFILES_DIR / f"{nicho_id}.json"
    if not perfil_path.exists():
        raise FileNotFoundError(f"No existe el perfil para el nicho '{nicho_id}' en {perfil_path}")
    return json.loads(perfil_path.read_text(encoding="utf-8"))
