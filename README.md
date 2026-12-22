> **English Summary:** Local reverse-engineering pipeline for short-form videos (TikTok and YouTube) with SQLite WAL deduplication, `ffprobe`/`ffmpeg` media and audio analysis, `faster-whisper` transcription, Gemini-based synthesis (`receta.json` / `receta.md`), CLI, and a FastAPI/React UI. Includes isolated unit tests (`tests/test_priority_fixes.py`), GitHub Actions CI, and MIT license.

---
# Radar Viral (Ingeniería Inversa de Videos Virales)

Aplicación local y optimizada de ingeniería inversa de videos virales multinicho (TikTok y YouTube). Diseñada para automatizar la recolección, filtrado estricto, análisis multimedia profundo (storyboards, timestamps, cortes, audio RMS/silencios, transcripciones con `faster-whisper`), análisis multimodal con Google Gemini y consolidación en recetas accionables (`receta.json` y `receta.md`).

---

## ??? Arquitectura del Pipeline

El sistema está modularizado bajo `./` (o el directorio de trabajo aislado):

```text
app/
  +-- __init__.py
  +-- config.py                # Carga de configuración local y perfiles de nicho
  +-- db.py                    # Base SQLite WAL, deduplicación estricta y control de historial
  +-- cleanup.py               # Gestión segura de temporales (_tmp/) y cero basura
  +-- ai_client.py             # Cliente Gemini con rotación de API keys en memoria y parsing robusto
  +-- collectors/
  ¦   +-- tiktok.py            # Recolección Playwright (Edge) con filtros y regex
  ¦   +-- youtube.py           # Recolección yt_dlp con filtrado por vistas/duración
  +-- analyzer/
  ¦   +-- media.py             # Análisis ffprobe/ffmpeg (cortes de escena, RMS, silencios, Whisper)
  ¦   +-- visuals.py           # Generación de storyboards y frames clave de hook
  ¦   +-- reverse_eng.py       # Prompts multimodales estructurados para Gemini
  +-- consolidator.py          # Estadísticas en Python y compilación de receta.json / receta.md
  +-- pipeline.py              # Orquestador general con callbacks y limpieza garantizada
  +-- cli.py                   # Interfaz de línea de comandos headless
  +-- server.py                # API FastAPI (Fase 3) + UI React/Tailwind
```

---

## ?? Requisitos Técnicos

- **Python**: 3.12.10 (entorno virtual recomendado en `.venv`).
- **Node.js**: v22+ (para el frontend de React + Vite + Tailwind en `web/`).
- **Binarios del Sistema**: `ffmpeg` y `ffprobe` en el `PATH`.
- **Navegador**: Microsoft Edge (integrado con Playwright vía `channel="msedge"`).
- **Aceleración GPU (Opcional)**: GPU opcional (soporte ROCm/CUDA/aceleración local con fallback automático a CPU int8 en Whisper).

---

## ?? Instalación Paso a Paso

1. **Clonar o situarse en el repositorio aislado**:
   ```bash
   cd ./
   ```

2. **Crear y activar el entorno virtual Python**:
   ```bash
   python -m venv .venv
   .venv\Scripts\Activate
   ```

3. **Instalar dependencias de Python e instalar navegadores**:
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```

4. **Instalar dependencias del Frontend (Fase 3)**:
   ```bash
   cd web
   npm install
   npm run build
   cd ..
   ```

5. **Configuración local (`data/config_local.json`)**:
   Asegure que los parámetros y rutas de su entorno local estén configurados correctamente. El sistema utiliza de forma segura el rotador de llaves configurado en `variables de entorno (.env / GEMINI_API_KEY)` (si está disponible) o variables de entorno locales.

---

## ??? Cómo Ejecutarlo

### 1. Ejecución CLI Headless (Generación de Receta)
Para procesar un nicho específico (ej. `coquette`) limitando la búsqueda a un número de videos:
```bash
python -m app.cli run --nicho coquette --limit 3
```

### 2. Servidor API y Web (Fase 3)
Para levantar el servidor FastAPI junto con la interfaz web en `http://127.0.0.1:8765`:
```bash
python -m app.server
```

---

## ?? Límites Estrictos y Políticas de Seguridad

- **Cero Basura**: Todos los archivos temporales (`.mp4`, `.wav`, storyboards PNG) se alojan exclusivamente en `_tmp/<run_id>/<video_id>/` y son purgados automáticamente al finalizar cada corrida (`shutil.rmtree`).
- **Protección de Credenciales**: No se permite imprimir, registrar ni almacenar claves API en disco, bases de datos ni logs. Rotación segura en memoria.
- **Deduplicación Estricta**: Verificación previa en `data/radar.db` mediante `UNIQUE(nicho, plataforma, video_id)` antes de cualquier descarga o enriquecimiento.
- **Control de Historial**: Conservación automática de las últimas 5 recetas por nicho en la base de datos.

