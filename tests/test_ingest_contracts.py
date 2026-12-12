"""Live-client contracts.

The pipeline ships without credentials, so the network layer cannot be exercised
in CI. What *can* be pinned is everything between the config and the socket: the
actor URL, the request payload, the auth header, the response unwrapping and the
day cache. If any of that is wrong the live run fails on the reviewer's first
command, which is the worst possible moment to find out.

So: patch `http_json`, assert the exact request, and feed back the documented
response shape.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from hengagent.config import load_config
from hengagent.ingest import apify, exa
from hengagent.util import load_env_file

KST = timezone(timedelta(hours=9))


class TestActorUrl(unittest.TestCase):
    def test_slash_is_escaped_for_the_api(self):
        self.assertEqual(
            apify._actor_url("claude_code_reviewer/lihkg-scraper"),
            "https://api.apify.com/v2/acts/claude_code_reviewer~lihkg-scraper/runs",
        )

    def test_the_sync_endpoint_is_not_used(self):
        """The sync endpoint holds one connection open and drops long runs."""
        self.assertNotIn("run-sync", apify._actor_url("a/b"))


class TestRunActor(unittest.TestCase):
    def test_missing_token_is_a_loud_failure(self):
        with self.assertRaises(RuntimeError):
            apify.run_actor("a/b", {}, "")

    def test_list_response_keeps_only_dicts(self):
        rows = [{"text": "x"}, "junk", None, {"text": "y"}]
        with mock.patch.object(apify, "http_json", return_value=rows):
            got = apify.run_actor("a/b", {"k": 1}, "token")
        self.assertEqual([row["text"] for row in got], ["x", "y"])

    def test_error_payload_raises(self):
        with mock.patch.object(apify, "http_json", return_value={"error": {"message": "nope"}}):
            with self.assertRaises(RuntimeError):
                apify.run_actor("a/b", {}, "token")

    def test_unexpected_shape_is_empty_not_a_crash(self):
        with mock.patch.object(apify, "http_json", return_value={"unexpected": 1}):
            self.assertEqual(apify.run_actor("a/b", {}, "token"), [])

    def test_bearer_header_and_payload_are_sent(self):
        captured = {}

        def fake(method, url, **kwargs):
            captured["method"] = method
            captured["url"] = url
            captured.update(kwargs)
            return []

        with mock.patch.object(apify, "http_json", side_effect=fake):
            apify.run_actor("a/b", {"keywords": ["x"]}, "secret-token")

        self.assertEqual(captured["method"], "POST")
        self.assertTrue(captured["url"].endswith("/runs"))
        self.assertEqual(captured["headers"]["Authorization"], "Bearer secret-token")
        self.assertEqual(captured["payload"], {"keywords": ["x"]})
        self.assertGreaterEqual(captured["timeout"], 60)

    def test_second_call_same_day_uses_the_cache(self):
        calls = []

        def fake(*args, **kwargs):
            calls.append(1)
            return [{"text": "cached"}]

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(apify, "http_json", side_effect=fake):
                first = apify.run_actor("a/b", {"k": 1}, "t", cache_dir=Path(tmp))
                second = apify.run_actor("a/b", {"k": 1}, "t", cache_dir=Path(tmp))

        self.assertEqual(len(calls), 1, "cache miss on an identical request")
        self.assertEqual(first, second)


class TestAsyncRunSequence(unittest.TestCase):
    """A long actor run must be started, polled and then downloaded.

    Regression guard: the pipeline used the synchronous endpoint, which holds a
    single HTTP connection open for the whole run. The Telegram search outlives
    it and the socket is closed mid-run, losing an actor run that was paid for.
    """

    def _sequence(self, responses):
        calls = []

        def fake(method, url, **kwargs):
            calls.append((method, url, kwargs))
            return responses.pop(0)

        with mock.patch.object(apify, "http_json", side_effect=fake):
            with mock.patch.object(apify.time, "sleep", lambda _s: None):
                rows = apify.run_actor("a/b", {"k": 1}, "tok")
        return calls, rows

    def test_start_then_poll_then_download(self):
        calls, rows = self._sequence(
            [
                {"data": {"id": "run1", "status": "READY", "defaultDatasetId": "ds1"}},
                {"data": {"id": "run1", "status": "RUNNING", "defaultDatasetId": "ds1"}},
                {"data": {"id": "run1", "status": "SUCCEEDED", "defaultDatasetId": "ds1"}},
                [{"text": "hello"}, "junk"],
            ]
        )

        self.assertEqual([c[0] for c in calls], ["POST", "GET", "GET", "GET"])
        self.assertTrue(calls[0][1].endswith("/runs"))
        self.assertIn("/actor-runs/run1", calls[1][1])
        self.assertIn("/datasets/ds1/items", calls[3][1])
        self.assertIn("format=json", calls[3][1])
        self.assertEqual(rows, [{"text": "hello"}])

    def test_a_failed_run_raises_instead_of_looking_empty(self):
        with self.assertRaises(RuntimeError):
            self._sequence(
                [
                    {"data": {"id": "run1", "status": "READY", "defaultDatasetId": "ds1"}},
                    {"data": {"id": "run1", "status": "FAILED", "defaultDatasetId": "ds1"}},
                ]
            )

    def test_an_immediately_finished_run_skips_polling(self):
        calls, rows = self._sequence(
            [
                {"data": {"id": "run1", "status": "SUCCEEDED", "defaultDatasetId": "ds1"}},
                [{"text": "done"}],
            ]
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(rows, [{"text": "done"}])

    def test_a_run_without_a_dataset_is_empty(self):
        _, rows = self._sequence([{"data": {"id": "run1", "status": "SUCCEEDED"}}])
        self.assertEqual(rows, [])


class TestCacheReplay(unittest.TestCase):
    """A paid source that fails must replay its last pull, visibly."""

    def setUp(self):
        apify.FALLBACKS.clear()

    def tearDown(self):
        apify.FALLBACKS.clear()

    def test_failed_run_replays_the_last_good_pull(self):
        live = [{"text": "fresh"}]
        run = {"data": {"id": "r", "status": "SUCCEEDED", "defaultDatasetId": "d"}}

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            with mock.patch.object(apify, "http_json", side_effect=[run, live]):
                first = apify.run_actor("a/b", {"k": 1}, "t", cache_dir=cache, stream="HKEX")
            self.assertEqual(first, live)

            def boom(*args, **kwargs):
                raise RuntimeError('HTTP 403 :: {"error":{"type":"platform-feature-disabled"}}')

            with mock.patch.object(apify, "http_json", side_effect=boom):
                second = apify.run_actor("a/b", {"k": 2}, "t", cache_dir=cache, stream="HKEX")

        self.assertEqual(second, live)
        self.assertTrue(apify.FALLBACKS, "a replay must be recorded")
        self.assertIn("a/b:HKEX", apify.FALLBACKS[0])

    def test_a_different_stream_does_not_replay_another_streams_rows(self):
        run = {"data": {"id": "r", "status": "SUCCEEDED", "defaultDatasetId": "d"}}
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            with mock.patch.object(apify, "http_json", side_effect=[run, [{"text": "hkex"}]]):
                apify.run_actor("a/b", {"k": 1}, "t", cache_dir=cache, stream="HKEX")

            with mock.patch.object(apify, "http_json", side_effect=RuntimeError("403")):
                with self.assertRaises(RuntimeError):
                    apify.run_actor("a/b", {"k": 1}, "t", cache_dir=cache, stream="KRX")

    def test_nothing_cached_still_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(apify, "http_json", side_effect=RuntimeError("403")):
                with self.assertRaises(RuntimeError):
                    apify.run_actor("a/b", {}, "t", cache_dir=Path(tmp))
        self.assertEqual(apify.FALLBACKS, [])

    def test_latest_cached_prefers_the_newest_entry(self):
        from hengagent.util import latest_cached

        run = {"data": {"id": "r", "status": "SUCCEEDED", "defaultDatasetId": "d"}}
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            with mock.patch.object(apify, "http_json", side_effect=[run, [{"n": 1}]]):
                apify.run_actor("a/b", {"k": 1}, "t", cache_dir=cache)
            with mock.patch.object(apify, "http_json", side_effect=[run, [{"n": 2}]]):
                apify.run_actor("a/b", {"k": 2}, "t", cache_dir=cache)

            path, rows = latest_cached(cache, "apify:a/b")
            self.assertTrue(path.is_file())
            self.assertEqual(rows, [{"n": 2}])


class TestLihkgInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(ROOT)
        cls.captured = {}

    def _run(self):
        def fake(method, url, **kwargs):
            self.captured.update(kwargs)
            self.captured["url"] = url
            return []

        with mock.patch.object(apify, "http_json", side_effect=fake):
            apify.fetch_lihkg(self.config, "t")
        return self.captured

    def test_keywords_are_sane(self):
        captured = self._run()
        keywords = captured["payload"]["keywords"]
        self.assertTrue(keywords)
        self.assertEqual(len(keywords), len(set(keywords)), "duplicate keywords")
        for term in keywords:
            self.assertGreaterEqual(len(term), 2)
            self.assertFalse(term.isdigit(), f"numeric-only term {term!r} matches noise")

    def test_every_hkex_asset_has_a_term(self):
        captured = self._run()
        blob = " ".join(captured["payload"]["keywords"]).casefold()
        for asset in self.config.assets_for("HKEX"):
            terms = [asset.name] + list(asset.aliases)
            self.assertTrue(
                any(term.casefold() in blob for term in terms if term),
                f"{asset.symbol} has no LIHKG search term",
            )

    def test_keyword_budget_respected(self):
        captured = self._run()
        cap = int(self.config.sources["apify"]["lihkg"].get("maxKeywordsPerAsset", 3))
        market = self.config.sources["apify"]["lihkg"].get("marketKeywords") or []
        self.assertLessEqual(len(captured["payload"]["keywords"]), cap * 5 + len(market))

    def test_market_vocabulary_is_searched(self):
        """LIHKG's search is a title substring match; formal names return nothing."""
        captured = self._run()
        keywords = captured["payload"]["keywords"]
        market = self.config.sources["apify"]["lihkg"].get("marketKeywords") or []
        self.assertTrue(market, "no market vocabulary configured")
        for term in market:
            self.assertIn(term, keywords)

    def test_numeric_terms_are_never_searched(self):
        captured = self._run()
        for term in captured["payload"]["keywords"]:
            self.assertFalse(
                str(term).replace(".", "").isdigit(),
                f"{term!r} would match prices and addresses, not the ticker",
            )

    def test_actor_and_mode_come_from_config(self):
        captured = self._run()
        self.assertIn("lihkg", captured["url"])
        self.assertEqual(captured["payload"].get("mode"), "search")
        self.assertIn("maxItems", captured["payload"])


