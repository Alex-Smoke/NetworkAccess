"""Offline initial scan, selection and process-cleanup regression tests."""
import ast
import importlib
import os
from pathlib import Path
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(os.environ.get("NETWORKACCESS_TEST_SOURCE", Path(__file__).resolve().parents[1] / "src")).resolve()


class ScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        paths = types.ModuleType("app_paths")
        paths.ROOT = cls.root
        for attribute, directory in (
            ("DATA_DIR", "data"),
            ("CONFIG_DIR", "configs"),
            ("LOG_DIR", "logs"),
            ("TEST_RESULTS_DIR", "test_results"),
            ("PROFILE_DIR", "profiles"),
        ):
            value = cls.root / directory
            value.mkdir()
            setattr(paths, attribute, value)
        cls.module_patch = patch.dict(sys.modules, {"app_paths": paths})
        cls.module_patch.start()
        cls.path_patch = patch.object(sys, "path", [str(SOURCE), *sys.path])
        cls.path_patch.start()
        if sys.platform != "win32":
            sys.modules["winreg"] = types.ModuleType("winreg")
        with patch("logging.basicConfig"), patch("logging.handlers.RotatingFileHandler"):
            cls.engine = importlib.import_module("engine_manager")
            cls.config = importlib.import_module("config_manager")
            cls.tester = importlib.import_module("profile_tester")
        cls.bootstrap = importlib.import_module("database_bootstrap")
        cls.selector = importlib.import_module("profile_selector").ProfileSelector()
        cls.memory = importlib.import_module("profile_memory").ProfileMemory()
        cls.scan = importlib.import_module("scan_state").ScanState()
        cls.catalog = importlib.import_module("profile_catalog")
        cls.bootstrap.initialize_profile_database()

    @classmethod
    def tearDownClass(cls):
        cls.path_patch.stop()
        cls.module_patch.stop()
        cls.temp.cleanup()

    def setUp(self):
        for f in (self.root / "profiles").glob("*.bat"):
            f.unlink()
        for f in (self.root / "data").glob("*.flag"):
            f.unlink()
        with closing(sqlite3.connect(self.root / "data/profile_memory.db")) as db, db:
            for table in ("profile_results", "profiles", "settings"):
                db.execute("DELETE FROM " + table)
        for name in ("A", "B", "C"):
            (self.root / "profiles" / (name + ".bat")).write_text("test " + name)
        self.catalog.synchronize()
        self.manager = self.engine.AnalysisEngineManager()

    def record(self, name, youtube="OK", discord="OK", latency=100):
        self.memory.save_result(name, "youtube", youtube, latency, "doh")
        self.memory.save_result(name, "discord", discord, latency, "doh")

    def complete_results(self):
        self.record("A", youtube="TIMEOUT", latency=10)
        self.record("B", latency=100)
        self.record("C", latency=50)

    def simulate_analysis(self, fill, code=0, idle_error=None, stderr=""):
        def tester(*args, **kwargs):
            if fill:
                fill()
            return subprocess.CompletedProcess(args, code, "", stderr)

        with patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), patch.object(
            subprocess, "run", side_effect=tester
        ), patch.object(
            self.tester, "ensure_idle", side_effect=idle_error
        ):
            return self.engine.AnalysisEngineManager.run_profile_analysis(self.manager)

    def test_partial_pool_not_published(self):
        self.scan.reset()
        self.record("A", youtube="TIMEOUT", latency=10)
        self.record("B", latency=100)
        self.assertEqual(self.selector.get_candidates(), [])
        self.assertIsNone(self.selector.select_best())
        self.assertFalse(self.scan.all_profiles_tested())
        self.assertTrue(self.scan.needs_scan())

    def test_old_pool_hidden_during_new_scan(self):
        self.complete_results()
        self.scan.mark_completed()
        self.assertEqual(self.selector.select_best()["name"], "C")
        self.scan.reset()
        self.assertEqual(self.selector.get_candidates(allow_unpublished=True), [])
        self.record("B")
        self.assertFalse(self.scan.all_profiles_tested())
        self.assertEqual(self.selector.get_candidates(), [])

    def test_complete_pool_sorted_and_filters_discord_only_profile(self):
        self.assertTrue(self.simulate_analysis(self.complete_results))
        self.assertTrue(self.scan.is_completed())
        self.assertFalse(self.scan.needs_scan())
        self.assertEqual([p["name"] for p in self.selector.get_candidates()], ["C", "B"])
        self.assertEqual(self.manager.resolve_profile(), "C")

    def test_successful_exit_without_all_results_rejected(self):
        self.assertFalse(self.simulate_analysis(lambda: self.record("B")))
        self.assertFalse(self.scan.is_completed())
        self.assertEqual(self.selector.get_candidates(), [])

    def test_no_full_profile_rejected(self):
        def fill():
            for name in ("A", "B", "C"):
                self.record(name, youtube="TIMEOUT")
        self.assertFalse(self.simulate_analysis(fill))
        self.assertFalse(self.scan.is_completed())
        self.assertIn("YouTube и Discord", self.manager.last_error)

    def test_failed_cleanup_prevents_publication(self):
        self.assertFalse(self.simulate_analysis(self.complete_results, idle_error=RuntimeError("leftover driver")))
        self.assertFalse(self.scan.is_completed())
        self.assertIsNone(self.selector.select_best())

    def test_process_failure_leaves_scan_unpublished(self):
        self.assertFalse(self.simulate_analysis(self.complete_results, code=1, stderr="other process"))
        self.assertFalse(self.scan.is_completed())
        self.assertIn("other process", self.manager.last_error)

    def test_cancelled_scan_never_published(self):
        def fill():
            self.complete_results()
            (self.root / "data/cancel_analysis.flag").touch()
        self.assertFalse(self.simulate_analysis(fill))
        self.assertFalse(self.scan.is_completed())

    def test_latest_error_replaces_earlier_success(self):
        self.scan.reset()
        self.complete_results()
        self.record("C", youtube="PROFILE_ERROR", discord="PROFILE_ERROR")
        self.assertFalse(self.scan.all_profiles_tested())
        self.assertTrue(self.scan.all_profiles_tested(allow_profile_errors=True))
        self.scan.mark_completed()
        self.assertEqual(self.selector.select_best()["name"], "B")

    def test_revision_change_invalidates_partial_scan(self):
        self.scan.reset()
        self.complete_results()
        (self.root / "profiles/C.bat").write_text("new revision")
        self.catalog.synchronize()
        self.assertFalse(self.scan.all_profiles_tested())

    def test_start_selects_best_only_after_finalization(self):
        def scan():
            self.assertTrue(self.simulate_analysis(self.complete_results))
            return True

        def start():
            self.assertTrue(self.scan.is_completed())
            self.assertEqual(self.manager.resolve_profile(), "C")
            self.assertEqual(len(self.selector.get_candidates()), 2)
            return True

        with patch.object(self.manager, "run_profile_analysis", side_effect=scan), patch.object(
            self.engine.RecoveryEngineManager, "start", side_effect=start
        ) as launch:
            self.assertTrue(self.manager.start())
            launch.assert_called_once()

    def test_start_never_launches_after_failed_scan(self):
        with patch.object(self.manager, "run_profile_analysis", return_value=False), patch.object(
            self.engine.RecoveryEngineManager, "start"
        ) as launch:
            self.assertFalse(self.manager.start())
            launch.assert_not_called()

    def test_empty_cached_pool_requires_analysis(self):
        self.assertTrue(self.simulate_analysis(self.complete_results))
        self.record("B", discord="FAIL")
        self.record("C", youtube="FAIL")
        self.assertFalse(self.scan.needs_scan())
        self.assertTrue(self.manager.analysis_required())

    def test_manual_valid_profile_still_respected(self):
        self.assertTrue(self.simulate_analysis(self.complete_results))
        self.config.ConfigManager().select_profile("B")
        self.assertEqual(self.manager.resolve_profile(), "B")


