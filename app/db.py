import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from app.config import load_config

def get_db_connection() -> sqlite3.Connection:
    config = load_config()
    db_path = Path(config["db_path"])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.row_factory = sqlite3.Row
    return conn

def init_db() -> None:
    conn = get_db_connection()
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS corridas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nicho TEXT NOT NULL,
                iniciada_en TEXT NOT NULL,
                finalizada_en TEXT,
                estado TEXT NOT NULL DEFAULT 'en_curso',
                keywords_json TEXT,
                videos_encontrados INTEGER NOT NULL DEFAULT 0,
                videos_seleccionados INTEGER NOT NULL DEFAULT 0,
                videos_analizados INTEGER NOT NULL DEFAULT 0,
                bytes_tmp_limpiados INTEGER NOT NULL DEFAULT 0,
                resumen_error TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nicho TEXT NOT NULL,
                plataforma TEXT NOT NULL,
                video_id TEXT NOT NULL,
                url TEXT NOT NULL,
                autor TEXT,
                titulo TEXT,
                fecha_publicacion TEXT,
                duracion_s REAL,
                vistas INTEGER,
                likes INTEGER,
                comentarios INTEGER,
                compartidos INTEGER,
                score REAL,
                estado TEXT NOT NULL DEFAULT 'visto',
                motivo_descarte TEXT,
                visto_en TEXT NOT NULL,
                UNIQUE(nicho, plataforma, video_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analisis_videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_pk INTEGER NOT NULL,
                corrida_id INTEGER,
                metricas_duras_json TEXT NOT NULL,
                analisis_ia_json TEXT NOT NULL,
                modelo_usado TEXT,
                analizado_en TEXT NOT NULL,
                FOREIGN KEY(video_pk) REFERENCES videos(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS recetas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nicho TEXT NOT NULL,
                corrida_id INTEGER,
                version INTEGER NOT NULL,
                receta_json TEXT NOT NULL,
                receta_md TEXT NOT NULL,
                creada_en TEXT NOT NULL
            )
        """)
    conn.close()

def video_existe(nicho: str, plataforma: str, video_id: str) -> bool:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM videos WHERE nicho = ? AND plataforma = ? AND video_id = ?",
        (nicho, plataforma, video_id)
    )
    row = cur.fetchone()
    conn.close()
    return row is not None

def insertar_video(data: Dict[str, Any]) -> Optional[int]:
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT OR IGNORE INTO videos (
                nicho, plataforma, video_id, url, autor, titulo, fecha_publicacion,
                duracion_s, vistas, likes, comentarios, compartidos, score, estado, motivo_descarte, visto_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
        """, (
            data.get("nicho"),
            data.get("plataforma"),
            data.get("video_id"),
            data.get("url"),
            data.get("autor"),
            data.get("titulo"),
            data.get("fecha_publicacion"),
            data.get("duracion_s"),
            data.get("vistas"),
            data.get("likes"),
            data.get("comentarios"),
            data.get("compartidos"),
            data.get("score"),
            data.get("estado", "visto"),
            data.get("motivo_descarte")
        ))
        conn.commit()
        pk = cur.lastrowid
        if cur.rowcount == 0:
            # Already existed
            cur.execute(
                "SELECT id FROM videos WHERE nicho = ? AND plataforma = ? AND video_id = ?",
                (data.get("nicho"), data.get("plataforma"), data.get("video_id"))
            )
            row = cur.fetchone()
            pk = row["id"] if row else None
        return pk
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def guardar_analisis(video_pk: int, corrida_id: Optional[int], metricas_json: str, analisis_json: str, modelo: str) -> int:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO analisis_videos (video_pk, corrida_id, metricas_duras_json, analisis_ia_json, modelo_usado, analizado_en)
        VALUES (?, ?, ?, ?, ?, datetime('now'))
    """, (video_pk, corrida_id, metricas_json, analisis_json, modelo))
    conn.commit()
    pk = cur.lastrowid
    conn.close()
    return pk

def guardar_receta(nicho: str, corrida_id: Optional[int], receta_json_str: str, receta_md: str) -> None:
    config = load_config()
    max_hist = config.get("max_recetas_historial", 5)

    conn = get_db_connection()
    cur = conn.cursor()
    # Get current version max
    cur.execute("SELECT MAX(version) FROM recetas WHERE nicho = ?", (nicho,))
    row = cur.fetchone()
    next_ver = (row[0] or 0) + 1

    cur.execute("""
        INSERT INTO recetas (nicho, corrida_id, version, receta_json, receta_md, creada_en)
        VALUES (?, ?, ?, ?, ?, datetime('now'))
    """, (nicho, corrida_id, next_ver, receta_json_str, receta_md))
    conn.commit()

    # Purge old recipes keeping max_recetas_historial newest
    cur.execute("""
        DELETE FROM recetas
        WHERE nicho = ? AND id NOT IN (
            SELECT id FROM recetas WHERE nicho = ? ORDER BY version DESC LIMIT ?
        )
    """, (nicho, nicho, max_hist))
    conn.commit()
    conn.close()

def crear_corrida(nicho: str, keywords_json: str) -> int:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO corridas (nicho, iniciada_en, estado, keywords_json)
        VALUES (?, datetime('now'), 'en_curso', ?)
    """, (nicho, keywords_json))
    conn.commit()
    pk = cur.lastrowid
    conn.close()
    return pk

def actualizar_corrida(corrida_id: int, **kwargs) -> None:
    if not kwargs:
        return
    fields = []
    values = []
    for k, v in kwargs.items():
        fields.append(f"{k} = ?")
        values.append(v)
    values.append(corrida_id)

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE corridas SET {', '.join(fields)} WHERE id = ?", tuple(values))
    conn.commit()
    conn.close()

def obtener_estadisticas_db() -> Dict[str, Any]:
    conn = get_db_connection()
    cur = conn.cursor()
    stats = {}
    for tbl in ["corridas", "videos", "analisis_videos", "recetas"]:
        cur.execute(f"SELECT COUNT(*) FROM {tbl}")
        stats[tbl] = cur.fetchone()[0]
    conn.close()
    return stats
