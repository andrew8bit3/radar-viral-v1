> **English Summary:** Local reverse-engineering pipeline for short-form videos (TikTok and YouTube) with SQLite WAL deduplication, `ffprobe`/`ffmpeg` media and audio analysis, `faster-whisper` transcription, Gemini-based synthesis (`receta.json` / `receta.md`), CLI, and a FastAPI/React UI. Includes isolated unit tests (`tests/test_priority_fixes.py`), GitHub Actions CI (Python tests + frontend build), and MIT license.

# Radar Viral (Ingeniería Inversa de Videos Virales)

Aplicación local y optimizada de ingeniería inversa de videos virales multinicho (TikTok y YouTube). Diseñada para automatizar la recolección, filtrado estricto, análisis multimedia profundo (storyboards, timestamps, cortes, audio RMS/silencios, transcripciones con `faster-whisper`), análisis multimodal con Google Gemini y consolidación en recetas accionables (`receta.json` y `receta.md`).

## Arquitectura del Pipeline

```text
app/
  ├── __init__.py
  ├── config.py                # Carga de configuración local y perfiles de nicho
  ├── db.py                    # Base SQLite WAL, deduplicación estricta y control de historial
  ├── cleanup.py               # Gestión segura de temporales (_tmp/) y cero basura
  ├── ai_client.py             # Cliente Gemini con rotación de API keys en memoria y parsing robusto
  ├── collectors/
  │   ├── tiktok.py            # Recolección Playwright (Edge/Chromium) con filtros y regex
  │   └── youtube.py           # Recolección yt_dlp con filtrado por vistas/duración
  ├── analyzer/
  │   ├── media.py             # Análisis ffprobe/ffmpeg (cortes de escena, RMS, silencios, Whisper)
  │   ├── visuals.py           # Generación de storyboards y frames clave de hook
  │   └── reverse_eng.py       # Prompts multimodales estructurados para Gemini
  ├── consolidator.py          # Estadísticas en Python y compilación de receta.json / receta.md
  ├── pipeline.py              # Orquestador general con callbacks y limpieza garantizada
  ├── cli.py                   # Interfaz de línea de comandos headless
  └── server.py                # API FastAPI + UI React/Tailwind
```

## Requisitos Técnicos

- **Python:** 3.12 (entorno virtual recomendado en `.venv`).
- **Node.js:** v22+ (para el frontend de React + Vite + Tailwind en `web/`).
- **Binarios del Sistema:** `ffmpeg` y `ffprobe` en el `PATH`.
- **Navegador:** Playwright sobre motor Chromium. `browser_channel` usa `"msedge"` (Microsoft Edge) por defecto en `data/config_local.json`, pero también soporta `"chrome"` (Google Chrome) o `""` / `null` (Chromium integrado de Playwright).
- **Aceleración GPU (Opcional):** soporte ROCm/CUDA/aceleración local con fallback automático a CPU `int8` en Whisper.

## Instalación Paso a Paso

1. Clonar el repositorio y entrar a la carpeta del proyecto:
   ```bash
   git clone https://github.com/andrew8bit3/radar-viral-v1.git
   cd radar-viral-v1
   ```
2. Crear y activar el entorno virtual Python 3.12:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   ```
3. Instalar dependencias de Python y Playwright:
   ```bash
   pip install -r requirements.txt
   playwright install msedge   # o: playwright install chromium
   ```
4. Instalar dependencias y compilar el Frontend:
   ```bash
   cd web && npm install && npm run build && cd ..
   ```
5. Configurar credenciales: copia `.env.example` a `.env` y define `GEMINI_API_KEY` (nunca subas `.env` ni `keys.txt` al repositorio).

## Cómo Ejecutarlo

- **CLI (perfil de ejemplo incluido):**
  ```bash
  python -m app.cli run --nicho sample_niche --limit 3
  ```
- **Servidor API y UI Web:**
  ```bash
  python -m app.server
  ```
  Abrir `http://127.0.0.1:8765` en el navegador.
- **Pruebas unitarias:**
  ```bash
  python -m unittest discover -s tests -v
  ```

## Límites Estrictos y Políticas de Seguridad

- **Cero Basura:** temporales (`.mp4`, `.wav`, PNG) en `_tmp/<run_id>/<video_id>/` con limpieza automática.
- **Protección de Credenciales:** lee `.env` / `GEMINI_API_KEY` o `keys.txt` en memoria; nunca se escriben claves en el repositorio, la BD ni los logs.
- **Deduplicación Estricta:** `UNIQUE(nicho, plataforma, video_id)` en `data/radar.db`.
- **Control de Historial:** últimas 5 recetas por nicho en la base de datos.
