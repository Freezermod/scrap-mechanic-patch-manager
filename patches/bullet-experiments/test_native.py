import unittest

from analyze_native import analyze, RECORD


class NativeCheckTests(unittest.TestCase):
    def test_out_of_order_and_signed_zero(self):
        raw = (RECORD.pack(33, 4, 209, 210, 0, 0, 0, 9, 0, 9) +
               RECORD.pack(1, 2, 549, 550, 0, 0, 0, 0, 0, 0))
        rows, widths, totals = analyze(raw)
        self.assertEqual(rows[0][0], 1)
        self.assertEqual(widths, {2: 1, 4: 1})
        self.assertEqual(totals["passes"], 758)
        self.assertEqual(totals["signed_zero"], 9)
        self.assertEqual(totals["friction"], 9)

    def test_missing_or_invalid_records(self):
        record = RECORD.pack(1, 4, 549, 550, 0, 0, 0, 0, 0, 0)
        for raw in (b"", record[:-1], record*2,
                    RECORD.pack(1, 1, 3, 210, 0, 0, 0, 0, 0, 0),
                    RECORD.pack(1, 3, 2, 210, 0, 0, 0, 0, 0, 1)):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                analyze(raw)
