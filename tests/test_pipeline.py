"""Deterministic test suite for the HengSeng sentiment agent."""

from __future__ import annotations

import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from hengagent.cli import main as cli_main
from hengagent.config import load_config
from hengagent.features import build_features
from hengagent.ingest import prices, synthetic
from hengagent.model import Ridge, spearman
from hengagent.models import Post
from hengagent.normalize import AliasIndex, dedupe_news, dedupe_posts, normalize_exa, normalize_lihkg, normalize_naver
from hengagent.pipeline import run_pipeline
from hengagent.sentiment import LexiconScorer, lexicon_score, score_news, score_posts
from hengagent.util import parse_dt, read_json
from hengagent.validation import walk_forward
from hengagent import watermark

UTC = timezone.utc


def _scored_bundle(config, days: int):
    data = synthetic.generate(config.assets, seed=config.seed, days=days)
    index = AliasIndex(config.assets)
    posts = normalize_lihkg(data.lihkg, index) + normalize_naver(data.naver, config, index)
    news = normalize_exa(data.exa, config, index)
    posts = dedupe_posts(posts)
    news = dedupe_news(news)
    scorer = LexiconScorer()
    score_posts(posts, scorer)
    score_news(news, scorer)
    return posts, news, data.bars


class TestTimeParsing(unittest.TestCase):
    def test_iso_z(self):
        self.assertEqual(parse_dt("2026-01-05T09:30:00Z"), datetime(2026, 1, 5, 9, 30, tzinfo=UTC))

    def test_offset(self):
        parsed = parse_dt("2026-01-05T17:30:00+08:00")
        self.assertEqual(parsed, datetime(2026, 1, 5, 9, 30, tzinfo=UTC))

    def test_naive_is_utc(self):
        self.assertEqual(parse_dt("2026-01-05 09:30:00"), datetime(2026, 1, 5, 9, 30, tzinfo=UTC))

    def test_epoch(self):
        self.assertEqual(parse_dt(0), datetime(1970, 1, 1, tzinfo=UTC))

    def test_epoch_string(self):
        self.assertEqual(parse_dt("1700000000"), datetime.fromtimestamp(1700000000, tz=UTC))

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_dt("not a timestamp")


class TestAliases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.index = AliasIndex(cls.config.assets)

    def symbols(self, text: str) -> list[str]:
        return [asset.symbol for asset in self.index.match(text)]

    def test_traditional_chinese(self):
        self.assertIn("0700.HK", self.symbols("騰訊控股今日強勢突破"))

    def test_korean(self):
        self.assertIn("005930.KS", self.symbols("삼성전자 오늘 상승"))

    def test_cashtag(self):
        self.assertIn("9988.HK", self.symbols("$9988 突破阻力"))

    def test_no_false_positive_inside_digits(self):
        self.assertEqual(self.symbols("恒指報價17000點"), [])

    def test_boundary_words(self):
        self.assertIn("035420.KS", self.symbols("NAVER 실적 개선"))
        self.assertNotIn("035420.KS", self.symbols("unnaversal"))


class TestSentiment(unittest.TestCase):
    def test_positive_chinese(self):
        result = lexicon_score("騰訊今日強勢突破，大行上調目標價，繼續看好")
        self.assertEqual(result.label, "positive")
        self.assertGreater(result.score, 0.3)

    def test_negative_korean(self):
        result = lexicon_score("삼성전자 급락, 악재와 목표가 하향")
        self.assertEqual(result.label, "negative")
        self.assertLess(result.score, -0.3)

    def test_negation_flips_english(self):
        positive = lexicon_score("strong breakout")
        negated = lexicon_score("not strong breakout")
        self.assertGreater(positive.score, 0)
        self.assertLess(negated.score, positive.score)

    def test_empty(self):
        result = lexicon_score("   ")
        self.assertEqual((result.score, result.label, result.confidence), (0.0, "neutral", 0.0))


class TestFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.posts, cls.news, cls.bars = _scored_bundle(cls.config, days=3)

    def test_target_is_next_bar(self):
        rows = build_features(self.config.assets, self.posts, self.news, self.bars)
        by_symbol = {}
        for row in rows:
            by_symbol.setdefault(row.symbol, []).append(row)
        tencent = sorted(by_symbol["0700.HK"], key=lambda row: row.ts)
        for current, following in zip(tencent, tencent[1:]):
            if current.target_ret is None:
                continue
            expected = following.close / current.close - 1.0
            self.assertAlmostEqual(current.target_ret, expected, places=10)
            self.assertEqual(current.next_close, following.close)

    def test_future_post_does_not_change_past_row(self):
        rows_before = build_features(self.config.assets, self.posts, self.news, self.bars)
        first_ts = min(bar.ts for bar in self.bars if bar.symbol == "0700.HK")
        second_end = first_ts + timedelta(minutes=120)
        inject = Post(
            source="test",
            post_id="future-1",
            asset="0700.HK",
            created_at=first_ts + timedelta(minutes=61),
            text="騰訊控股 暴漲 突破 強勢",
            likes=100,
            score=1.0,
            label="positive",
        )
        self.assertLess(inject.created_at, second_end)
        rows_after = build_features(self.config.assets, [*self.posts, inject], self.news, self.bars)
        before = {row.symbol + row.ts.isoformat(): row for row in rows_before}
        after = {row.symbol + row.ts.isoformat(): row for row in rows_after}
        key = "0700.HK" + first_ts.isoformat()
        self.assertEqual(before[key].x, after[key].x)

    def test_pre_window_post_is_dropped(self):
        rows_before = build_features(self.config.assets, self.posts, self.news, self.bars)
        first_ts = min(bar.ts for bar in self.bars if bar.symbol == "0700.HK")
        stale = Post(
            source="test",
            post_id="stale-1",
            asset="0700.HK",
            created_at=first_ts - timedelta(days=30),
            text="騰訊控股 暴跌 利空",
            likes=50,
            score=-1.0,
            label="negative",
        )
        rows_after = build_features(self.config.assets, [*self.posts, stale], self.news, self.bars)
        key = "0700.HK" + first_ts.isoformat()
        before = {row.symbol + row.ts.isoformat(): row for row in rows_before}[key]
        after = {row.symbol + row.ts.isoformat(): row for row in rows_after}[key]
        self.assertEqual(before.x, after.x)

    def test_injected_post_changes_its_own_bar(self):
        rows_before = build_features(self.config.assets, self.posts, self.news, self.bars)
        first_ts = min(bar.ts for bar in self.bars if bar.symbol == "0700.HK")
        second_ts = first_ts + timedelta(minutes=60)
        inject = Post(
            source="test",
            post_id="future-2",
            asset="0700.HK",
            created_at=first_ts + timedelta(minutes=61),
            text="騰訊控股 暴漲 突破 強勢",
            likes=100,
            score=1.0,
            label="positive",
        )
        rows_after = build_features(self.config.assets, [*self.posts, inject], self.news, self.bars)
        key = "0700.HK" + second_ts.isoformat()
        before = {row.symbol + row.ts.isoformat(): row for row in rows_before}[key]
        after = {row.symbol + row.ts.isoformat(): row for row in rows_after}[key]
        self.assertGreater(after.features["sent_mean"], before.features["sent_mean"])


