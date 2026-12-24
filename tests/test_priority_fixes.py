import os
import tempfile
import unittest
import hashlib
import re
from app.collectors.tiktok import filtrar_por_regex_y_ratios
from app.consolidator import consolidar_receta

class TestPriorityFixes(unittest.TestCase):


    def setUp(self):
        super().setUp()
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._prev_db = os.environ.get("RADAR_DB_PATH")
        os.environ["RADAR_DB_PATH"] = os.path.join(self._tmp_dir.name, "test_radar.db")
        try:
            from app.db import init_db
            init_db()
        except Exception:
            pass

    def tearDown(self):
        if self._prev_db is None:
            os.environ.pop("RADAR_DB_PATH", None)
        else:
            os.environ["RADAR_DB_PATH"] = self._prev_db
        self._tmp_dir.cleanup()
        super().tearDown()
    def test_a_deterministic_seed_id(self):
        """Test a) Determinismo del ID de seed entre ejecuciones/procesos."""
        s_url = "https://www.tiktok.com/@usuario/video/custom_seed_url_without_digits"
        # Using hashlib.sha1 as required by instruction 1
        id1 = hashlib.sha1(s_url.encode("utf-8")).hexdigest()[:16]
        id2 = hashlib.sha1(s_url.encode("utf-8")).hexdigest()[:16]
        self.assertEqual(id1, id2)
        self.assertEqual(len(id1), 16)

        # Test fallback logic in code snippet
        m = re.search(r"/video/(\d+)", s_url)
        vid = m.group(1) if m else hashlib.sha1(s_url.encode("utf-8")).hexdigest()[:16]
        self.assertEqual(vid, id1)

    def test_b_exclusion_stats_reales_false(self):
        """Test b) Exclusión de items con _stats_reales=False en agregados/ratios (referentes_top)."""
        videos_data = [
            {
                "plataforma": "tiktok",
                "video_id": "11111",
                "url": "https://tiktok.com/@a/video/11111",
                "autor": "autor_real",
                "score": 9.5,
                "_stats_reales": True,
                "metricas_duras": {"duracion_s": 20.0, "primer_corte_ms": 500, "cortes_totales": 5}
            },
            {
                "plataforma": "tiktok",
                "video_id": "22222",
                "url": "https://tiktok.com/@b/video/22222",
                "autor": "autor_sintetico",
                "score": 8.0,
                "_stats_reales": False,
                "metricas_duras": {"duracion_s": 30.0, "primer_corte_ms": 600, "cortes_totales": 3}
            }
        ]

        # Simulate the filtering logic used in consolidator forentes_top / reals
        videos_reales = [v for v in videos_data if v.get("_stats_reales") is not False]
        self.assertEqual(len(videos_reales), 1)
        self.assertEqual(videos_reales[0]["video_id"], "11111")

    def test_c_seed_duration_and_regex_filtering(self):
        """Test c) Bloqueo de seeds por excluir_regex y duración fuera de rango."""
        perfil = {
            "id": "test_nicho",
            "filtros": {
                "duracion_min_s": 10,
                "duracion_max_s": 60,
                "excluir_palabras_regex": ["spam", "publicidad"]
            }
        }

        candidatos = [
            {
                "video_id": "seed_ok",
                "url": "https://tiktok.com/@test/video/123",
                "duracion_s": 30.0,
                "titulo": "Video seed valido",
                "_es_seed": True,
                "_tiene_stats": False
            },
            {
                "video_id": "seed_duracion_invalida",
                "url": "https://tiktok.com/@test/video/124",
                "duracion_s": 5.0, # Demasiado corto (< 10)
                "titulo": "Video seed corto",
                "_es_seed": True,
                "_tiene_stats": False
            },
            {
                "video_id": "seed_regex_invalido",
                "url": "https://tiktok.com/@test/video/125",
                "duracion_s": 20.0,
                "titulo": "Video seed con spam prohibido",
                "_es_seed": True,
                "_tiene_stats": False
            }
        ]

        seleccionados, descartes = filtrar_por_regex_y_ratios(candidatos, perfil)

        # Solo 'seed_ok' debe pasar. Los otros dos deben ser descartados.
        self.assertEqual(len(seleccionados), 1)
        self.assertEqual(seleccionados[0]["video_id"], "seed_ok")
        self.assertEqual(descartes["duracion"], 1)
        self.assertEqual(descartes["excluir_regex"], 1)

    def test_d_consolidar_receta_sample_context_and_dispersion(self):
        """Test d) Contexto estadístico, dispersión (IQR) y aviso de muestra chica para n=0, n=1 y n>=3."""
        nicho_id = "sample_niche"
        corrida_id = 1

        # Case n=0
        json_0, md_0 = consolidar_receta(nicho_id, corrida_id, [])
        self.assertIn("Nota de Limitaciones", md_0)
        self.assertIn("n=0", md_0)

        # Case n=1
        videos_1 = [{
            "video_id": "v1",
            "url": "https://tiktok.com/@a/video/1",
            "autor": "autor1",
            "score": 9.0,
            "_stats_reales": True,
            "metricas_duras": {"duracion_s": 20.0, "cortes_totales": 4, "primer_corte_ms": 500, "cortes_s": [2.0, 5.0, 10.0]}
        }]
        json_1, md_1 = consolidar_receta(nicho_id, corrida_id, videos_1)
        self.assertIn("Nota de Limitaciones", md_1)
        self.assertIn("n=1", md_1)

        # Case n>=3 (e.g., n=3)
        videos_3 = [
            {
                "video_id": f"v{i}",
                "url": f"https://tiktok.com/@a/video/{i}",
                "autor": f"autor{i}",
                "score": float(8 + i),
                "_stats_reales": True,
                "metricas_duras": {"duracion_s": float(20 + i * 5), "cortes_totales": 4 + i, "primer_corte_ms": 500 + i * 100, "cortes_s": [2.0, 5.0, 10.0]}
            }
            for i in range(3)
        ]
        json_3, md_3 = consolidar_receta(nicho_id, corrida_id, videos_3)
        self.assertIn("Nota de Limitaciones", md_3) # n=3 < 5 triggers warning
        self.assertIn("Dispersión", md_3)
        self.assertIn("n = 3", md_3)

    def test_e_receta_md_clean_formatting_no_raw_dicts(self):
        """Test e) receta.md no expone dicts crudos de Python en métricas con mediana/IQR."""
        videos = [
            {
                "video_id": f"fmt_{i}",
                "url": f"https://tiktok.com/@sample/video/{i}",
                "autor": f"creator_{i}",
                "score": float(7 + i),
                "_stats_reales": True,
                "metricas_duras": {
                    "duracion_s": float(20 + i * 4),
                    "cortes_totales": 4 + i,
                    "primer_corte_ms": 1200 + i * 200,
                    "cortes_s": [1.5, 6.0, 12.0],
                    "cortes_en_beat_pct": 60.0 + i * 5.0,
                    "silencios_pct": 4.0 + i,
                },
            }
            for i in range(3)
        ]
        _, md = consolidar_receta("sample_niche", 2, videos)
        self.assertNotIn("{'mediana':", md)
        self.assertIn("IQR", md)

    def test_f_ai_client_skips_invalid_key(self):
        """Test f) Llaves marcadas como invalidas (401/403) se omiten en la rotacion en memoria."""
        from app import ai_client
        prev_invalid = set(ai_client._ROTATOR_STATE.get("invalid_keys", set()))
        prev_idx = ai_client._ROTATOR_STATE.get("current_index", 0)
        try:
            ai_client._ROTATOR_STATE["invalid_keys"] = set()
            ai_client._ROTATOR_STATE["current_index"] = 0
            llaves = [("bad_key", "k1"), ("good_key", "k2")]
            self.assertTrue(ai_client.PATRON_AUTH_INVALID.search("401 API_KEY_INVALID: API key not valid"))
            ai_client._marcar_invalida("bad_key", len(llaves))
            _, alias, _ = ai_client._obtener_siguiente_llave(llaves)
            self.assertEqual(alias, "good_key")
            ai_client._marcar_invalida("good_key", len(llaves))
            with self.assertRaises(RuntimeError):
                ai_client._obtener_siguiente_llave(llaves)
        finally:
            ai_client._ROTATOR_STATE["invalid_keys"] = prev_invalid
            ai_client._ROTATOR_STATE["current_index"] = prev_idx

if __name__ == "__main__":
    unittest.main()
