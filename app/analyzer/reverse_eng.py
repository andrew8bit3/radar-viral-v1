import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from google.genai import types
from app.ai_client import llamar_gemini_con_meta, extraer_json_robusto
from app.analyzer.visuals import detectar_mime_pillow


def analizar_video_multimodal(
    video_info: Dict[str, Any],
    metricas_duras: Dict[str, Any],
    transcripcion: List[Dict[str, Any]],
    hook_frames: List[Path],
    storyboard_path: Optional[Path],
    nicho_contexto: str = "",
    tipo_analisis: Optional[str] = None,
) -> Tuple[Dict[str, Any], str]:
    metricas_resumen = {
        "duracion_s": metricas_duras.get("duracion_s"),
        "resolucion": f"{video_info.get('width', 0)}x{video_info.get('height', 0)}",
        "aspect_ratio": video_info.get("aspect_ratio"),
        "fps": video_info.get("fps"),
        "cortes_totales": metricas_duras.get("cortes_totales"),
        "primer_corte_ms": metricas_duras.get("primer_corte_ms"),
        "cortes_s": (metricas_duras.get("cortes_s") or [])[:40],
        "cortes_en_beat_pct": metricas_duras.get("cortes_en_beat_pct"),
        "silencios_pct": metricas_duras.get("silencios_pct"),
        "beats_count": metricas_duras.get("beats_count"),
        "rms_medio": metricas_duras.get("rms_medio"),
    }

    trans_corta = [
        {"t": f"{s.get('start', 0)}-{s.get('end', 0)}s", "txt": s.get("texto", "")}
        for s in transcripcion[:40]
    ]

    extra_animacion = ""
    if tipo_analisis == "animacion_narrativa":
        extra_animacion = """
ENFOQUE ADICIONAL (Animación Narrativa / Ref Remotion):
Analiza especialmente:
- Gancho visual y verbal de 0–3 s (premisa, plano cerrado, contraste o pregunta).
- Ritmo de cambio visual/escena (cada cuántos segundos cambia plano, expresión o prop).
- Estructura por beats (setup, escalada, giro, cliffhanger/cierre PART 1 o loop).
- Tipo de encuadre/escenografía reutilizable en Remotion (plano medio, pantalla de celular, espejo, silueta, zoom lento, cámara estática).
- Subtítulos/overlays y SFX/pausas dramáticas.
"""

    prompt = f"""
Eres un analista experto en ingenieria inversa de videos virales (TikTok y YouTube Shorts).
Contexto del nicho: {nicho_contexto or 'General'}
{extra_animacion}
Adjunto recibes:
- Fotogramas del hook (0.0s a 3.0s).
- Un storyboard 3x3 de TODO el video con el timestamp real impreso en cada esquina.

REGLAS ESTRICTAS:
- NO inventes cortes, duraciones ni porcentajes que contradigan las metricas duras.
- Describe SOLO lo que realmente ves en los fotogramas y lees en la transcripcion.
- Responde UNICAMENTE con un objeto JSON valido, sin texto extra.

Metricas duras medidas en codigo:
{json.dumps(metricas_resumen, ensure_ascii=False, indent=2)}

Transcripcion con timestamps reales:
{json.dumps(trans_corta, ensure_ascii=False, indent=2)}

En reglas_accionables devuelve de 3 a 5 reglas distintas (hook, ritmo, visual, audio y cierre/CTA).
Estructura JSON exacta requerida:
{{
  "hook_analisis": "Descripcion concreta de lo que pasa entre 0.0 y 3.0s",
  "hook_tipo": "ej. Accion inmediata / POV / Resultado primero / Pregunta",
  "hook_visual": "Que se ve en el primer plano real",
  "hook_texto_pantalla": "Texto exacto visible en pantalla o 'ninguno'",
  "hook_audio_inicio": "Que se oye al iniciar segun transcripcion/energia",
  "primer_estimulo_ms": 0,
  "patrones_visuales": ["patron visual concreto 1", "patron 2"],
  "transiciones_observadas": ["corte_seco", "zoom_punch"],
  "subtitulos_zona": "ej. Centro inferior / Centro / Sin subtitulos",
  "subtitulos_palabras_por_golpe": "ej. 2-4 palabras / frase corta / ninguno",
  "subtitulos_animacion": "ej. Pop / Fade / Estatico / Ninguno",
  "subtitulos_con_caja_fondo": false,
  "zoom_punch_estimados": 0,
  "overlays_observados": ["sticker", "flecha", "logo"],
  "audio_voz_vs_musica": "Descripcion corta",
  "sfx_observados": ["momento y sonido inferido o 'no detectable por frames'"],
  "cierre_cta": "Que pasa en los ultimos 3-5 segundos",
  "cta_tipo": "ej. WhatsApp/DM / Comentarios / Seguir / Loop / Ninguno",
  "cta_inicio_antes_fin_s": 3.0,
  "cta_estructura": "Texto/accion exacta del cierre",
  "usa_loop": false,
  "nota_clave": "En 1 frase por que retiene este video",
  "errores_evitar": ["posible debilidad o riesgo si se nota"],
  "reglas_accionables": [
    {{
      "id": "R01",
      "categoria": "hook",
      "regla": "Regla concreta replicable en edicion",
      "valor_objetivo": "Objetivo medible",
      "prioridad": "alta"
    }}
  ]
}}
"""

    contents: List[Any] = [prompt]

    hook_seleccion = hook_frames[:1] + hook_frames[1:5:2] + hook_frames[-1:] if len(hook_frames) > 4 else hook_frames
    vistos = set()
    for f in hook_seleccion:
        if f in vistos or not f.exists():
            continue
        vistos.add(f)
        try:
            contents.append(types.Part.from_bytes(data=f.read_bytes(), mime_type=detectar_mime_pillow(f)))
        except Exception:
            pass

    if storyboard_path and storyboard_path.exists():
        try:
            contents.append(types.Part.from_bytes(data=storyboard_path.read_bytes(), mime_type=detectar_mime_pillow(storyboard_path)))
        except Exception:
            pass

    try:
        resp_txt, modelo_usado = llamar_gemini_con_meta(prompt="", contents=contents)
        parsed = extraer_json_robusto(resp_txt)
        return parsed, modelo_usado
    except Exception as e:
        return {
            "error_ia": True,
            "hook_analisis": f"Error en analisis IA: {str(e)[:200]}",
            "patrones_visuales": [],
            "reglas_accionables": [],
            "nota_clave": "Analisis IA pendiente por error de API",
        }, "error_ia"
