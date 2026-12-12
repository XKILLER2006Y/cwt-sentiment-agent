"""Regressions for the audit findings: sentiment sign, attribution boundaries,
flat bars, Wilder RSI and the price baseline.

Each test here failed (or would have failed) on the code before the fix, so the
suite cannot drift back to the old behaviour without going red.
"""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from hengagent.cli import _verify
from hengagent.config import load_config
from hengagent.features import build_features
from hengagent.models import Asset, Bar
from hengagent.normalize import AliasIndex, normalize_telegram
from hengagent.pipeline import _price_metrics
from hengagent.sentiment import lexicon_score
from hengagent.technical import rsi_at

T0 = datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc)


class TestCantoneseNegation(unittest.TestCase):
    def test_negated_cantonese_verbs_score_negative(self):
        for text in ("唔會升", "唔好買", "唔升"):
            with self.subTest(text=text):
                self.assertLess(lexicon_score(text).score, 0.0, text)

    def test_discourse_markers_do_not_flip_the_next_term(self):
        # 不過 is "however", 無啦啦 is "for no reason", 不斷 is "continuously":
        # none of them negates the bearish term that follows.
        for text in ("不過唔知幾時跌", "無啦啦暴跌", "不斷下跌"):
            with self.subTest(text=text):
                self.assertLess(lexicon_score(text).score, 0.0, text)

    def test_negated_bearish_term_flips_positive(self):
        self.assertGreater(lexicon_score("唔係弱").score, 0.0)

    def test_plain_positive_stays_positive(self):
        self.assertGreater(lexicon_score("今日大升").score, 0.0)


class TestAttributionBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(ROOT)
        cls.index = AliasIndex(cls.config.assets)

    def test_quantities_are_not_tickers(self):
        for text in ("村屋700呎天台", "呢個單位實用面積700呎", "1299年嘅歷史", "3690元年"):
            with self.subTest(text=text):
                self.assertEqual(self.index.match(text), [])

    def test_real_ticker_forms_still_match(self):
        self.assertEqual([asset.symbol for asset in self.index.match("$700 entry")], ["0700.HK"])
        self.assertIn("0700.HK", [asset.symbol for asset in self.index.match("0700 咩價")])
        self.assertIn("9988.HK", [asset.symbol for asset in self.index.match("9988點睇")])

    def test_sibling_companies_are_not_the_parent(self):
        for text, wrong in (
            ("삼성SDI 배터리 수주", "005930.KS"),
            ("카카오뱅크 실적 발표", "035720.KS"),
            ("네이버웹툰 상장 추진", "035420.KS"),
        ):
            with self.subTest(text=text):
                self.assertNotIn(wrong, [asset.symbol for asset in self.index.match(text)])

    def test_full_entity_names_still_match(self):
        self.assertIn("005930.KS", [asset.symbol for asset in self.index.match("삼성전자 실적")])
        self.assertIn("035720.KS", [asset.symbol for asset in self.index.match("카카오 좋다")])

    def test_telegram_keyword_boundary(self):
        rows = [{"text": "카카오뱅크 실적 발표", "date": "2026-12-10T01:00:00+00:00", "id": "1"}]
        self.assertEqual(normalize_telegram(rows, self.config, self.index), [])
        rows = [{"text": "카카오 좋다", "date": "2026-12-10T01:00:00+00:00", "id": "2"}]
        self.assertEqual([post.asset for post in normalize_telegram(rows, self.config, self.index)], ["035720.KS"])


class TestFlatBars(unittest.TestCase):
    def test_a_bar_that_closes_where_it_opened_has_no_direction(self):
        asset = Asset("0700.HK", "Tencent Holdings", "HKEX", ("tencent",))
        closes = [100.0, 100.0, 101.0, 101.0]
        bars = [
            Bar("0700.HK", T0 + timedelta(hours=index), close, close, close, close, 1000.0)
            for index, close in enumerate(closes)
        ]
        rows = build_features([asset], [], [], bars, bar_minutes=60)
        self.assertIsNone(rows[0].target_dir, "a 0.0 return is not a down move")
        self.assertEqual(rows[1].target_dir, 1)
        self.assertIsNone(rows[-1].target_ret)


class TestWilderRsi(unittest.TestCase):
    def test_matches_wilder_smoothing_not_a_simple_mean(self):
        # 14 alternating changes seed the average, then 14 gains with no losses.
        # Wilder's recursion decays the seed loss to ~0.177; a simple mean over
        # the last 14 changes would see no losses at all and print 100.
        closes = [100.0]
        for _ in range(7):
            closes.append(closes[-1] + 2.0)
            closes.append(closes[-1] - 1.0)
        for _ in range(14):
            closes.append(closes[-1] + 1.0)
        bars = [Bar("X", T0 + timedelta(hours=index), close, close, close, close, 1.0)
                for index, close in enumerate(closes)]
        value = rsi_at(bars, len(bars) - 1)
        self.assertGreater(value, 84.0)
        self.assertLess(value, 86.0)


class TestPriceBaseline(unittest.TestCase):
    def test_persistence_baseline_is_reported(self):
        predictions = [
            {"close": 100.0, "ridge_ret": 0.0, "y_ret": 0.01},
            {"close": 50.0, "ridge_ret": 0.0, "y_ret": -0.02},
        ]
        metrics = _price_metrics(predictions)
        self.assertIn("mape_naive", metrics)
        self.assertAlmostEqual(metrics["mape"], metrics["mape_naive"], places=6)


class TestVerifySidecar(unittest.TestCase):
    def test_missing_digest_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "report.html"
            target.write_text("<html></html>", encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = _verify(str(target))
        self.assertEqual(code, 1)
        self.assertIn("MISSING", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