class TestNaverInput(unittest.TestCase):
    def test_stocks_are_krx_codes_and_date_is_kst(self):
        config = load_config(ROOT)
        captured = {}

        def fake(method, url, **kwargs):
            captured.update(kwargs)
            captured["url"] = url
            return []

        with mock.patch.object(apify, "http_json", side_effect=fake):
            apify.fetch_naver(config, "t", days=10)

        codes = captured["payload"]["stocks"]
        self.assertEqual(codes, [asset.code for asset in config.assets_for("KRX")])
        self.assertEqual(len(codes), 5)
        for code in codes:
            self.assertRegex(code, r"^\d{6}$")

        stamp = captured["payload"]["dateFrom"]
        parsed = datetime.strptime(stamp, "%Y-%m-%d")
        expected = (datetime.now(KST) - timedelta(days=10)).date()
        self.assertLessEqual(abs((parsed.date() - expected).days), 1)
        self.assertIn("naver", captured["url"])


class TestExaInput(unittest.TestCase):
    def test_missing_key_raises(self):
        with self.assertRaises(RuntimeError):
            exa.fetch_news(load_config(ROOT), "")

    def test_payload_and_header(self):
        config = load_config(ROOT)
        seen = []

        def fake(method, url, **kwargs):
            seen.append((url, kwargs))
            return {"results": [{"title": "t", "url": "u", "publishedDate": "2026-12-01T00:00:00Z"}]}

        with mock.patch.object(exa, "http_json", side_effect=fake):
            rows = exa.fetch_news(config, "exa-key", days=10)

        self.assertEqual(len(seen), len(config.assets), "one search per asset")
        url, kwargs = seen[0]
        self.assertEqual(url, exa.EXA_URL)
        self.assertEqual(kwargs["headers"]["x-api-key"], "exa-key")

        payload = kwargs["payload"]
        self.assertEqual(payload["category"], "news")
        self.assertEqual(payload["type"], config.sources["exa"].get("type", "fast"))
        self.assertNotEqual(payload["type"], "auto", "'auto' can resolve to a minute-long deep search")
        self.assertGreaterEqual(int(payload["numResults"]), 1)
        self.assertIn("maxCharacters", payload["contents"]["text"])

        start = datetime.fromisoformat(payload["startPublishedDate"].replace("Z", "+00:00"))
        age_days = (datetime.now(timezone.utc) - start).days
        self.assertIn(age_days, (9, 10, 11))

        self.assertEqual(len(rows), len(config.assets))
        self.assertTrue(all("_asset_hint" in row for row in rows))

    def test_query_names_the_instrument(self):
        config = load_config(ROOT)
        seen = []

        with mock.patch.object(exa, "http_json", side_effect=lambda m, u, **k: seen.append(k) or {"results": []}):
            exa.fetch_news(config, "k", days=5)

        for asset, kwargs in zip(config.assets, seen):
            query = kwargs["payload"]["query"]
            self.assertIn(asset.symbol, query)
            self.assertIn(asset.name, query)

    def test_one_flaky_asset_does_not_sink_the_run(self):
        """Ten sequential searches: a single dropped connection must not lose the nine."""
        config = load_config(ROOT)
        calls = []

        def fake(method, url, **kwargs):
            calls.append(kwargs["payload"]["query"])
            if len(calls) == 2:
                raise RuntimeError("network failure :: Remote end closed connection")
            return {"results": [{"title": "t", "url": "u"}]}

        with mock.patch.object(exa, "http_json", side_effect=fake):
            rows = exa.fetch_news(config, "k", days=5)

        self.assertEqual(len(calls), len(config.assets))
        self.assertEqual(len(rows), len(config.assets) - 1)
        self.assertTrue(all("_asset_hint" in row for row in rows))

    def test_every_asset_failing_is_loud(self):
        config = load_config(ROOT)
        with mock.patch.object(exa, "http_json", side_effect=RuntimeError("down")):
            with self.assertRaises(RuntimeError):
                exa.fetch_news(config, "k", days=5)


