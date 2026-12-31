"""Local-only budget checks. The Linux smoke runs a disposable synthetic worker."""
from datetime import datetime, UTC
from pathlib import Path
import sys
import tempfile
import unittest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

import run  # noqa: E402
from app.config import AddonConfig  # noqa: E402
from app.resources import DEFAULTS, validate_resources  # noqa: E402
from app.store import MvpStore  # noqa: E402
from app.supervisor_client import SupervisorHaClient  # noqa: E402


class LimitsTests(unittest.TestCase):
    def test_budget_and_independent_choices_survive_restart(self):
        for bad in ({"cpu_pct": 0}, {"cpu_pct": True}, {"gpu_pct": 101}, {"ram_mib": -1}, {"extra": 1}):
            with self.assertRaises(ValueError):
                validate_resources({**DEFAULTS, **bad})
        with tempfile.TemporaryDirectory() as tmp:
            def session(mode):
                return run.AddonState(mode=mode, store=MvpStore(Path(tmp) / "db"), config=AddonConfig())

            state = session("demo")
            policy = dict(cpu_pct=40, ram_mib=192, gpu_pct=25)
            saved = state.update_settings({"resources": policy, "revision": 0})
            self.assertEqual(saved["resource_capacity"]["gpu_effective_pct"], 0)
            choices = {"grid": "weekly", "pv": "adaptive", "home": "auto", "anomaly": "auto"}
            state.update_settings({"learning": choices, "revision": 1})
            restarted = session("demo").get_settings_payload()
            self.assertEqual(restarted["resources"], policy)
            self.assertEqual(restarted["learning"], choices)
            self.assertIsNone(session("supervisor").get_settings_payload()["resources"])
            self.assertIsNone(state.update_settings({"resources": None, "revision": 2})["resources"])

    def test_price_queries_are_hourly_means_only(self):
        source = SupervisorHaClient(token="fixture")
        sent = []

        def reply(commands):
            sent.extend(commands)
            return [{"sensor.quote": [{"start": 3600000, "end": 3603600, "mean": 0.58}]}]

        source.ws_call_batch = reply
        rows = source.get_hourly_prices(["sensor.quote"], datetime(2026, 1, 1, tzinfo=UTC),
                                        datetime(2026, 1, 2, tzinfo=UTC))
        self.assertEqual(sent[0][1]["types"], ["mean"])
        self.assertEqual(sent[0][1]["period"], "hour")
        self.assertEqual(rows["sensor.quote"][0]["mean"], 0.58)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux HAOS worker")
    def test_linux_worker_and_isolated_parent(self):
        import resource

        before = resource.getrlimit(resource.RLIMIT_AS)
        with tempfile.TemporaryDirectory() as tmp:
            state = run.AddonState(mode="demo", store=MvpStore(Path(tmp) / "db"), config=AddonConfig())
            limits = dict(cpu_pct=35, ram_mib=192, gpu_pct=10)
            state.update_settings({"resources": limits, "revision": 0})
            result = state.refresh()
            self.assertTrue(result["is_demo"])
            observed = result["worker"]
            self.assertEqual(observed["limits"], limits)
            self.assertEqual(observed["gpu_effective_pct"], 0)
            self.assertLessEqual(observed["ram_limit_mib"], limits["ram_mib"])
            self.assertLessEqual(observed["peak_rss_mib"], limits["ram_mib"])
            self.assertGreater(observed["wait_ms"], 0)
            self.assertLess(observed["cpu_avg_pct"], limits["cpu_pct"] + 5)
            self.assertEqual(resource.getrlimit(resource.RLIMIT_AS), before)
            self.assertFalse(result["autonomy"]["control_enabled"])
            self.assertIn("grid", result["learning"]["analyses"])


if __name__ == "__main__":
    unittest.main()
