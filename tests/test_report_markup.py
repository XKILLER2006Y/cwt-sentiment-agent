"""Report presentation contracts.

The report is the deliverable a reviewer actually opens, so its presentational
guarantees are tested like any other behaviour: one offline file, both themes
defined, charts themeable through `currentColor`, signed values drawn with the
right sign, and the evidence table not silently collapsing to one source.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from hengagent import charts
from hengagent.config import load_config
from hengagent.models import Post
from hengagent.report import _evidence_table, render_report
from hengagent.report_assets import CSS, SORT_JS, THEME_JS


class TestStylesheet(unittest.TestCase):
    def test_both_themes_are_defined(self):
        self.assertIn("@media (prefers-color-scheme:dark)", CSS)
        self.assertIn(':root[data-theme="dark"]', CSS)
        # light is the default; the media query must yield to an explicit choice
        self.assertIn(':root:not([data-theme="light"])', CSS)
        self.assertIn("--hairline", CSS)

    def test_print_theme_forces_light_tokens(self):
        self.assertIn("@media print", CSS)
        print_block = CSS[CSS.index("@media print") :]
        self.assertIn("--bg:#fff", print_block)

    def test_reduced_motion_is_respected(self):
        self.assertIn("prefers-reduced-motion", CSS)

    def test_visible_focus_is_defined(self):
        self.assertIn(":focus-visible", CSS)

    def test_no_remote_assets(self):
        """Single offline file: no CDN, no webfont, no external stylesheet."""
        blob = CSS + SORT_JS + THEME_JS
        self.assertNotIn("@import", blob)
        self.assertNotIn("fonts.googleapis", blob)
        self.assertNotIn("<link", blob)

    def test_sort_is_keyboard_reachable(self):
        # buttons, not click-only divs, so the sort controls are focusable
        self.assertIn("aria-pressed", CSS)
        self.assertIn("document.addEventListener(\"click\"", SORT_JS)


class TestChartsAreThemable(unittest.TestCase):
    def test_no_hardcoded_colours(self):
        samples = [
            charts.sparkline([1.0, 2.0, 1.5, 3.0]),
            charts.equity_curve([0.01, -0.004, 0.006]),
            charts.scatter([0.01, -0.02, 0.003, 0.004], [0.008, -0.01, 0.002, 0.0]),
            charts.price_with_levels([1.0, 2.0, 1.5], 1.1, 2.2),
        ]
        for svg in samples:
            self.assertIsNone(
                re.search(r"#[0-9a-fA-F]{3,6}", svg),
                f"chart bakes in a colour: {svg[:80]}",
            )
            self.assertIn("currentColor", svg)

    def test_scatter_labels_both_axes(self):
        svg = charts.scatter([0.01, -0.02, 0.003, 0.004], [0.008, -0.01, 0.002, 0.0])
        self.assertIn("predicted next-bar return", svg)
        self.assertIn("realised", svg)
        # at least two y tick labels on top of the x tick labels
        self.assertGreaterEqual(svg.count("%</text>"), 6)

    def test_equity_curve_labels_are_round_numbers(self):
        svg = charts.equity_curve([0.0012, -0.0004, 0.0021, 0.0007, 0.0033])
        labels = re.findall(r">(-?[\d,]+)</text>", svg)
        self.assertTrue(labels)
        for label in labels:
            self.assertTrue(
                label.lstrip("-").replace(",", "").endswith(("0", "5", "00", "50", "500")),
                f"axis label is not a round step: {label}",
            )

    def test_negative_weight_draws_left_of_centre(self):
        svg = charts.horizontal_weights(
            [{"feature": "sent_mean", "weight": 0.0034}, {"feature": "ret_1", "weight": -0.0009}]
        )
        negative = re.search(r'left:([\d.]+)%;width:([\d.]+)%[^>]*></i></span>\s*'
                             r'<span class="imp-n">-', svg)
        self.assertIsNotNone(negative, "negative weight row not found")
        self.assertLess(float(negative.group(1)), 50.0)


class TestCoverageHonesty(unittest.TestCase):
    """Two sources 'present' and two sources 'carrying signal' are different claims."""

    def _panel(self, counts: dict[str, int]) -> str:
        from hengagent.report import _coverage_panel

        items = [{"sources": counts}]
        return _coverage_panel(
            "HKEX", items, {"HKEX": ["lihkg", "telegram"]},
            {"lihkg": "LIHKG", "telegram": "Telegram"},
        )

    def test_a_thin_second_source_is_flagged_not_ticks(self):
        panel = self._panel({"lihkg": 5, "telegram": 286})
        self.assertIn("thin", panel)
        self.assertIn("LIHKG 5", panel)
        self.assertNotIn("✓ 2 social sources present", panel)

    def test_healthy_coverage_gets_the_plain_tick(self):
        panel = self._panel({"lihkg": 300, "telegram": 286})
        self.assertIn("✓ 2 social sources present", panel)
        self.assertNotIn("thin", panel)

    def test_the_threshold_is_below_a_signal_worth_of_posts(self):
        from hengagent.report import THIN_SOURCE_POSTS

        self.assertGreaterEqual(THIN_SOURCE_POSTS, 10)
        self.assertLessEqual(THIN_SOURCE_POSTS, 100)


class TestEvidenceBalance(unittest.TestCase):
    def _post(self, source: str, index: int, likes: int) -> Post:
        from datetime import datetime, timezone

        return Post(
            source=source,
            post_id=f"{source}-{index}",
            asset="0700.HK",
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            text="Tencent breakout on volume",
            likes=likes,
            views=likes * 10,
            followers=likes * 100,
            score=0.5,
            label="positive",
        )

    def test_no_single_source_takes_every_row(self):
        posts = [self._post("telegram", i, 1000 - i) for i in range(9)]
        posts += [self._post("lihkg", i, 10) for i in range(3)]
        table = _evidence_table(posts, limit=8)
        body_rows = table.count("<tr>") - 1  # minus the header row
        self.assertEqual(body_rows, 8)
        self.assertIn("lihkg", table)
        self.assertIn("telegram", table)

    def test_zero_engagement_shows_a_dash(self):
        post = self._post("lihkg", 1, 0)
        post.views = 0
        table = _evidence_table([post], limit=1)
        self.assertIn("—", table)


class TestReportMarkup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(ROOT)
        cls.markup = render_report(
            config=cls.config,
            posts=[],
            news=[],
            latest=[],
            metrics={"methods": {}, "predictions": []},
            mode="live",
            window="2026-12-01 00:00 → 2026-12-11 00:00 UTC",
        )

    def test_theme_control_present(self):
        self.assertIn('id="theme-toggle"', self.markup)
        self.assertIn("Switch to dark theme", self.markup)

    def test_six_anchored_sections(self):
        for anchor in ("coverage", "ranked", "signals", "validation", "evidence", "method"):
            self.assertIn(f'id="{anchor}"', self.markup)

    def test_theme_script_present(self):
        self.assertIn("cwt-theme", self.markup)

    def test_tables_get_a_scroll_container(self):
        self.assertGreaterEqual(self.markup.count('class="tbl-wrap"'), 3)

    def test_viewport_and_colour_scheme_declared(self):
        self.assertIn('name="viewport"', self.markup)
        self.assertIn('name="color-scheme" content="light dark"', self.markup)

    def test_empty_run_still_renders(self):
        self.assertIn("<!DOCTYPE html>", self.markup)
        self.assertNotIn("{CSS}", self.markup)
        self.assertNotIn("None", self.markup.split("<body>")[1][:2000])


if __name__ == "__main__":
    unittest.main()
