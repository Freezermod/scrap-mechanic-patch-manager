"""Installer migration and trace format checks. Run from this directory."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bullet_experiments as runtime
import analyze_trace as trace


class Profiles(unittest.TestCase):
    def test_upgrade_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            release = game / "Release"
            modules = release / "DLLModules"
            modules.mkdir(parents=True)
            (release / "ScrapMechanic.exe").touch()
            loader = release / "vcruntime140_1.dll"
            loader.write_bytes(b"loader")
            mode = release / "BulletExperiments.mode"
            mode.write_text("combined\n")
            old = modules / runtime.MODULE
            old.write_bytes(b"previous")
            known = runtime.digest(old)
            (game / ".bullet-experiments.json").write_text(json.dumps([known]))
            payload = game / "new.dll"
            payload.write_bytes(b"current")
            with patch.object(runtime, "supported", return_value=True), patch.multiple(
                runtime, PAYLOAD=payload, LOADER_HASH=runtime.digest(loader),
                PREVIOUS_RUNTIMES={known: "0.2.0"}
            ):
                self.assertEqual(runtime.configure(game, "status")["runtime_version"], "0.2.0")
                runtime.configure(game, "profile", "combined")
                with self.assertRaises(ValueError):
                    runtime.configure(game, "profile", "performance")
                with patch.object(runtime, "PREVIOUS_RUNTIMES", {known: "0.3.0"}):
                    runtime.configure(game, "profile", "performance")
                    for profile in set(runtime.PROFILES) - set(runtime.V3_PROFILES):
                        with self.assertRaises(ValueError):
                            runtime.configure(game, "profile", profile)
                for version, allowed in (("0.4.0", runtime.V4_PROFILES), ("0.5.0", runtime.V5_PROFILES),
                                         ("0.6.0", runtime.V6_PROFILES), ("0.7.0", runtime.V7_PROFILES)):
                    with patch.object(runtime, "PREVIOUS_RUNTIMES", {known: version}):
                        for profile in set(runtime.PROFILES) - set(allowed):
                            with self.assertRaises(ValueError):
                                runtime.configure(game, "profile", profile)
                        runtime.configure(game, "profile", "performance")
                with patch.object(runtime, "PREVIOUS_RUNTIMES", {known: "0.8.0"}):
                    self.assertEqual(runtime.configure(game, "status")["runtime_version"], "0.8.0")
                    runtime.configure(game, "profile", "auto")
                with patch.object(runtime, "PREVIOUS_RUNTIMES", {known: "0.9.0"}):
                    self.assertEqual(runtime.configure(game, "status")["runtime_version"], "0.9.0")
                    runtime.configure(game, "profile", "parallel")
                    runtime.configure(game, "profile", "auto")
                with patch.object(runtime, "PREVIOUS_RUNTIMES", {known: "0.10.0"}):
                    self.assertEqual(runtime.configure(game, "status")["runtime_version"], "0.10.0")
                    for key in ("native", "dynamic", "parallel4", "parallel6", "parallel8"):
                        with self.assertRaises(ValueError):
                            runtime.configure(game, "profile", key)
                    runtime.configure(game, "profile", "auto")
                    with patch.object(runtime, "PAYLOAD", old):
                        self.assertEqual(runtime.configure(game, "status")["runtime_version"], "0.10.0")
                        with self.assertRaisesRegex(ValueError, "outdated"):
                            runtime.configure(game, "enable")
                    self.assertEqual(mode.read_text(), "auto\n")
                for version in ("0.11.0", "0.12.0"):
                    with self.subTest(version=version), patch.object(runtime, "PREVIOUS_RUNTIMES", {known: version}):
                        for key in runtime.PROFILES:
                            self.assertEqual(runtime.configure(game, "profile", key)["profile"], key)
                        runtime.configure(game, "profile", "auto")
                self.assertEqual(runtime.configure(game, "enable")["profile"], "auto")
                with self.assertRaises(ValueError):
                    runtime.configure(game, "profile", "balanced")
                for key in runtime.PROFILES:
                    runtime.configure(game, "profile", key)
                    self.assertEqual(mode.read_text(), key + "\n")
                    self.assertEqual(runtime.configure(game, "status")["profile"], key)
                self.assertFalse(runtime.configure(game, "disable")["enabled"])
                self.assertFalse(old.exists() or mode.exists())
                self.assertEqual(runtime.configure(game, "enable")["profile"], "parallel")
                self.assertEqual(mode.read_text(), "parallel\n")

    def test_simple_eight_trace(self):
        header = trace.HEADER.pack(1, trace.RECORD.size, 1, 0, 1, 15, 10000000)
        record = trace.RECORD.pack(1, 2, 180, 500, 219, 1440, 1440, 1440, 256, 0.25)
        detail = trace.DETAIL.pack(10, 20, 10, 0, *([3]*210))
        raw = header + record + trace.COUNTERS.pack(0, 1439, 0) + detail * trace.LIMIT
        with redirect_stdout(io.StringIO()) as out:
            trace.analyze(raw, 180)
        self.assertIn("(1440, 1440, 256, 0): 1", out.getvalue())
        self.assertIn("Median final residual 0.25", out.getvalue())
        self.assertIn("Pass 210", out.getvalue())
        self.assertNotIn("Pass 220", out.getvalue())

    def test_worker_pool_trace(self):
        record = trace.RECORD.pack(1, 2, 180, 500, 219, 340, 340, 340, 256, 0.25)
        detail = trace.DETAIL.pack(10, 20, 10, 0, *([3]*210))
        for profile in range(20, 25):
            with self.subTest(profile=profile):
                header = trace.HEADER.pack(1, trace.RECORD.size, 1, 0, 1, profile, 10000000)
                skipped = 0 if profile == 20 else 10
                stats = trace.CONTACT_STATS.pack(500, skipped, 1500)
                raw = (header + record + trace.COUNTERS.pack(0, 339, 0)
                       + detail * trace.LIMIT + stats * trace.LIMIT)
                with redirect_stdout(io.StringIO()) as out:
                    trace.analyze(raw, 180)
                self.assertIn(f"Skipped {skipped}/500 friction indices", out.getvalue())
                self.assertIn("Joined 1500 helper tasks", out.getvalue())

    def test_residual_sign_and_truncation(self):
        header = trace.HEADER.pack(1, trace.RECORD.size, 1, 180, 1, 8, 10000000)
        record = trace.RECORD.pack(1, 2, 277, 100, 3, 210, 180, 3, 256, 1)
        detail = trace.DETAIL.pack(10, 20, 10, 0, 3, -0.0, 1, *([0]*207))
        raw = header + record + trace.COUNTERS.pack(1, 0, 0) + detail * trace.LIMIT
        with self.assertRaises(ValueError):
            trace.analyze(raw[:-1], 277)
        with redirect_stdout(io.StringIO()) as out:
            trace.analyze(raw, 277)
        self.assertIn("(180, 3, 256, 1): 1", out.getvalue())
        self.assertIn("median residual 3", out.getvalue())
        stats = trace.CONTACT_STATS.pack(200, 50, 5) * trace.LIMIT
        with redirect_stdout(io.StringIO()) as out:
            trace.analyze(raw + stats, 277)
        self.assertIn("50/200", out.getvalue())
        with self.assertRaises(ValueError):
            trace.analyze(raw + trace.CONTACT_STATS.pack(100, 101, 1) * trace.LIMIT, 277)


if __name__ == "__main__":
    unittest.main()
