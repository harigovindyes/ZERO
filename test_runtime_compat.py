import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))


class TestResourcePaths(unittest.TestCase):
    def test_source_resource_paths(self):
        from core.runtime_paths import project_root, resource_path
        if hasattr(sys, "_MEIPASS"):
            delattr(sys, "_MEIPASS")
        root = project_root()
        self.assertEqual(root, Path(__file__).resolve().parent)
        self.assertEqual(resource_path("assets", "zero-core.png"),
                         root / "assets" / "zero-core.png")

    def test_simulated_frozen_resource_paths(self):
        from core.runtime_paths import project_root, resource_path
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(sys, "_MEIPASS", temp_dir, create=True):
                self.assertEqual(project_root(), Path(temp_dir).resolve())
                self.assertEqual(resource_path("docs", "index.html"),
                                 Path(temp_dir) / "docs" / "index.html")


class TestLogPaths(unittest.TestCase):
    def test_localappdata_log_directory(self):
        from core.runtime_paths import log_dir
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {"LOCALAPPDATA": temp_dir}, clear=False):
                result = log_dir()
                self.assertEqual(result, Path(temp_dir) / "ZERO" / "logs")
                self.assertTrue(result.is_dir())

    def test_inaccessible_log_directory_falls_back_to_temp(self):
        from core.runtime_paths import log_dir
        with patch("core.runtime_paths.localappdata_dir",
                   return_value=Path("Z:/unavailable/ZERO")):
            with patch("core.runtime_paths.tempfile.gettempdir",
                       return_value=tempfile.gettempdir()):
                result = log_dir()
                self.assertTrue(result.is_absolute())


class TestUserDataPaths(unittest.TestCase):
    def test_user_data_uses_localappdata(self):
        from core.runtime_paths import appdata_dir
        with tempfile.TemporaryDirectory() as local_dir, tempfile.TemporaryDirectory() as roaming_dir:
            with patch.dict(os.environ, {
                "LOCALAPPDATA": local_dir,
                "APPDATA": roaming_dir,
            }, clear=False):
                self.assertEqual(appdata_dir(), Path(local_dir) / "ZERO")

    def test_legacy_config_and_memory_migrate_without_overwriting(self):
        from core.runtime_paths import appdata_dir, migrate_legacy_user_data
        with tempfile.TemporaryDirectory() as local_dir, tempfile.TemporaryDirectory() as roaming_dir:
            legacy = Path(roaming_dir) / "ZERO"
            (legacy / "memory").mkdir(parents=True)
            (legacy / "config.json").write_text('{"ai": {"provider": "ollama"}}', encoding="utf-8")
            (legacy / "memory" / "notes.json").write_text('{"notes": []}', encoding="utf-8")
            target_config = Path(local_dir) / "ZERO" / "config.json"
            target_config.parent.mkdir(parents=True)
            target_config.write_text('{"ai": {"provider": "openai"}}', encoding="utf-8")

            with patch.dict(os.environ, {
                "LOCALAPPDATA": local_dir,
                "APPDATA": roaming_dir,
            }, clear=False):
                migrate_legacy_user_data()
                self.assertEqual(
                    target_config.read_text(encoding="utf-8"),
                    '{"ai": {"provider": "openai"}}',
                )
                self.assertEqual(
                    (appdata_dir() / "memory" / "notes.json").read_text(encoding="utf-8"),
                    '{"notes": []}',
                )
                self.assertTrue((legacy / "config.json").exists())


class TestOllamaDiscovery(unittest.TestCase):
    def test_missing_ollama_is_reported(self):
        from core import startup
        with patch("core.startup.discover_ollama_executable", return_value=None):
            self.assertIsNone(startup._start_ollama_serve())

    def test_standard_windows_location_discovery(self):
        from core import startup
        with tempfile.TemporaryDirectory() as temp_dir:
            ollama_dir = Path(temp_dir) / "Programs" / "Ollama"
            ollama_dir.mkdir(parents=True)
            exe = ollama_dir / "ollama.exe"
            exe.touch()
            with patch("core.startup.shutil.which", return_value=None):
                with patch.dict(os.environ, {"LOCALAPPDATA": temp_dir}, clear=False):
                    self.assertEqual(startup.discover_ollama_executable(), str(exe))

    def test_missing_model_never_starts_pull(self):
        from core import startup
        with patch("core.startup.ollama_model_status",
                   return_value=(True, False, "Model 'qwen2.5:1.5b' is not installed.")):
            with patch("core.startup.subprocess.Popen") as popen:
                self.assertFalse(startup._ensure_model_installed())
                popen.assert_not_called()

    def test_missing_server_status(self):
        from core import startup
        with patch("core.startup.httpx.get",
                   side_effect=ConnectionError("offline")):
            reachable, installed, detail = startup.ollama_model_status()
            self.assertFalse(reachable)
            self.assertFalse(installed)
            self.assertIn("unavailable", detail)


class TestSingleInstanceGuard(unittest.TestCase):
    def test_second_gui_instance_is_not_acquired(self):
        from core.single_instance import SingleInstanceGuard

        class Kernel:
            def CreateMutexW(self, *_args):
                return 12345
            def GetLastError(self):
                return 183
            def CloseHandle(self, *_args):
                return True

        guard = SingleInstanceGuard()
        with patch("core.single_instance.sys.platform", "win32"):
            with patch("core.single_instance.ctypes.windll") as windll:
                windll.kernel32 = Kernel()
                with patch("core.single_instance.ctypes.c_void_p", create=True):
                    with patch("core.single_instance.ctypes.c_bool", create=True):
                        with patch("core.single_instance.ctypes.c_wchar_p", create=True):
                            self.assertFalse(guard.acquire())

    def test_non_windows_allows_cli_or_test_startup(self):
        from core.single_instance import SingleInstanceGuard
        guard = SingleInstanceGuard()
        with patch("core.single_instance.sys.platform", "linux"):
            self.assertTrue(guard.acquire())


class TestVoiceCompatibility(unittest.TestCase):
    def test_voice_initialization_failure_does_not_raise(self):
        from core.voice import configure_desktop_voice

        import core.providers.local_voice as local_voice
        with patch.object(local_voice, "SpeechRecognitionSTTProvider",
                          side_effect=RuntimeError("missing microphone")):
            with patch.object(local_voice, "PyTTSx3Provider",
                              side_effect=RuntimeError("missing SAPI")):
                configured, failures = configure_desktop_voice()
                self.assertFalse(configured)
                self.assertTrue(any("speech recognition" in item for item in failures))
                self.assertTrue(any("text-to-speech" in item for item in failures))


if __name__ == "__main__":
    unittest.main()
