"""Unit tests for LocalForge IDE core modules."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from localforge.ai.tools import AIToolRegistry
from localforge.core.backup import BackupManager

from localforge.core.config import ConfigManager
from localforge.core.custom_thinker import CustomThinker
from localforge.core.icon_manager import IconManager
from localforge.core.ide_bridge import IDEBridge
from localforge.core.llama_engine import auto_discover_llama_cpp, find_llama_cpp_executables
from localforge.core.model_scanner import ModelScanner
from localforge.core.plugin_manager import PluginManager
from localforge.core.project_manager import ProjectManager
from localforge.core.system_monitor import (
    SystemStats,
    estimate_model_memory_gb,
    get_system_stats,
    recommend_model_settings,
)
from localforge.core.token_manager import (
    SmartContextCache,
    TaskMemory,
    TokenUsageSnapshot,
    compress_conversation,
)


class TestModelScanner(unittest.TestCase):
    def test_scan_recursive_gguf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "qwen"
            sub.mkdir()
            (root / "llama-3-8b.gguf").write_bytes(b"1234")
            (sub / "qwen2.5-coder.gguf").write_bytes(b"12345678")
            (sub / "readme.txt").write_text("ignore", encoding="utf-8")

            models = ModelScanner().scan(root)
            names = [m.name for m in models]
            self.assertEqual(len(models), 2)
            self.assertIn("llama-3-8b", names)
            self.assertIn("qwen2.5-coder", names)


class TestIconManager(unittest.TestCase):
    def test_brand_matching_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            icons_root = Path(tmp) / "icons"
            mgr = IconManager(icons_root=icons_root)
            self.assertEqual(mgr.detect_brand("Qwen2.5-Coder-7B"), "qwen")
            self.assertEqual(mgr.detect_brand("UnknownModel-1B"), "default_ai")


class TestCustomThinker(unittest.TestCase):
    def test_plan_and_validate(self) -> None:
        thinker = CustomThinker()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
            pm = ProjectManager()
            pm.set_project_root(root)
            plan = thinker.plan("app.py dosyasını düzenle", project_manager=pm)
            self.assertTrue(len(plan.steps) >= 2)
            self.assertIn("app.py", plan.candidate_files)

            issues = thinker.validate_python_blocks("```python\ndef broken(:\n    pass\n```")
            self.assertTrue(len(issues) >= 1)


class TestPluginManager(unittest.TestCase):
    def test_discover_and_toggle(self) -> None:
        mgr = PluginManager(plugins_dir=Path("plugins"))
        plugins = mgr.discover()
        self.assertTrue(len(plugins) >= 1)
        pid = plugins[0].id
        ok, _ = mgr.enable_plugin(pid)
        self.assertTrue(ok)
        ok2, _ = mgr.disable_plugin(pid)
        self.assertTrue(ok2)


class TestConfigManager(unittest.TestCase):
    def test_save_and_load_global(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(global_path=Path(tmp) / "settings.json")
            cfg.app_config.ai.gguf_models_dir = "D:/AI/Models"
            cfg.save_global()

            cfg2 = ConfigManager(global_path=Path(tmp) / "settings.json")
            self.assertEqual(cfg2.app_config.ai.gguf_models_dir, "D:/AI/Models")


class TestLlamaCppDiscovery(unittest.TestCase):
    def test_find_executables_in_build_bin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "build" / "bin" / "Release"
            bin_dir.mkdir(parents=True)
            (bin_dir / "llama-server.exe").write_bytes(b"exe")
            (bin_dir / "llama-cli.exe").write_bytes(b"exe")

            exes = find_llama_cpp_executables(tmp)
            self.assertTrue(exes.is_valid)
            self.assertIsNotNone(exes.server_exe)
            self.assertIsNotNone(exes.cli_exe)


class TestSystemMonitor(unittest.TestCase):
    def test_get_system_stats(self) -> None:
        stats = get_system_stats()
        self.assertGreater(stats.ram_total_gb, 0.0)

    def test_rtx3050_6gb_recommendations(self) -> None:
        stats = SystemStats(ram_total_gb=16.0, ram_avail_gb=10.0, vram_total_gb=6.0, vram_used_gb=0.5)
        rec_4gb = recommend_model_settings(4 * (1024**3), stats)
        self.assertEqual(rec_4gb["ctx_size"], 4096)
        self.assertEqual(rec_4gb["gpu_layers"], -1)
        self.assertEqual(rec_4gb["warning"], "")

        rec_8gb = recommend_model_settings(8 * (1024**3), stats)
        self.assertGreater(rec_8gb["gpu_layers"], 0)


class TestTurkishUTF8AndAITools(unittest.TestCase):
    def test_turkish_utf8_roundtrip(self) -> None:
        sample = "Çığlık, öğrenci, şişe, IĞDIR, İstanbul, güzel."
        with tempfile.TemporaryDirectory() as tmp:
            pm = ProjectManager()
            pm.set_project_root(Path(tmp))
            reg = AIToolRegistry(pm, BackupManager(Path(tmp)))
            res = reg.create_file("turkce_test.py", f'# -*- coding: utf-8 -*-\nTEXT = "{sample}"\n')
            self.assertTrue(res.ok)
            read_res = reg.read_file("turkce_test.py")
            self.assertTrue(read_res.ok)
            self.assertIn(sample, read_res.data)

    def test_ai_create_and_run_merhaba_py(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pm = ProjectManager()
            pm.set_project_root(root)
            reg = AIToolRegistry(pm, BackupManager(root))
            action = AIToolRegistry.parse_json_action(
                '{"action": "create_file", "path": "merhaba.py", "content": "print(\'Merhaba Yoldaş\')"}'
            )
            self.assertIsNotNone(action)
            res = reg.execute_action(action)  # type: ignore[arg-type]
            self.assertTrue(res.ok)
            target = root / "merhaba.py"
            self.assertTrue(target.is_file())

            out = subprocess.check_output(
                [sys.executable, str(target)],
                encoding="utf-8",
            ).strip()
            self.assertEqual(out, "Merhaba Yoldaş")

    def test_path_traversal_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pm = ProjectManager()
            pm.set_project_root(Path(tmp))
            reg = AIToolRegistry(pm)
            res = reg.create_file("../disari.py", "print(1)")
            self.assertFalse(res.ok)


    def test_split_multibyte_utf8_stream(self) -> None:
        import codecs
        text = "Şu anda proje klasörü açık değil. Size nasıl yardımcı olabilirim? Türkçe karakter testi: ş ğ ı İ ö ü ç Ş Ğ"
        raw = text.encode("utf-8")
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        out = []
        # Feed 1 byte at a time to simulate arbitrary chunk boundaries
        for i in range(len(raw)):
            out.append(dec.decode(raw[i : i + 1], final=False))
        out.append(dec.decode(b"", final=True))
        self.assertEqual("".join(out), text)


class TestPersistentSettingsAndAutoDiscovery(unittest.TestCase):
    def test_corrupt_settings_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "config" / "settings.json"
            settings_path.parent.mkdir(parents=True)
            settings_path.write_text("{BROKEN JSON!!!", encoding="utf-8")

            cfg = ConfigManager(global_path=settings_path)
            self.assertEqual(cfg.app_config.theme, "dark")
            self.assertTrue(settings_path.with_suffix(".json.corrupt").is_file())

    def test_auto_discover_winget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wg_pkg = Path(tmp) / "ggml.llama.cpp" / "bin"
            wg_pkg.mkdir(parents=True)
            (wg_pkg / "llama-server.exe").write_bytes(b"exe")
            (wg_pkg / "llama-cli.exe").write_bytes(b"exe")

            exes = auto_discover_llama_cpp(winget_root=Path(tmp))
            self.assertTrue(exes.is_valid)
            self.assertIsNotNone(exes.server_exe)

    def test_messi_auto_inspection_and_file_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            messi = root / "test" / "messi"
            messi.mkdir(parents=True)
            (messi / "index.html").write_text("<html><body><h1>Messi</h1></body></html>", encoding="utf-8")
            (messi / "style.css").write_text("body {\n  color: #fff;\n", encoding="utf-8")  # incomplete

            pm = ProjectManager()
            pm.set_project_root(root)
            reg = AIToolRegistry(pm, BackupManager(root))

            listed = reg.list_files("test/messi")
            self.assertTrue(listed.ok)
            self.assertIn("test/messi/index.html", listed.data)
            self.assertIn("test/messi/style.css", listed.data)
            self.assertNotIn("test/messi/script.js", listed.data)

            info = reg.get_file_info("test/messi/style.css")
            self.assertTrue(info.ok)
            self.assertTrue(info.data["is_file"])
            self.assertGreater(info.data["size_bytes"], 0)


class TestSmartTokenManager(unittest.TestCase):
    def test_context_cache_and_task_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "app.py"
            f.write_text("print(1)\n", encoding="utf-8")

            cache = SmartContextCache()
            self.assertTrue(cache.should_include("app.py", f, "print(1)\n"))
            self.assertFalse(cache.should_include("app.py", f, "print(1)\n"))
            f.write_text("print(2)\n", encoding="utf-8")
            self.assertTrue(cache.should_include("app.py", f, "print(2)\n"))

            tm = TaskMemory(goal="Flask API", completed_actions=["app.py oluşturuldu"])
            tm.save(root)
            tm2 = TaskMemory.load(root)
            self.assertEqual(tm2.goal, "Flask API")
            self.assertEqual(tm2.completed_actions, ["app.py oluşturuldu"])

    def test_conversation_compression(self) -> None:
        msgs = [{"role": "user", "content": f"Mesaj {i} " + ("x" * 200)} for i in range(8)]
        comp, active = compress_conversation(msgs, max_history_tokens=50, keep_recent=3)
        self.assertTrue(active)
        self.assertEqual(len(comp), 4)  # 1 summary + 3 recent

        snap = TokenUsageSnapshot(input_tokens=100, output_tokens=50, max_context=4096, exact=False, compression_active=True)
        self.assertIn("(Tahmini)", snap.format_monitor_text())
        self.assertIn("Compression: Active", snap.format_monitor_text())

    def test_agent_tool_call_list_and_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_text("<h1>Berkay Tech</h1>", encoding="utf-8")
            (root / "style.css").write_text("body { color: #fff; }", encoding="utf-8")

            pm = ProjectManager()
            pm.set_project_root(root)
            reg = AIToolRegistry(pm, BackupManager(root))

            act1 = AIToolRegistry.parse_json_action('```json\n{"action": "list_files"}\n```')
            self.assertIsNotNone(act1)
            res1 = reg.execute_action(act1)  # type: ignore[arg-type]
            self.assertTrue(res1.ok)
            self.assertIn("index.html", res1.data)

            act2 = AIToolRegistry.parse_json_action('{"action": "read_file", "path": "index.html"}')
            self.assertIsNotNone(act2)
            res2 = reg.execute_action(act2)  # type: ignore[arg-type]
            self.assertTrue(res2.ok)
            self.assertIn("Berkay Tech", res2.data)

    def test_ide_bridge_state_and_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_text("print('IDE Bridge OK')\n", encoding="utf-8")
            pm = ProjectManager()
            pm.set_project_root(root)
            cfg = ConfigManager(global_path=root / "settings.json")
            bridge = IDEBridge(pm, cfg)

            state = bridge.get_ide_state()
            self.assertEqual(state["project_root"], str(root))
            self.assertIn("list_files", state["available_tools"])

            r_list = bridge.execute_tool("list_files", {"path": "."})
            self.assertTrue(r_list.ok)
            self.assertIn("main.py", r_list.data)

            r_read = bridge.execute_tool("read_file", {"path": "main.py"})
            self.assertTrue(r_read.ok)
            self.assertIn("IDE Bridge OK", r_read.data)


if __name__ == "__main__":
    unittest.main()
