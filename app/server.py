import asyncio
import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import load_config, PERFILES_DIR
from app.db import init_db, get_db_connection
from app.cleanup import limpiar_tmp_completo, calcular_bytes_directorio, get_tmp_dir
from app.ai_client import cargar_llaves_rotador, mask_key
from app.pipeline import ejecutar_corrida

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _marcar_corrida_cancelada()
    yield

app = FastAPI(title="Radar Viral API", version="1.0", lifespan=lifespan)

# Global lock & active run state for background pipeline
_PIPELINE_LOCK = threading.Lock()
_ACTIVE_RUN = {"running": False, "nicho": None, "logs": []}
_STOP_EVENT = threading.Event()
_ACTIVE_RUN_ID = None
_LAST_RUN = {"running": False, "nicho": None, "logs": [], "error": None}

class PerfilModel(BaseModel):
    id: str
    nombre: str
    idioma: str = "es"
    plataformas: List[str] = ["tiktok", "youtube"]
    seed_accounts: List[str] = []
    seed_urls: List[str] = []
    tipo_analisis: Optional[str] = None
    keywords: List[str] = []
    filtros: Dict[str, Any] = {}
    limites: Dict[str, Any] = {}
    edicion_destino: Dict[str, Any] = {}
    foco_analisis: List[str] = []
    contexto_reglas: str = ""

class IniciarCorridaModel(BaseModel):
    nicho: str
    limit: int = 2
    plataformas: List[str] = ["youtube"]
    keywords: Optional[List[str]] = None
    dry_run: bool = False
    search_mode: str = "auto"

@app.on_event("startup")
def startup_event():
    init_db()
    _marcar_corrida_cancelada()

@app.get("/api/status")
def api_status():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM corridas")
        total_corridas = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM videos")
        total_videos = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM recetas")
        total_recetas = cur.fetchone()[0]
        conn.close()
    except Exception:
        total_corridas = total_videos = total_recetas = 0

    tmp_dir = get_tmp_dir()
    bytes_tmp = calcular_bytes_directorio(tmp_dir)

    llaves_info = []
    try:
        llaves = cargar_llaves_rotador()
        for alias, key in llaves:
            llaves_info.append({"alias": alias, "mask": mask_key(key)})
    except Exception:
        pass

    perfiles = [p.stem for p in PERFILES_DIR.glob("*.json")]

    return {
        "status": "ok",
        "db": {
            "corridas": total_corridas,
            "videos": total_videos,
            "recetas": total_recetas
        },
        "tmp": {
            "bytes": bytes_tmp,
            "mb": round(bytes_tmp / (1024 * 1024), 2)
        },
        "perfiles": perfiles,
        "llaves_count": len(llaves_info),
        "pipeline_activo": _ACTIVE_RUN["running"],
        "nicho_activo": _ACTIVE_RUN.get("nicho")
    }

@app.post("/api/clean")
def api_clean():
    bytes_libres = limpiar_tmp_completo()
    return {
        "success": True,
        "bytes_limpiados": bytes_libres,
        "mb_limpiados": round(bytes_libres / (1024 * 1024), 2)
    }

@app.get("/api/perfiles")
def api_listar_perfiles():
    perfiles = []
    for p in PERFILES_DIR.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            perfiles.append(data)
        except Exception:
            pass
    return perfiles

