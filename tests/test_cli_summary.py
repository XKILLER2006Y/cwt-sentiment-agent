"""The CLI must disclose replayed sources, not just the manifest."""

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from hengagent import cli


class TestSummaryDisclosure(unittest.TestCase):
    def _result(self, replayed):
        manifest = {
            "mode": "live",
            "window": "2026-11-30 → 2026-12-11",
            "counts": {
                "posts": 10, "news": 0, "bars": 5, "feature_rows": 4,
                "splits": 1, "predictions": 1,
            },
            "sources": {"social_per_exchange": {"HKEX": ["telegram"]}},
            "price_error": {},
            "metrics_path": Path("m.json"),
            "report_path": Path("r.html"),
            "replayed_from_cache": replayed,
        }
        metrics = {
            "methods": {
                "logistic": {"accuracy": 0.5, "balanced_accuracy": 0.5, "ci_low": 0.4, "ci_high": 0.6},
                "majority": {"accuracy": 0.52},
                "ridge": {"mae": 0.01, "ic": -0.06},
            }
        }
        return type("R", (), {
            "manifest": manifest,
            "metrics": metrics,
            "report_path": Path("r.html"),
            "metrics_path": Path("m.json"),
        })()

    def test_replay_is_named_in_the_summary(self):
        result = self._result(["lihkg (6 rows from abc.json)"])
        import io
        from contextlib import redirect_stdout

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            cli._print_summary(result)
        output = buffer.getvalue()

        self.assertIn("replayed", output)
        self.assertIn("lihkg (6 rows", output)

    def test_a_clean_run_says_nothing_about_replay(self):
        result = self._result([])
        import io
        from contextlib import redirect_stdout

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            cli._print_summary(result)
        self.assertNotIn("replayed", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