class TestPrices(unittest.TestCase):
    def test_chart_url_carries_interval_and_range(self):
        self.assertEqual(
            prices._chart_url("0700.HK", "60m", "10d"),
            "https://query1.finance.yahoo.com/v8/finance/chart/0700.HK?interval=60m&range=10d",
        )

    def test_parse_tolerates_short_and_null_arrays(self):
        payload = {
            "chart": {
                "result": [
                    {
                        "timestamp": [0, 3600],
                        "indicators": {
                            "quote": [
                                {
                                    "close": [1.5, 2.0],
                                    "open": [1.0],
                                    "high": [2.0, 2.5],
                                    "low": [0.5, 0.4],
                                    "volume": [10],
                                }
                            ]
                        },
                    }
                ]
            }
        }
        bars = prices._parse("TEST", payload)
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0].ts, datetime(1970, 1, 1, tzinfo=UTC))
        self.assertEqual(bars[1].open, 2.0)
        self.assertEqual(bars[1].high, 2.5)
        self.assertEqual(bars[1].low, 0.4)
        self.assertEqual(bars[1].volume, 0.0)

    def test_parse_raises_without_results(self):
        with self.assertRaises(RuntimeError):
            prices._parse("TEST", {"chart": {"result": None, "error": {"code": "Not Found"}}})


class TestValidation(unittest.TestCase):
    def test_walk_forward_embargo(self):
        config = load_config()
        posts, news, bars = _scored_bundle(config, days=3)
        rows = build_features(config.assets, posts, news, bars)
        splits = walk_forward(rows, min_train=40, embargo_bars=1, bar_minutes=60)
        self.assertTrue(splits)
        gap = timedelta(minutes=60)
        for split in splits:
            self.assertGreaterEqual(len(split.train), 40)
            latest_train = max(rows[index].ts for index in split.train)
            self.assertLessEqual(latest_train, split.test_ts - gap)
            self.assertTrue(all(rows[index].ts == split.test_ts for index in split.test))


class TestModel(unittest.TestCase):
    def test_ridge_recovers_linear_structure(self):
        rng = random.Random(11)
        X = [[rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)] for _ in range(240)]
        y = [2.0 * a - 1.2 * b + 0.4 * c + rng.gauss(0, 0.05) for a, b, c in X]
        model = Ridge(lam=0.05).fit(X, y)
        predictions = model.predict(X)
        self.assertGreater(spearman(predictions, y), 0.99)
        self.assertGreater(model.weights[0], 0)
        self.assertLess(model.weights[1], 0)


class TestEndToEnd(unittest.TestCase):
    def test_demo_is_deterministic_and_watermarked(self):
        config = load_config()
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            first = run_pipeline(config, mode="demo", out_dir=Path(tmp_a), days=2)
            second = run_pipeline(config, mode="demo", out_dir=Path(tmp_b), days=2)

            self.assertGreater(first.metrics["n"], 0)
            self.assertTrue(first.report_path.exists())
            self.assertTrue(first.predictions_path.exists())

            html = first.report_path.read_text(encoding="utf-8")
            self.assertIn("Samar Rai", html)
            self.assertIn("samarrai2612@gmail.com", html)
            self.assertIn("DEMO / SYNTHETIC DATA", html)

            self.assertEqual(
                read_json(first.metrics_path),
                read_json(second.metrics_path),
            )

    def test_cli_doctor(self):
        self.assertEqual(cli_main(["doctor"]), 0)

    def test_watermark_layers(self):
        facts = watermark.verify(watermark.markup())
        self.assertTrue(facts["payload"], "guard payload must match the static layers")
        self.assertGreaterEqual(facts["wm_nodes"], 4)
        self.assertGreaterEqual(facts["svg_text"], 12)
        self.assertTrue(facts["guard"])

    def test_watermark_removal_is_detected(self):
        stripped = watermark.markup().replace('class="wm ', 'class="x ')
        self.assertFalse(watermark.verify(stripped)["intact"])


if __name__ == "__main__":
    unittest.main()