class CleanupTests(ScanTests):
    # Reuse setup but skip inherited scan tests (these are executed above).
    def test_discord_process_does_not_count_as_other_engine(self):
        with patch.object(self.tester, "run", return_value=subprocess.CompletedProcess(
            [], 0, '"Discord.exe","2000","Console","1","1 K"\n', ""
        )):
            self.tester.ensure_no_other_engine()

    def test_other_winws2_process_is_detected(self):
        with patch.object(self.tester, "run", return_value=subprocess.CompletedProcess(
            [], 0, '"winws2.exe","2000","Console","1","1 K"\n', ""
        )):
            with self.assertRaisesRegex(RuntimeError, "Another winws"):
                self.tester.ensure_no_other_engine()

    def test_wait_until_own_driver_unloads(self):
        p = Mock()
        p.poll.return_value = None
        own = ({"returncode": 0, "state": 4}, {"status": "OWN"})
        absent = ({"returncode": 1060, "state": 0}, {"status": "ABSENT"})
        with patch.object(self.tester, "ensure_no_other_engine"), patch.object(
            self.tester, "driver_snapshot", side_effect=[own, absent]
        ), patch.object(self.tester.time, "sleep"), patch.object(self.tester, "run") as run:
            self.tester.cleanup(p)
        p.terminate.assert_called_once()
        p.wait.assert_called_once()
        run.assert_not_called()

    def test_stop_only_own_driver(self):
        p = Mock()
        p.poll.return_value = 0
        own = ({"returncode": 0, "state": 4}, {"status": "OWN"})
        absent = ({"returncode": 1060, "state": 0}, {"status": "ABSENT"})
        with patch.object(self.tester, "ensure_no_other_engine"), patch.object(
            self.tester, "driver_snapshot", side_effect=[own] * 6 + [absent]
        ), patch.object(self.tester.time, "sleep"), patch.object(self.tester, "run") as run:
            self.tester.cleanup(p)
        run.assert_called_once_with(["sc.exe", "stop", "WinDivert"], 15)

    def test_foreign_driver_is_not_stopped(self):
        p = Mock()
        p.poll.return_value = 0
        foreign = ({"returncode": 0, "state": 4}, {"status": "FOREIGN"})
        with patch.object(self.tester, "ensure_no_other_engine"), patch.object(
            self.tester, "driver_snapshot", return_value=foreign
        ), patch.object(self.tester, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "ownership changed"):
                self.tester.cleanup(p)
        run.assert_not_called()


