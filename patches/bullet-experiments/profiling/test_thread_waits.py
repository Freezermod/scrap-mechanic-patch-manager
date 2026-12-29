"""Unit and child-process checks for Linux thread accounting."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import Mock

from thread_waits import Task, capture, frame, read_stat, summarize, tick_window


class AccountingTests(unittest.TestCase):
    def test_stat_name(self):
        stat = Mock()
        stat.read_text.return_value = "1 (name\n) (test)) S " + " ".join(map(str, range(4, 53)))
        self.assertEqual(read_stat(stat), (22, "name\n) (test)", "S", 39))

    def test_migration_rename_and_tid_reuse(self):
        t1 = (10, 1)
        t2 = (20, 3)
        t3 = (20, 5)
        first = (0, 2, {
            t1: Task("worker", "R", 0, "", 10, 5, 1),
            t2: Task("worker", "S", 2, "futex", 40, 10, 3)})
        middle = (100, 2, {
            t1: Task("worker", "S", 2, "futex", 60, 35, 4),
            t2: Task("worker", "R", 1, "", 60, 20, 5)})
        last = (200, 4, {
            t1: Task("renamed", "S", 0, "futex", 120, 45, 5),
            t3: Task("other", "R", 0, "", 500, 50, 6)})
        data = dict(frames=[frame(first, middle), frame(middle, last)])
        result = summarize(data)
        self.assertEqual(result["cpu_ns"], 130)
        self.assertEqual(result["cpu_equivalents"], .65)
        self.assertEqual(result["missed_endpoints"], 2)
        thread, second = result["threads"]
        self.assertEqual(thread["name"], "renamed")
        self.assertEqual(thread["cpus_seen"], [0, 2])
        self.assertEqual(thread["sampled_states"], {"futex": 2})
        self.assertEqual(thread["asleep_est_ns"], 50)
        self.assertEqual(second["observed_ns"], 100)
        group = result["groups"][0]
        self.assertEqual(group["name"], "worker")
        self.assertEqual(group["count"], 2)
        self.assertEqual(group["cpu_ns"], 70)
        self.assertEqual(group["asleep_est_ns"], 90)
        clock = Mock()
        clock.read_text.return_value = "240 1000 2 3 1\n880 1640 4 5 200"
        self.assertEqual(summarize(data, tick_window(clock, (240, 880)))["cpu_ns"], 60)
        with self.assertRaises(ValueError):
            tick_window(clock, (880, 240))
        with self.assertRaises(ValueError):
            tick_window(clock, (240, 900))
        with self.assertRaises(ValueError):
            summarize(data, (10, 190))
        with self.assertRaises(ValueError):
            summarize(data, (0, 300))

    def test_idle_switches(self):
        first = Task("sleep", "S", 1, "", 20, 10, 0, "0-1", (2, 4, 3))
        last = Task("sleep", "S", 0, "", 20, 10, 0, "0-1", (5, 6, 4))
        sample = frame((0, 2, {(10, 1): first}), (10, 2, {(10, 1): last}))
        result = summarize(dict(frames=[sample]))
        self.assertEqual(result["cpu_ns"], 0)
        row = result["threads"][0]
        self.assertEqual(row["voluntary"], 3)
        self.assertEqual(row["involuntary"], 2)
        self.assertEqual(row["migrations"], 1)

    def test_unverified_queue_and_counter_delay(self):
        def measurement(cpu, rq):
            return (9, 1), Task("game", "R", 1, "", cpu, rq, 5)

        a = (10, 2, dict([measurement(0, 0)]))
        b = (110, 2, dict([measurement(80, 0)]))
        c = (210, 2, dict([measurement(140, 80)]))
        result = summarize(dict(frames=[frame(a, b)]))
        self.assertFalse(result["queue_observed"])
        self.assertIsNone(result["threads"][0]["asleep_est_ns"])
        result = summarize(dict(frames=[frame(b, c)]))
        self.assertEqual(result["threads"][0]["excess_ns"], 40)
        self.assertEqual(result["threads"][0]["asleep_est_ns"], 0)


@unittest.skipUnless(Path("/proc/self/schedstat").exists() and hasattr(os, "sched_setaffinity"),
                     "Requires Linux task accounting")
class SyntheticLoadTest(unittest.TestCase):
    def test_contention_and_sleep(self):
        # Two independent interpreters on one CPU force real scheduler contention.
        child = """
import os, threading, time
os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
sleeper = threading.Thread(target=time.sleep, args=(10,), daemon=True)
sleeper.start()
print(sleeper.native_id, flush=True)
while True:
    pass
"""
        processes = []
        try:
            for _ in range(2):
                processes.append(subprocess.Popen([sys.executable, "-B", "-c", child],
                                                  stdout=subprocess.PIPE, text=True))
            sleeper, _ = [int(p.stdout.readline()) for p in processes]
            pid = processes[0].pid
            data = capture(pid, .05, .8, threading.Event(), switches=True)
            summary = summarize(json.loads(json.dumps(data)))
            by_id = {t["tid"]: t for t in summary["threads"]}
            running = by_id[pid]
            asleep = by_id[sleeper]
            if not summary["queue_observed"]:
                self.skipTest("No run-queue accounting detected under contention")
            if "involuntary" in running:
                self.assertGreater(running["involuntary"], 0)
            self.assertGreater(running["cpu_pct"], 5.)
            self.assertGreater(running["queue_ns"], summary["wall_ns"] * .05)
            self.assertGreater(asleep["asleep_est_ns"], summary["wall_ns"] * .90)
            self.assertLess(asleep["cpu_pct"], 5.)
            self.assertEqual(len(running["cpus_seen"]), 1)
            self.assertEqual(running["allowed_seen"], [str(running["cpus_seen"][0])])
            self.assertEqual(summary["missed_endpoints"], 0)
        finally:
            for p in processes:
                p.terminate()
                p.wait()
                p.stdout.close()


if __name__ == "__main__":
    unittest.main()