class TestEnvFile(unittest.TestCase):
    def test_loads_pairs_and_ignores_noise(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(
                "# comment line\n"
                "\n"
                "APIFY_TOKEN=apify_api_abc\n"
                'EXA_API_KEY = "exa_123"\n'
                "export LLM_MODEL='gpt-4o-mini'\n"
                "NOT A PAIR\n"
                "=no-key\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                loaded = load_env_file(path)
                self.assertEqual(loaded["APIFY_TOKEN"], "apify_api_abc")
                self.assertEqual(loaded["EXA_API_KEY"], "exa_123")
                self.assertEqual(loaded["LLM_MODEL"], "gpt-4o-mini")
                self.assertEqual(os.environ["EXA_API_KEY"], "exa_123")
                self.assertNotIn("", loaded)

    def test_real_environment_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("APIFY_TOKEN=from-file\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"APIFY_TOKEN": "from-shell"}, clear=True):
                load_env_file(path)
                self.assertEqual(os.environ["APIFY_TOKEN"], "from-shell")

    def test_missing_file_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_env_file(Path(tmp) / "absent.env"), {})

    def test_shipped_example_parses(self):
        """`.env.example` is the documented starting point, so it must parse."""
        with mock.patch.dict(os.environ, {}, clear=True):
            loaded = load_env_file(ROOT / ".env.example")
        self.assertIn("APIFY_TOKEN", loaded)
        self.assertIn("EXA_API_KEY", loaded)
        self.assertEqual(loaded["APIFY_TOKEN"], "")
        self.assertEqual(loaded["HENGAGENT_BAR_MINUTES"], "60")


class TestUntrustedCounts(unittest.TestCase):
    """Counters arrive from scraped pages. A malformed one must not kill a run."""

    def test_cached_exa_path_still_sends_the_api_key(self):
        """The cache key is not the credential.

        The first live run was fetched through this branch; a rename once made the
        cache filename the `x-api-key`, which only fails on a cache *miss*, so the
        uncached test above stayed green while every fresh run returned no news.
        """
        config = load_config(ROOT)
        seen = []

        def fake(method, url, **kwargs):
            seen.append(kwargs["headers"]["x-api-key"])
            return {"results": []}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(exa, "http_json", side_effect=fake):
            exa.fetch_news(config, "exa-key", days=1, cache_dir=Path(tmp))

        self.assertEqual(seen, ["exa-key"] * len(config.assets))

    def test_negative_follower_count_does_not_crash_features(self):
        from hengagent.features import build_features
        from hengagent.models import Asset, Bar, Post

        t0 = datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc)
        asset = Asset("0700.HK", "Tencent Holdings", "HKEX", ("tencent",))
        bars = [
            Bar("0700.HK", t0 + timedelta(hours=index), 100 + index, 101 + index, 99 + index, 100.5 + index, 1000.0)
            for index in range(4)
        ]
        post = Post(
            source="telegram", post_id="p", asset="0700.HK", created_at=t0 + timedelta(minutes=5),
            text="tencent", followers=-2, score=0.5, label="positive",
        )
        rows = build_features([asset], [post], [], bars, bar_minutes=60)
        self.assertEqual(len(rows), len(bars))
        self.assertEqual(rows[0].features["log_reach"], 0.0)


if __name__ == "__main__":
    unittest.main()
