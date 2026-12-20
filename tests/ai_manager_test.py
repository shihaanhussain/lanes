"""Synthetic local AI provider verification and VRAM management tests (1.46)."""
import sys, unittest
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import ai_manager as aim


class AIManagerTest(unittest.TestCase):
    def test_rejects_remote_urls(self):
        with self.assertRaises(ValueError):
            aim._local_json("https://api.openai.com/v1/models")

    def test_ollama_probe_and_unload(self):
        tags = {"models": [{"name": "llama3:8b"}, {"name": "qwen2.5:14b"}]}
        ps_before = {"models": [{"name": "llama3:8b", "size": 5 * 2**30, "size_vram": 4 * 2**30}]}
        ps_after = {"models": []}
        with patch.object(aim, "_local_json", side_effect=[tags, ps_before, {}, tags, ps_after]):
            st = aim.probe_ollama()
            self.assertTrue(st["online"])
            self.assertEqual(st["vram_gb"], 4.0)
            self.assertEqual(len(st["loaded"]), 1)
            res = aim.unload_ollama_model("llama3:8b")
            self.assertTrue(res["unloaded"])
            self.assertEqual(res["remaining_vram_gb"], 0.0)
        with self.assertRaises(ValueError):
            aim.unload_ollama_model("bad model; rm -rf")

    def test_lmstudio_offline_and_online(self):
        with patch.object(aim, "_local_json", side_effect=OSError("refused")):
            self.assertFalse(aim.probe_lmstudio()["online"])
        with patch.object(aim, "_local_json", return_value={"data": [{"id": "mistral-7b"}]}):
            st = aim.probe_lmstudio()
            self.assertTrue(st["online"])
            self.assertEqual(st["models"], ["mistral-7b"])

    def test_gguf_placement_recommendations(self):
        # Full fit on 16 GB free GPU
        with patch.object(aim.lanes, "video_free", return_value={"total": 16.0, "free": 12.0}):
            r = aim.recommend_gguf_placement(model_gb=6.0, total_layers=32, headroom_gb=1.5)
            self.assertEqual(r["placement"], "fit")
            self.assertEqual(r["gpu_layers"], 32)
        # Partial offload on 6 GB free GPU for 9 GB model
        with patch.object(aim.lanes, "video_free", return_value={"total": 8.0, "free": 6.0}):
            r = aim.recommend_gguf_placement(model_gb=9.0, total_layers=36, headroom_gb=1.5)
            self.assertEqual(r["placement"], "layers")
            self.assertEqual(r["gpu_layers"], 18)  # 4.5 / 9.0 * 36 = 18
        # Tight VRAM -> CPU fallback
        with patch.object(aim.lanes, "video_free", return_value={"total": 4.0, "free": 1.6}):
            r = aim.recommend_gguf_placement(model_gb=5.0, total_layers=32, headroom_gb=1.5)
            self.assertEqual(r["placement"], "cpu")
            self.assertEqual(r["gpu_layers"], 0)

    def test_vram_budget(self):
        cards = [dict(name="RTX 4090", vendor="NVIDIA", identity="10de:2757:0000", total=16.0, used=4.0, free=12.0, load=15)]
        with patch.object(aim.graphics_cards, "readings", return_value=cards), \
                patch.object(aim, "probe_ollama", return_value=dict(vram_gb=2.0, loaded=[])), \
                patch.object(aim.lanes, "queue_read", return_value=[]), \
                patch.object(aim.lanes, "video_reservations", return_value={"10de:2757:0000": 3.0}):
            b = aim.vram_budget()
            self.assertEqual(b["adapters"][0]["usable_gb"], 9.0)
            self.assertEqual(b["ollama_vram_gb"], 2.0)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
