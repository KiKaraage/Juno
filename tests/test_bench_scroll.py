"""Pure helpers behind the scroll-cost harness."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from bench_scroll import band_values, choose_bands, clamp, percentile, summarize  # noqa: E402


class ScrollBenchTests(unittest.TestCase):
    def test_percentile_interpolates_and_handles_short_input(self):
        self.assertEqual(percentile([5], 0.95), 5)
        self.assertEqual(percentile([0, 10], 0.5), 5)
        self.assertEqual(percentile([0, 10, 20], 0.25), 5)

    def test_summarize_reports_ms_and_keeps_empty_honest(self):
        result = summarize([0.01, 0.02, 0.03, 0.04])
        self.assertEqual(result["n"], 4)
        self.assertEqual(result["p50_ms"], 25.0)
        self.assertEqual(result["p95_ms"], 38.5)
        self.assertAlmostEqual(result["mean_ms"], 25.0)
        self.assertEqual(summarize([]), {"n": 0})

    def test_clamp_covers_both_edges(self):
        self.assertEqual(clamp(-3, 0, 10), 0)
        self.assertEqual(clamp(14, 0, 10), 10)
        self.assertEqual(clamp(7, 0, 10), 7)

    def test_bands_center_on_the_list_and_end_of_range(self):
        bands = choose_bands(200, 600, 2000, 500)
        self.assertLess(bands["over_list"]["center"], bands["over_padding"]["center"])
        self.assertEqual(bands["over_padding"]["hi"], 1500.0)
        self.assertGreater(bands["over_list"]["lo"], 2.0)

    def test_bands_never_go_outside_the_scroll_range(self):
        for upper, page in ((0, 0), (100, 500), (900, 500)):
            for band in choose_bands(-50, 200, upper, page).values():
                maximum = max(0.0, upper - page)
                self.assertGreaterEqual(band["lo"], 0.0)
                self.assertLessEqual(band["hi"], maximum)
                self.assertLessEqual(band["lo"], band["hi"])

    def test_band_values_alternate_edges(self):
        band = {"lo": 10.0, "hi": 20.0}
        self.assertEqual(band_values(band, 5), [10.0, 20.0, 10.0, 20.0, 10.0])


if __name__ == "__main__":
    unittest.main()
