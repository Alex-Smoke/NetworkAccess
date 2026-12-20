"""Offline regression tests. No real network, DNS or driver operations."""
import ast
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch, Mock

SOURCE = Path(os.environ.get("NETWORKACCESS_TEST_SOURCE", Path(__file__).resolve().parents[1] / "src")).resolve()

class CompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        paths = types.ModuleType("app_paths")
        paths.ROOT = cls.root
        paths.DATA_DIR = cls.root / "data"
        paths.CONFIG_DIR = cls.root / "configs"
        paths.LOG_DIR = cls.root / "logs"
        for path in (paths.DATA_DIR, paths.CONFIG_DIR, paths.LOG_DIR):
            path.mkdir()
        cls.modules_patch = patch.dict(sys.modules, {"app_paths": paths})
        cls.modules_patch.start()
        cls.path_patch = patch.object(sys, "path", [str(SOURCE), *sys.path])
        cls.path_patch.start()
        if sys.platform != "win32":
            sys.modules["winreg"] = types.ModuleType("winreg")
        with patch("logging.basicConfig"), patch("logging.handlers.RotatingFileHandler"):
            cls.dns = importlib.import_module("dns_manager")
            cls.engine = importlib.import_module("engine_manager")
        cls.backup = cls.dns.BACKUP

    @classmethod
    def tearDownClass(cls):
        cls.path_patch.stop()
        cls.modules_patch.stop()
        cls.temp.cleanup()

    def setUp(self):
        self.backup.unlink(missing_ok=True)
        self.manager = self.dns.DNSManager()
        self.snapshot = [
            {"ServerAddress": "1.1.1.1", "AutoUpgrade": False, "AllowFallbackToUdp": True},
            {"ServerAddress": "1.0.0.1", "AutoUpgrade": True, "AllowFallbackToUdp": False},
            {"ServerAddress": "8.8.8.8", "AutoUpgrade": True, "AllowFallbackToUdp": True},
        ]

    def test_windows_10_missing_commands(self):
        with patch.object(self.manager, "execute", return_value="DOH_UNSUPPORTED") as execute:
            self.assertFalse(self.manager.enable())
            self.assertIsNotNone(self.manager.warning)
            self.assertFalse(self.manager.has_backup())
            self.assertEqual(execute.call_count, 1)
            self.assertIn("Get-Command", execute.call_args.args[0])
            self.assertTrue(self.manager.restore())
            self.assertEqual(execute.call_count, 1)

    def test_existing_backup_blocks_enable_even_without_doh(self):
        self.backup.write_text(json.dumps(self.snapshot))
        with patch.object(self.manager, "execute") as execute:
            with self.assertRaises(RuntimeError):
                self.manager.enable()
            execute.assert_not_called()
        self.assertTrue(self.backup.exists())

    def test_restore_keeps_backup_when_doh_unavailable(self):
        self.backup.write_text(json.dumps(self.snapshot))
        with patch.object(self.manager, "execute", return_value="DOH_UNSUPPORTED") as execute:
            with self.assertRaises(RuntimeError):
                self.manager.restore()
            self.assertEqual(execute.call_count, 1)
        self.assertTrue(self.backup.exists())

    def test_windows_11_enable_and_restore(self):
        with patch.object(self.manager, "execute", side_effect=[
            "DOH_SUPPORTED", json.dumps(self.snapshot), "",
            "DOH_SUPPORTED", "", "", "",
        ]) as execute:
            self.assertTrue(self.manager.enable())
            self.assertTrue(self.backup.exists())
            self.assertIsNone(self.manager.warning)
            self.assertTrue(self.manager.restore())
            args = [call.args[0] for call in execute.call_args_list]
            self.assertIn("-AutoUpgrade $false -AllowFallbackToUdp $true", args[4])
            self.assertIn("-AutoUpgrade $true -AllowFallbackToUdp $false", args[5])
            self.assertNotIn("8.8.8.8", "".join(args))
        self.assertFalse(self.backup.exists())

    def test_legacy_single_record(self):
        self.backup.write_text(json.dumps(self.snapshot[0]))
        with patch.object(self.manager, "execute", side_effect=["DOH_SUPPORTED", "", ""]):
            self.assertTrue(self.manager.restore())
        self.assertFalse(self.backup.exists())

    def test_invalid_backup_preserved(self):
        self.backup.write_text("not json")
        with patch.object(self.manager, "execute") as execute:
            with self.assertRaises(ValueError):
                self.manager.restore()
            execute.assert_not_called()
        self.assertTrue(self.backup.exists())

    def test_failed_capability_probe_not_mistaken_for_unsupported(self):
        with patch.object(self.manager, "execute", side_effect=RuntimeError("Access denied")):
            with self.assertRaises(RuntimeError):
                self.manager.enable()
        self.assertFalse(self.backup.exists())

    def test_unexpected_capability_result_not_ignored(self):
        with patch.object(self.manager, "execute", return_value="unexpected"):
            with self.assertRaises(RuntimeError):
                self.manager.enable()
        self.assertFalse(self.backup.exists())

    def test_missing_target_never_changes_dns(self):
        with patch.object(self.manager, "execute", side_effect=[
            "DOH_SUPPORTED", json.dumps(self.snapshot[:1])
        ]) as execute:
            with self.assertRaises(RuntimeError):
                self.manager.enable()
            self.assertEqual(execute.call_count, 2)
        self.assertFalse(self.backup.exists())

    def test_enable_failure_rolls_back(self):
        with patch.object(self.manager, "execute", side_effect=[
            "DOH_SUPPORTED", json.dumps(self.snapshot),
            RuntimeError("Set failed"), "DOH_SUPPORTED", "", "", "",
        ]) as execute:
            with self.assertRaisesRegex(RuntimeError, "Set failed"):
                self.manager.enable()
            self.assertEqual(execute.call_count, 7)
        self.assertFalse(self.backup.exists())

    def test_restore_failure_preserves_backup(self):
        self.backup.write_text(json.dumps(self.snapshot))
        with patch.object(self.manager, "execute", side_effect=[
            "DOH_SUPPORTED", RuntimeError("Set failed")
        ]):
            with self.assertRaises(RuntimeError):
                self.manager.restore()
        self.assertTrue(self.backup.exists())

    def test_powershell_uses_utf8(self):
        with patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), patch.object(
            subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "Команда не найдена")
        ) as run:
            with self.assertRaisesRegex(RuntimeError, "Команда не найдена"):
                self.manager.execute("Get-Command")
            self.assertEqual(run.call_args.kwargs["encoding"], "utf-8-sig")
            self.assertIn("[Console]::OutputEncoding", run.call_args.args[0][-1])

    def test_engine_starts_when_native_doh_unavailable(self):
        manager = self.engine.DnsEngineManager()
        with patch.object(manager.dns, "execute", return_value="DOH_UNSUPPORTED"), patch.object(
            self.engine.BaseEngineManager, "start", return_value=True
        ) as start:
            self.assertTrue(manager.start())
            start.assert_called_once()
            self.assertIsNotNone(manager.dns.warning)
            self.assertFalse(manager.dns.has_backup())

    def test_engine_does_not_start_on_real_doh_error(self):
        manager = self.engine.DnsEngineManager()
        with patch.object(manager.dns, "execute", side_effect=RuntimeError("Access denied")), patch.object(
            self.engine.BaseEngineManager, "start", return_value=True
        ) as start:
            self.assertFalse(manager.start())
            start.assert_not_called()
            self.assertIn("Access denied", manager.last_error)

    def test_foreign_driver_remains_untouched(self):
        manager = self.engine.EngineManager()
        with patch.object(self.engine.DriverInspector, "inspect", return_value={
            "status": "FOREIGN", "path": r"C:\Other\WinDivert64.sys"
        }), patch.object(manager, "driver_status", return_value={"returncode": 0}), patch.object(
            manager.dns, "enable"
        ) as enable, patch.object(self.engine.DnsRecoveryEngineManager, "start") as start, patch.object(
            subprocess, "run"
        ) as run:
            self.assertFalse(manager.start())
            start.assert_not_called()
            enable.assert_not_called()
            run.assert_not_called()
            self.assertIn("сторонний WinDivert", manager.last_error)

    def test_ui_reports_fallback_and_marks_error_as_logged(self):
        # Exercise the actual method without creating a Qt window.
        tree = ast.parse((SOURCE / "gui.py").read_text(encoding="utf-8-sig"))
        window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        method = next(n for n in window.body if isinstance(n, ast.FunctionDef) and n.name == "engine_operation_completed")
        module = ast.Module(body=[method], type_ignores=[])
        namespace = {}
        exec(compile(module, "gui_test", "exec"), namespace)
        callback = namespace["engine_operation_completed"]
        target = types.SimpleNamespace(write_log=Mock(), engine=types.SimpleNamespace(
            dns=types.SimpleNamespace(warning=self.dns.DOH_UNAVAILABLE)
        ))
        callback(target, "start", True, "")
        self.assertEqual(target.write_log.call_count, 2)
        target.write_log.assert_called_with(self.dns.DOH_UNAVAILABLE)
        callback(target, "start", False, "driver error")
        self.assertEqual(target._shown_engine_error, "driver error")

if __name__ == "__main__":
    unittest.main(verbosity=2)
