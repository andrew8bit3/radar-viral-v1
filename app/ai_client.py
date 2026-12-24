import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from dotenv import load_dotenv
from google import genai
from google.genai import types
from app.config import load_config

load_dotenv()

PATRON_429 = re.compile(
    r"("
    r"API\s*Error[^\n]{0,60}\b429\b|"
    r"HTTP(?:/\d(?:\.\d)?)?\s+429\b|"
    r"\"code\"\s*:\s*429\b|"
    r"status(?:\s+code)?[\s:=]+429\b|"
    r"\berror[\s:=]+429\b|"
    r"RESOURCE_EXHAUSTED|"
    r"Too\s+Many\s+Requests|"
    r"exceeded\s+your\s+current\s+quota|"
    r"quota[_\s-]?exceeded|"
    r"rate[_ -]?limit[_ -]?exceeded|"
    r"RateLimitError"
    r")",
    re.IGNORECASE,
)

PATRON_AUTH_INVALID = re.compile(
    r"("
    r"API\s*Error[^\n]{0,60}\b(?:401|403)\b|"
    r"HTTP(?:/\d(?:\.\d)?)?\s+(?:401|403)\b|"
    r"\"code\"\s*:\s*(?:401|403)\b|"
    r"status(?:\s+code)?[\s:=]+(?:401|403)\b|"
    r"\berror[\s:=]+(?:401|403)\b|"
    r"API_KEY_INVALID|"
    r"UNAUTHENTICATED|"
    r"PERMISSION_DENIED|"
    r"invalid\s+api\s+key|"
    r"api\s+key\s+not\s+valid"
    r")",
    re.IGNORECASE,
)

