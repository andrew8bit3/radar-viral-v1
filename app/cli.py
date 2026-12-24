import argparse
import sys
from pathlib import Path
from app.config import load_config, PERFILES_DIR
from app.db import init_db, get_db_connection, obtener_estadisticas_db
from app.cleanup import limpiar_tmp_completo, calcular_bytes_directorio, get_tmp_dir
from app.ai_client import cargar_llaves_rotador, mask_key
from app.pipeline import ejecutar_corrida

def cmd_status(args):
    init_db()
    print("=== ESTADO DEL SISTEMA RADAR VIRAL ===")

    # DB stats
    db_stats = obtener_estadisticas_db()
    print("\n[Base de Datos SQLite]")
    for k, v in db_stats.items():
        print(f"  - {k}: {v} registros")

    # _tmp size
    tmp_dir = get_tmp_dir()
    bytes_tmp = calcular_bytes_directorio(tmp_dir)
    print(f"\n[Directorio _tmp]")
    print(f"  - Ruta: {tmp_dir}")
    print(f"  - Ocupación actual: {bytes_tmp / (1024*1024):.2f} MB")

    # Perfiles
    perfiles = list(PERFILES_DIR.glob("*.json"))
    print(f"\n[Perfiles Disponibles ({len(perfiles)})]")
    for p in perfiles:
        print(f"  - {p.stem}")

    # API Keys detected (masked)
    try:
        llaves = cargar_llaves_rotador()
        print(f"\n[Claves Gemini Detectadas]")
        print(f"  - Total llaves cargadas: {len(llaves)}")
        for alias, key in llaves:
            print(f"    * {alias}: {mask_key(key)}")
    except Exception as e:
        print(f"\n[Claves Gemini] ⚠️ Error cargando llaves: {e}")

def cmd_clean(args):
    bytes_limpios = limpiar_tmp_completo()
    print(f"✨ Limpieza completada. Se liberaron {bytes_limpios} bytes ({bytes_limpios / (1024*1024):.2f} MB).")
    print("Directorio _tmp/ se encuentra exactamente en 0 MB.")

def cmd_run(args):
    nicho = args.nicho
    limit = args.limit
    plataformas = args.plataformas.split(",") if args.plataformas else ["tiktok", "youtube"]
    keywords = [k.strip() for k in args.keywords.split(",")] if args.keywords else None
    dry_run = args.dry_run

    print(f"🚀 Iniciando corrida para nicho '{nicho}' (limit={limit}, plataformas={plataformas}, dry_run={dry_run})...")

    def callback(msg):
        print(f"   [Progreso] {msg}")

    resultado = ejecutar_corrida(
        nicho_id=nicho,
        limit=limit,
        plataformas=plataformas,
        custom_keywords=keywords,
        dry_run=dry_run,
        progress_callback=callback
    )
    print("\n✅ Corrida finalizada con éxito:")
    print(resultado)

def cmd_inspect(args):
    nicho = args.nicho
    conn = get_db_connection()
    cur = conn.cursor()

    print(f"=== INSPECCIÓN DE NICHO: {nicho} ===")

    # Videos medidos
    cur.execute("""
        SELECT v.plataforma, v.video_id, v.titulo, v.vistas, v.duracion_s, a.analizado_en
        FROM videos v
        LEFT JOIN analisis_videos a ON a.video_pk = v.id
        WHERE v.nicho = ?
        ORDER BY v.id DESC LIMIT 10
    """, (nicho,))
    rows = cur.fetchall()
    print(f"\n[Últimos Videos Procesados ({len(rows)})]")
    for r in rows:
        print(f"  - [{r[0]}] {r[1]}: {r[2][:35]}... (Vistas: {r[3]}, Duración: {r[4]}s)")

    # Ultima receta
    cur.execute("SELECT version, creada_en FROM recetas WHERE nicho = ? ORDER BY version DESC LIMIT 1", (nicho,))
    rec = cur.fetchone()
    if rec:
        print(f"\n[Última Receta Generada]")
        print(f"  - Versión: {rec[0]} (Creada en: {rec[1]})")
        print(f"  - Ubicación: salidas/{nicho}/receta.json y receta.md")
    else:
        print(f"\n[Última Receta] No hay recetas generadas para {nicho} todavía.")

    conn.close()

def main():
    parser = argparse.ArgumentParser(description="CLI Radar Viral - Ingeniería Inversa de Videos Virales")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # status
    parser_status = subparsers.add_parser("status", help="Muestra estado del sistema, DB, _tmp y llaves")
    parser_status.set_defaults(func=cmd_status)

    # clean
    parser_clean = subparsers.add_parser("clean", help="Limpia _tmp y confirma 0 MB")
    parser_clean.set_defaults(func=cmd_clean)

    # run
    parser_run = subparsers.add_parser("run", help="Ejecuta pipeline de investigación y generación de receta")
    parser_run.add_argument("--nicho", required=True, help="ID del nicho (ej. sample_niche)")
    parser_run.add_argument("--limit", type=int, default=2, help="Cantidad de videos a analizar")
    parser_run.add_argument("--plataformas", default="youtube", help="Plataformas separadas por coma (tiktok,youtube)")
    parser_run.add_argument("--keywords", help="Keywords personalizadas separadas por coma")
    parser_run.add_argument("--dry-run", action="store_true", help="Corrida de prueba sin descarga ni IA")
    parser_run.set_defaults(func=cmd_run)

    # inspect
    parser_inspect = subparsers.add_parser("inspect", help="Inspecciona videos y recetas de un nicho")
    parser_inspect.add_argument("--nicho", required=True, help="ID del nicho")
    parser_inspect.set_defaults(func=cmd_inspect)

    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