@app.post("/api/perfiles")
def api_crear_perfil(perfil: PerfilModel):
    p_path = PERFILES_DIR / f"{perfil.id}.json"
    if p_path.exists():
        raise HTTPException(status_code=400, detail=f"El perfil '{perfil.id}' ya existe.")
    p_path.write_text(json.dumps(perfil.dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return {"success": True, "id": perfil.id}

@app.put("/api/perfiles/{perfil_id}")
def api_editar_perfil(perfil_id: str, perfil: PerfilModel):
    p_path = PERFILES_DIR / f"{perfil_id}.json"
    if not p_path.exists():
        raise HTTPException(status_code=404, detail=f"El perfil '{perfil_id}' no existe.")
    p_path.write_text(json.dumps(perfil.dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return {"success": True, "id": perfil_id}

@app.get("/api/corridas")
def api_listar_corridas(limit: int = 10):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM corridas ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def _marcar_corrida_cancelada(run_id=None, nicho=None):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if run_id is not None:
            cur.execute(
                "UPDATE corridas SET estado = 'cancelada', resumen_error = COALESCE(NULLIF(resumen_error, ''), 'Detenida por usuario') WHERE id = ? AND estado = 'en_curso'",
                (run_id,),
            )
        elif nicho:
            cur.execute(
                "UPDATE corridas SET estado = 'cancelada', resumen_error = COALESCE(NULLIF(resumen_error, ''), 'Detenida por usuario') WHERE id = (SELECT id FROM corridas WHERE nicho = ? AND estado = 'en_curso' ORDER BY id DESC LIMIT 1)",
                (nicho,),
            )
        else:
            cur.execute(
                "UPDATE corridas SET estado = 'cancelada', resumen_error = COALESCE(NULLIF(resumen_error, ''), 'Detenida por usuario') WHERE estado = 'en_curso'",
            )
        conn.commit()
        conn.close()
    except Exception:
        pass
@app.post("/api/corridas/iniciar")
def api_iniciar_corrida(data: IniciarCorridaModel):
    if not _PIPELINE_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ya hay una corrida en ejecución.")

    global _ACTIVE_RUN_ID
    _ACTIVE_RUN_ID = None
    _STOP_EVENT.clear()
    _ACTIVE_RUN["running"] = True
    _ACTIVE_RUN["nicho"] = data.nicho
    _ACTIVE_RUN["logs"] = []
    globals()["_LAST_RUN"] = {"running": True, "nicho": data.nicho, "logs": _ACTIVE_RUN["logs"], "error": None}

    def run_background():
        global _ACTIVE_RUN_ID
        try:
            def cb(msg):
                _ACTIVE_RUN["logs"].append(msg)
                print(f"[Server Pipeline] {msg}")
                if _STOP_EVENT.is_set():
                    raise InterruptedError("Corrida detenida por el usuario.")

            def on_created(cid):
                global _ACTIVE_RUN_ID
                _ACTIVE_RUN_ID = cid

            ejecutar_corrida(
                nicho_id=data.nicho,
                limit=data.limit,
                plataformas=data.plataformas,
                custom_keywords=data.keywords,
                dry_run=data.dry_run,
                search_mode=data.search_mode,
                progress_callback=cb,
                stop_event=_STOP_EVENT,
                on_corrida_created=on_created
            )
        except InterruptedError as ie:
            msg = f"STOP: {ie}"
            _ACTIVE_RUN["logs"].append(msg)
            _LAST_RUN["error"] = str(ie)
            _marcar_corrida_cancelada(run_id=_ACTIVE_RUN_ID)
        except Exception as e:
            msg = f"ERROR CRÍTICO: {e}"
            _ACTIVE_RUN["logs"].append(msg)
            _LAST_RUN["error"] = str(e)
        finally:
            limpiar_tmp_completo()
            _ACTIVE_RUN["running"] = False
            _ACTIVE_RUN["nicho"] = None
            _ACTIVE_RUN_ID = None
            _PIPELINE_LOCK.release()

    t = threading.Thread(target=run_background, daemon=True)
    t.start()
    return {"success": True, "message": f"Corrida iniciada para nicho '{data.nicho}'"}

@app.post("/api/corridas/detener")
def api_detener_corrida(limpiar_huerfanas: bool = False):
    nicho = _ACTIVE_RUN.get("nicho")
    if _ACTIVE_RUN["running"]:
        _STOP_EVENT.set()
        if _ACTIVE_RUN_ID:
            _marcar_corrida_cancelada(run_id=_ACTIVE_RUN_ID)
        if "[STOP] Solicitud de detencion recibida..." not in _ACTIVE_RUN["logs"]:
            _ACTIVE_RUN["logs"].append("[STOP] Solicitud de detencion recibida...")
        return {"success": True, "stopping": True, "nicho": nicho, "run_id": _ACTIVE_RUN_ID}
    if limpiar_huerfanas:
        _marcar_corrida_cancelada()
    return {"success": True, "stopping": False, "message": "No hay corrida activa."}


@app.get("/api/corridas/ultimo_log")
def api_corridas_ultimo_log():
    if _ACTIVE_RUN["running"]:
        return {
            "running": True,
            "nicho": _ACTIVE_RUN.get("nicho"),
            "logs": list(_ACTIVE_RUN.get("logs") or []),
            "error": None,
        }
    return {
        "running": False,
        "nicho": _LAST_RUN.get("nicho"),
        "logs": list(_LAST_RUN.get("logs") or []),
        "error": _LAST_RUN.get("error"),
    }


@app.get("/api/corridas/stream")
def api_corridas_stream():
    async def event_generator():
        last_idx = 0
        heartbeat_timer = 0.0
        while _ACTIVE_RUN["running"] or last_idx < len(_ACTIVE_RUN["logs"]):
            while last_idx < len(_ACTIVE_RUN["logs"]):
                msg = _ACTIVE_RUN["logs"][last_idx]
                last_idx += 1
                heartbeat_timer = 0.0
                yield f"data: {json.dumps({'log': msg, 'running': _ACTIVE_RUN['running'], 'nicho': _ACTIVE_RUN['nicho']}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.5)
            heartbeat_timer += 0.5
            if heartbeat_timer >= 15.0 and _ACTIVE_RUN["running"]:
                heartbeat_timer = 0.0
                yield ": heartbeat\n\n"
        yield f"data: {json.dumps({'running': False, 'message': 'Finalizado'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.get("/api/videos")
def api_listar_videos(nicho: str = Query(...), plataforma: Optional[str] = None, min_score: Optional[float] = None):
    conn = get_db_connection()
    cur = conn.cursor()
    query = """
        SELECT v.*, a.metricas_duras_json, a.analisis_ia_json, a.modelo_usado, a.analizado_en
        FROM videos v
        LEFT JOIN analisis_videos a ON a.video_pk = v.id
        WHERE v.nicho = ?
    """
    params = [nicho]
    if plataforma:
        query += " AND v.plataforma = ?"
        params.append(plataforma)
    if min_score is not None:
        query += " AND v.score >= ?"
        params.append(min_score)

    query += " ORDER BY v.id DESC"
    cur.execute(query, params)
    rows = []
    for r in cur.fetchall():
        d = dict(r)
        if d.get("metricas_duras_json"):
            try:
                d["metricas_duras"] = json.loads(d["metricas_duras_json"])
            except Exception:
                d["metricas_duras"] = {}
        if d.get("analisis_ia_json"):
            try:
                d["analisis_ia"] = json.loads(d["analisis_ia_json"])
            except Exception:
                d["analisis_ia"] = {}
        rows.append(d)
    conn.close()
    return rows

@app.get("/api/receta/{nicho}")
def api_obtener_receta(nicho: str):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM recetas WHERE nicho = ? ORDER BY version DESC LIMIT 1", (nicho,))
    row = cur.fetchone()
    conn.close()

    if not row:
        return {
            "existe": False,
            "nicho": nicho,
            "receta_json": None,
            "receta_md": None
        }

    d = dict(row)
    try:
        r_json = json.loads(d["receta_json"])
    except Exception:
        r_json = {}

    return {
        "existe": True,
        "nicho": nicho,
        "version": d["version"],
        "creada_en": d["creada_en"],
        "receta_json": r_json,
        "receta_md": d["receta_md"]
    }

# Mount static web/dist SPA if exists
dist_dir = Path(__file__).resolve().parent.parent / "web" / "dist"
if dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="web")