PATRON_RETRY_SEC = re.compile(r"retry\s+(?:in|after)\s+([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE)

_ROTATOR_STATE: Dict[str, Any] = {
    "current_index": 0,
    "cooldowns": {},
    "invalid_keys": set(),
}
DEFAULT_COOLDOWN_SEG = 90


def mask_key(key: str) -> str:
    if len(key) <= 12:
        return "***"
    return f"{key[:6]}...{key[-4:]}"


def cargar_llaves_rotador() -> List[Tuple[str, str]]:
    config = load_config()
    llaves: List[Tuple[str, str]] = []

    # 1. Check environment variable GEMINI_API_KEY
    env_key = os.getenv("GEMINI_API_KEY")
    if env_key and env_key.strip():
        llaves.append(("env_gemini_key", env_key.strip()))

    # 2. Check keys.txt
    keys_path = Path(config["rotador_keys_txt"])
    if keys_path.exists():
        try:
            for i, raw in enumerate(keys_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if ":" in line:
                    alias, val = line.split(":", 1)
                    alias, val = alias.strip(), val.strip()
                else:
                    alias, val = f"llave_{i}", line
                if val:
                    llaves.append((alias, val))
        except Exception:
            pass

    # 3. Check fallback .env file path
    if not llaves:
        env_path = Path(config["fallback_env_gemini"])
        if env_path.exists():
            try:
                for line in env_path.read_text(encoding="utf-8-sig").splitlines():
                    if "GEMINI_API_KEY" in line and "=" in line:
                        _, val = line.split("=", 1)
                        val = val.strip().strip("'\"")
                        if val:
                            llaves.append((".env_key", val))
            except Exception:
                pass

    if not llaves:
        raise ValueError("No se encontraron llaves API de Gemini en GEMINI_API_KEY (env), keys.txt ni en .env")
    return llaves


def _obtener_siguiente_llave(llaves: List[Tuple[str, str]]) -> Tuple[int, str, str]:
    total = len(llaves)
    ahora = time.time()
    invalid_keys = _ROTATOR_STATE.setdefault("invalid_keys", set())
    valid_indices = [i for i, (alias, _) in enumerate(llaves) if alias not in invalid_keys]
    if not valid_indices:
        raise RuntimeError("Todas las llaves de Gemini fueron marcadas como invalidas (401/403).")

    start = _ROTATOR_STATE["current_index"] % total
    for offset in range(total):
        idx = (start + offset) % total
        if idx not in valid_indices:
            continue
        alias, key = llaves[idx]
        hasta = float(_ROTATOR_STATE["cooldowns"].get(alias, 0))
        if ahora >= hasta:
            _ROTATOR_STATE["current_index"] = idx
            return idx, alias, key

    # Si todas las validas estan en cooldown, elegir la que se libera primero
    best_idx = min(valid_indices, key=lambda i: float(_ROTATOR_STATE["cooldowns"].get(llaves[i][0], 0)))
    _ROTATOR_STATE["current_index"] = best_idx
    return best_idx, llaves[best_idx][0], llaves[best_idx][1]


def _marcar_cooldown(alias: str, total: int, segundos: float = DEFAULT_COOLDOWN_SEG) -> None:
    wait = max(30.0, min(600.0, float(segundos)))
    _ROTATOR_STATE["cooldowns"][alias] = time.time() + wait
    _ROTATOR_STATE["current_index"] = (_ROTATOR_STATE["current_index"] + 1) % max(total, 1)


def _marcar_invalida(alias: str, total: int) -> None:
    _ROTATOR_STATE.setdefault("invalid_keys", set()).add(alias)
    _ROTATOR_STATE["current_index"] = (_ROTATOR_STATE["current_index"] + 1) % max(total, 1)


def _extraer_objeto_balanceado(texto: str) -> Optional[str]:
    in_str = False
    esc = False
    depth = 0
    start = -1
    for i, ch in enumerate(texto):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    return texto[start:i + 1]
    return None


def extraer_json_robusto(texto: str) -> Dict[str, Any]:
    if not texto:
        raise ValueError("Texto vacio recibido para parsing JSON.")

    limpio = texto.strip()
    limpio = re.sub(r"^\s*```(?:json)?\s*", "", limpio, flags=re.IGNORECASE)
    limpio = re.sub(r"\s*```\s*$", "", limpio)
    limpio = limpio.strip()

    try:
        obj = json.loads(limpio)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    bloque = _extraer_objeto_balanceado(limpio)
    if bloque:
        for candidato in (bloque, re.sub(r",\s*([}\]])", r"\1", bloque)):
            try:
                obj = json.loads(candidato)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue

    raise ValueError(f"No se pudo extraer un JSON valido de la respuesta ({len(texto)} chars).")


def llamar_gemini_con_meta(
    prompt: str = "",
    contents: Optional[List[Any]] = None,
    system_instruction: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[str, str]:
    config = load_config()
    modelos = list(config.get("gemini_models_preferidos", ["gemini-3.5-flash-lite", "gemini-3.6-flash"]))
    llaves = cargar_llaves_rotador()
    total = len(llaves)
    max_rondas = max(total, 3)
    ultimo_error = ""

    payload = contents if contents is not None else [prompt]

    for intento in range(max_rondas):
        _, alias, key = _obtener_siguiente_llave(llaves)
        client = genai.Client(api_key=key)

        for modelo in modelos:
            try:
                cfg_args: Dict[str, Any] = {}
                if system_instruction:
                    cfg_args["system_instruction"] = system_instruction

                resp = client.models.generate_content(
                    model=modelo,
                    contents=payload,
                    config=types.GenerateContentConfig(**cfg_args) if cfg_args else None,
                )
                texto = resp.text or ""
                if not texto.strip():
                    ultimo_error = f"Respuesta vacia de {modelo} ({alias})"
                    continue
                if PATRON_429.search(texto) and len(texto) < 600:
                    _marcar_cooldown(alias, total, DEFAULT_COOLDOWN_SEG)
                    ultimo_error = f"429 en texto con {modelo} ({alias})"
                    if log_cb:
                        log_cb(f"Gemini 429 en {alias} ({modelo}), rotando llave...")
                    break
                return texto, modelo

            except Exception as e:
                err_str = str(e)
                ultimo_error = err_str[:220]
                if PATRON_AUTH_INVALID.search(err_str):
                    _marcar_invalida(alias, total)
                    if log_cb:
                        log_cb(f"Gemini llave invalida ({alias}, 401/403), deshabilitada en memoria y rotando...")
                    break
                if PATRON_429.search(err_str):
                    m = PATRON_RETRY_SEC.search(err_str)
                    wait_s = float(m.group(1)) + 2.0 if m else DEFAULT_COOLDOWN_SEG
                    _marcar_cooldown(alias, total, wait_s)
                    if log_cb:
                        log_cb(f"Gemini 429 en {alias} ({modelo}), cooldown {int(wait_s)}s y rotando llave...")
                    time.sleep(1.5)
                    break
                if log_cb:
                    log_cb(f"Aviso Gemini {modelo} ({alias}): {err_str[:140]}")
                continue
        else:
            # Si fallaron todos los modelos con esta llave, rotar a la siguiente
            _ROTATOR_STATE["current_index"] = (_ROTATOR_STATE["current_index"] + 1) % total
            time.sleep(1.0)

    raise RuntimeError(f"Se agotaron los intentos de Gemini. Ultimo error: {ultimo_error}")


def llamar_gemini(
    prompt: str,
    contents: Optional[List[Any]] = None,
    system_instruction: Optional[str] = None,
) -> str:
    texto, _ = llamar_gemini_con_meta(prompt=prompt, contents=contents, system_instruction=system_instruction)
    return texto