class GuiTests(unittest.TestCase):
    def methods(self):
        tree = ast.parse((SOURCE / "gui.py").read_text(encoding="utf-8-sig"))
        window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        names = {"operation_busy", "set_operation_controls", "start_diagnostics", "select_profile", "toggle_monitor"}
        methods = [n for n in window.body if isinstance(n, ast.FunctionDef) and n.name in names]
        namespace = {}
        exec(compile(ast.Module(body=methods, type_ignores=[]), "gui_test", "exec"), namespace)
        return namespace

    def test_controls_disabled_and_handlers_guarded(self):
        methods = self.methods()
        target = types.SimpleNamespace(
            _pending_action="start", worker=None,
            monitor=types.SimpleNamespace(auto_switch=types.SimpleNamespace(lock=threading.Lock()), start=Mock()),
            config=Mock(),
        )
        for name in ("power_button", "home_profile", "profile_box", "profile_select_button", "check_button", "details_button", "monitor_box"):
            setattr(target, name, Mock())
        target.operation_busy = lambda: methods["operation_busy"](target)
        self.assertTrue(target.operation_busy())
        methods["set_operation_controls"](target, True)
        for name in ("power_button", "home_profile", "profile_box", "profile_select_button", "check_button", "details_button", "monitor_box"):
            getattr(target, name).setEnabled.assert_called_once_with(False)
        methods["start_diagnostics"](target)
        methods["select_profile"](target)
        methods["toggle_monitor"](target, True)
        target.config.select_profile.assert_not_called()
        target.monitor.start.assert_not_called()
        target._pending_action = None
        self.assertFalse(target.operation_busy())
        methods["set_operation_controls"](target, False)
        target.power_button.setEnabled.assert_called_with(True)
        target.profile_box.setEnabled.assert_called_with(True)


if __name__ == "__main__":
    # Run shared-fixture cleanup tests without collecting the inherited scan tests twice.
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(ScanTests)
    suite.addTests(CleanupTests(name) for name in CleanupTests.__dict__ if name.startswith("test_"))
    suite.addTests(loader.loadTestsFromTestCase(GuiTests))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
