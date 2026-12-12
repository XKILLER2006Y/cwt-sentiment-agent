"""Tests for the second social source, the technical layer and position sizing."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from hengagent.config import load_config
from hengagent.ingest import telegram
from hengagent.models import Bar, Post
from hengagent.normalize import (
    AliasIndex,
    _channel_info_subscribers,
    _reaction_total,
    _safe_count,
    normalize_telegram,
)
from hengagent.technical import atr_at, levels_at, position_for, rsi_at

UTC = timezone.utc


def _bars(count: int = 60, start: float = 100.0) -> list[Bar]:
    bars: list[Bar] = []
    price = start
    for index in range(count):
        step = 0.4 if index % 7 else -0.9
        price = max(1.0, price + step)
        bars.append(
            Bar(
                symbol="TEST",
                ts=datetime(2026, 1, 5, tzinfo=UTC) + timedelta(hours=index),
                open=price - 0.2,
                high=price + 0.6,
                low=price - 0.7,
                close=price,
                volume=1000.0 + index * 13.0,
            )
        )
    return bars


class TestCounting(unittest.TestCase):
    def test_compact_suffixes(self):
        self.assertEqual(_safe_count("1.2K"), 1200)
        self.assertEqual(_safe_count("3.4M"), 3_400_000)
        self.assertEqual(_safe_count("1,234"), 1234)
        self.assertEqual(_safe_count(987), 987)
        self.assertEqual(_safe_count(None), 0)
        self.assertEqual(_safe_count("n/a"), 0)

    def test_channel_info_dict_and_string(self):
        self.assertEqual(_channel_info_subscribers({"subscribers": "642K"}), 642_000)
        self.assertEqual(_channel_info_subscribers({"subscriber_count": 51_000}), 51_000)
        self.assertEqual(_channel_info_subscribers("News channel · 1.2M subscribers"), 1_200_000)
        self.assertEqual(_channel_info_subscribers(None), 0)

    def test_reaction_shapes(self):
        self.assertEqual(_reaction_total({"thumbsup": 10, "fire": "2K"}), 2010)
        self.assertEqual(_reaction_total([{"count": 5}, {"count": 7}]), 12)
        self.assertEqual(_reaction_total(None), 0)


class TestTelegramNormalisation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(ROOT)
        cls.index = AliasIndex(cls.config.assets)

    def test_keyword_actor_shape(self):
        rows = [
            {
                "id": 42,
                "text": "Tencent breakout as 騰訊 beats estimates",
                "date": "2026-12-01T10:15:00+08:00",
                "source_name": "FG Wire",
                "source_url": "https://t.me/fg/42",
                "view_count": "12.5K",
                "reactions": {"fire": 300},
                "channel_info": {"subscribers": 642_000},
                "matched_keywords": ["Tencent"],
            }
        ]
        posts = normalize_telegram(rows, self.config, self.index)
        symbols = {post.asset for post in posts}
        self.assertIn("0700.HK", symbols)
        post = next(post for post in posts if post.asset == "0700.HK")
        self.assertEqual(post.source, "telegram")
        self.assertEqual(post.followers, 642_000)
        self.assertEqual(post.views, 12_500)
        self.assertEqual(post.likes, 300)
        self.assertEqual(post.created_at, datetime(2026, 12, 1, 2, 15, tzinfo=UTC))
        self.assertEqual(post.channel, "FG Wire")

    def test_channel_actor_shape(self):
        rows = [
            {
                "id": "chan/7",
                "text": "삼성전자 실적 발표",
                "date": "2026-12-02T01:00:00Z",
                "channelTitle": "KR Wire",
                "url": "https://t.me/kr/7",
                "views": 9000,
                "reactionsCount": 120,
                "channelSubscribers": 51_200,
            }
        ]
        posts = normalize_telegram(rows, self.config, self.index)
        self.assertTrue(posts)
        post = posts[0]
        self.assertEqual(post.asset, "005930.KS")
        self.assertEqual(post.followers, 51_200)
        self.assertEqual(post.views, 9000)
        self.assertEqual(post.likes, 120)

    def test_unmatched_text_is_dropped(self):
        rows = [{"id": 1, "text": "weather is nice today", "date": "2026-12-01T00:00:00Z"}]
        self.assertEqual(normalize_telegram(rows, self.config, self.index), [])

    def test_keyword_lists_cover_every_asset(self):
        for exchange in ("HKEX", "KRX"):
            terms = " ".join(telegram.telegram_keywords(self.config, exchange)).lower()
            for asset in self.config.assets_for(exchange):
                self.assertTrue(
                    any(keyword.lower() in terms for keyword in asset.telegram_keywords),
                    f"{asset.symbol} missing from {exchange} telegram keywords",
                )

    def test_two_sources_declared_per_exchange(self):
        social = self.config.sources.get("social", {})
        for exchange in config_exchanges(self.config):
            self.assertGreaterEqual(
                len(social.get(exchange, [])), 2,
                f"{exchange} declares fewer than two social sources",
            )


def config_exchanges(config) -> list[str]:
    return config.exchanges


class TestTechnical(unittest.TestCase):
    def test_causality(self):
        """A level computed at bar t must not change when later bars appear."""
        bars = _bars(60)
        for index in (20, 35, 50):
            before = levels_at(bars[: index + 1], index)
            after = levels_at(bars, index)
            self.assertEqual(before.support, after.support)
            self.assertEqual(before.resistance, after.resistance)
            self.assertEqual(before.atr, after.atr)

    def test_support_below_price_and_resistance_above(self):
        bars = _bars(60)
        levels = levels_at(bars, len(bars) - 1)
        price = bars[-1].close
        self.assertLess(levels.support, price)
        self.assertGreater(levels.resistance, price)

    def test_atr_and_rsi_ranges(self):
        bars = _bars(60)
        self.assertGreater(atr_at(bars, len(bars) - 1), 0.0)
        rsi = rsi_at(bars, len(bars) - 1)
        self.assertGreaterEqual(rsi, 0.0)
        self.assertLessEqual(rsi, 100.0)

    def test_rsi_flat_series_is_neutral(self):
        bars = [
            Bar(symbol="T", ts=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=i),
                open=10.0, high=10.0, low=10.0, close=10.0, volume=1.0)
            for i in range(30)
        ]
        self.assertEqual(rsi_at(bars, 29), 50.0)


class TestPosition(unittest.TestCase):
    def setUp(self):
        self.levels = levels_at(_bars(60), 59)
        self.price = _bars(60)[-1].close
        self.cfg = {"stopAtr": 1.0, "targetAtr": 2.0, "minProbLong": 0.55,
                    "maxProbShort": 0.45, "minEdgeBps": 5.0}

    def test_long_has_stop_below_and_target_above(self):
        signal = position_for(price=self.price, levels=self.levels, predicted_ret=0.01,
                              probability=0.7, cfg=self.cfg)
        self.assertEqual(signal["position"], "long")
        self.assertLess(signal["stop"], signal["entry"])
        self.assertGreater(signal["target"], signal["entry"])
        self.assertGreater(signal["reward_risk"], 0)

    def test_short_has_stop_above_and_target_below(self):
        signal = position_for(price=self.price, levels=self.levels, predicted_ret=-0.01,
                              probability=0.3, cfg=self.cfg)
        self.assertEqual(signal["position"], "short")
        self.assertGreater(signal["stop"], signal["entry"])
        self.assertLess(signal["target"], signal["entry"])

    def test_thin_edge_stays_flat(self):
        signal = position_for(price=self.price, levels=self.levels, predicted_ret=0.00001,
                              probability=0.56, cfg=self.cfg)
        self.assertEqual(signal["position"], "flat")
        self.assertEqual(signal["entry"], 0.0)

    def test_disagreeing_probability_and_return_stays_flat(self):
        signal = position_for(price=self.price, levels=self.levels, predicted_ret=-0.01,
                              probability=0.8, cfg=self.cfg)
        self.assertEqual(signal["position"], "flat")


class TestPipelineSources(unittest.TestCase):
    def test_feature_names_match_row_length(self):
        from hengagent.features import FEATURE_NAMES, build_features
        from hengagent.ingest import synthetic
        from hengagent.normalize import dedupe_news, dedupe_posts, normalize_exa, normalize_lihkg
        from hengagent.sentiment import LexiconScorer, score_news, score_posts

        config = load_config(ROOT)
        data = synthetic.generate(config.assets, seed=config.seed, days=2)
        index = AliasIndex(config.assets)
        posts = dedupe_posts(
            normalize_lihkg(data.lihkg, index)
            + normalize_telegram(data.telegram, config, index)
        )
        news = dedupe_news(normalize_exa(data.exa, config, index))
        scorer = LexiconScorer()
        score_posts(posts, scorer)
        score_news(news, scorer)
        rows = build_features(config.assets, posts, news, data.bars)
        self.assertTrue(rows)
        for row in rows[:50]:
            self.assertEqual(len(row.x), len(FEATURE_NAMES))
        self.assertGreater(len(FEATURE_NAMES), 13)


if __name__ == "__main__":
    unittest.main()
