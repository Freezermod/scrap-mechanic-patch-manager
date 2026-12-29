"""Run with python -m unittest test_train from this directory."""

import unittest

import analyze_train as train


def touching():
    return [
        f"[Lua] TOUCHPOSE {t} {b} 0 1 2 0 0 0 1 4 0 1"
        for t in train.TOUCH_TICKS for b in (646, 1300)
    ]


def wheels(tick, y):
    return {wheel: (x, y, 0.9) for pair in train.AXLES
            for wheel, x in zip(pair, train.RAILS_X)}


class Chassis(unittest.TestCase):
    def test_additional_pose_and_recovery(self):
        lines = touching() + ["TOUCHPOSE 300 646 0 -4 6 -1 0 0 0 0 2 -3",
                              "TOUCHPOSE 300 1300 0 1 2 0 0 0 1 0 0 0"]
        report = train.analyze(lines)
        car = report["chassis"][646]
        self.assertEqual(car["first_inverted_tick"], 300)
        self.assertEqual(car["inverted_samples"], 1)
        self.assertEqual(car["max_tilt_deg"], 180)
        self.assertEqual(car["z_range_m"], 4)
        self.assertEqual(car["max_abs_dy_m"], 5)
        self.assertEqual(car["max_abs_vz_m_s"], 3)
        self.assertEqual(car["max_abs_local_vy_m_s"], 2)
        self.assertIsNone(report["chassis"][1300]["first_inverted_tick"])
        self.assertNotIn("axles", report)

    def test_basepose_velocity_precedes_quaternion(self):
        # Yaw by -90 degrees. World X is now lateral, Y longitudinal.
        report = train.analyze(
            f"BASEPOSE {tick} {body} 0 0 0 3 12 0 0 0 -0.707107 0.707107"
            for tick in train.BASE_TICKS for body in (2067, 2059)
        )
        car = report["chassis"][2067]
        self.assertAlmostEqual(car["max_abs_local_vy_m_s"], 3)
        self.assertEqual(car["max_tilt_deg"], 0)

    def test_invalid_input(self):
        logs = touching()
        for lines in ([], logs[1:], logs[2:], logs + logs, logs + ["TOUCHPOSE 1"],
                      logs[:-1] + ["TOUCHPOSE 1240 1300 1 0 nan 0 0 0 1 4 0 0"],
                      logs[:-1] + ["TOUCHPOSE 1240 1300 1 0 2 0 0 0 0 4 0 0"]):
            with self.assertRaises(ValueError):
                train.analyze(lines)


class StraightTrack(unittest.TestCase):
    def test_wheel_summary(self):
        logs = [f"TGVTRACK {t} {t/10} -1 0 1.11 1.12 0.005 0.003 0 0"
                for t in range(500, 881, 5)]
        logs[3] = "TGVTRACK 515 51.5 -1 0 1.11 1.12 0.135 0.025 2 0"
        run = train.analyze(logs)
        self.assertEqual(run["travel_m"], 38)
        self.assertEqual(run["samples"], 77)
        self.assertEqual(run["max_offset_mm"], 135)
        self.assertEqual(run["first_outside_tick"], 515)
        self.assertEqual(run["outside_wheel_samples"], 2)
        self.assertAlmostEqual(run["rms_offset_mm"], ((76*9+625) / 77)**0.5)
        for bad in (logs[1:], logs + logs, logs + touching(), logs + ["TGVTRACK 900"],
                    logs + ["TGVTRACK 900 75 -1 0 1 1 nan 0 0 0"]):
            with self.assertRaises(ValueError):
                train.analyze(bad)


class Bridge(unittest.TestCase):
    def test_observed_axle(self):
        frame = wheels(3540, 18)
        frame[1369] = (-187.46555, 18.42362, 0.83805)
        frame[1129] = (-188.95370, 18.23252, 0.84608)
        lines = [f"RAILWHEEL 3540 {w} {x} {y} {z}" for w, (x, y, z) in frame.items()]
        axles = train.analyze(lines)["axles"]
        affected = [row for row in axles if row["one_or_both_clear"]]
        self.assertEqual(len(affected), 1)
        self.assertEqual(affected[0]["wheels"], (1369, 1129))
        self.assertEqual(affected[0]["first_both_tick"], 3540)
        self.assertEqual([round(g, 2) for g in affected[0]["first_gaps_mm"]], [43.77, 31.92])
        with self.assertRaises(ValueError):
            train.analyze(lines[:-1])

    def test_straight_only_and_strict_clearance(self):
        frames = {t: wheels(t, y) for t, y in [(20, 0), (40, 1), (60, 2), (80, 128)]}
        first, second = train.AXLES[0]
        frames[40][first] = (-187.375, 1, 0.9)  # tread edge touches the rail
        frames[40][second] = (-188.875, 1, 0.9)
        frames[60][first] = (-187.376, 2, 0.9)
        row = train.bridge(frames)[0]
        self.assertEqual(row["bridge_samples"], 2)
        self.assertEqual(row["one_or_both_clear"], 1)
        self.assertEqual(row["both_clear"], 0)
        self.assertIsNone(row["first_both_tick"])

    def test_skew_can_leave_overlap_despite_offset_centers(self):
        frame = wheels(3520, 12)
        frame[1369] = (-187.30038, 12.92691, 0.84588)
        frame[1129] = (-188.79501, 12.68463, 0.85507)
        rows = train.bridge({3520: frame})
        row = next(r for r in rows if r["wheels"] == (1369, 1129))
        self.assertAlmostEqual(row["max_offset_mm"], 175.38)
        self.assertAlmostEqual(row["max_skew_deg"], 9.21, places=2)
        self.assertEqual(row["both_centers_outside"], 1)
        self.assertEqual(row["one_or_both_clear"], 0)


if __name__ == "__main__":
    unittest.main()
