"""Exa news ingestion."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import Config
from ..models import Asset
from ..util import LOG, cache_json, http_json, iso, latest_cached

EXA_URL = "https://api.exa.ai/search"

# Assets whose live search failed and whose last cached news was replayed.
EXA_FALLBACKS: list[str] = []


def _search(asset: Asset, days: int, cfg: dict[str, Any], key: str) -> list[dict]:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    payload = {
        "query": f"{asset.name} ({asset.symbol}) stock news, earnings, analysts",
        # "auto" can resolve to a deep search that takes over a minute per asset,
        # and ten of those in a row is how you lose a connection mid-run. "fast"
        # returns news results in a couple of seconds with no loss of relevance
        # for headline+lede sentiment.
        "type": str(cfg.get("type", "fast")),
        "category": cfg.get("category", "news"),
        "numResults": int(cfg.get("numResults", 5)),
        "startPublishedDate": iso(start),
        "contents": {"text": {"maxCharacters": int(cfg.get("maxTextChars", 1200))}},
    }
    LOG.info("exa search %s", asset.symbol)
    response = http_json(
        "POST",
        EXA_URL,
        headers={"x-api-key": key},
        payload=payload,
        timeout=180,
        retries=3,
    )
    if isinstance(response, dict):
        results = response.get("results", [])
        return [row for row in results if isinstance(row, dict)]
    return []


def fetch_news(config: Config, key: str, *, days: int | None = None, cache_dir: Path | None = None) -> list[dict]:
    if not key:
        raise RuntimeError("EXA_API_KEY is not set")
    cfg = config.sources.get("exa", {})
    lookback = int(days if days is not None else cfg.get("lookbackDays", 10))
    rows: list[dict] = []
    failures: list[str] = []
    for asset in config.assets:
        try:
            if cache_dir is not None:
                day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                cache_key = f"exa:{asset.symbol}:{lookback}:{day}"
                label = f"exa:{asset.symbol}"
                try:
                    results = cache_json(
                        cache_dir, cache_key,
                        lambda a=asset: _search(a, lookback, cfg, key),
                        label=label,
                    )
                except (RuntimeError, OSError) as exc:
                    replay = latest_cached(cache_dir, label)
                    if replay is None:
                        raise
                    path, results = replay
                    try:
                        age_days = max(0.0, (time.time() - path.stat().st_mtime) / 86400.0)
                    except OSError:
                        age_days = 0.0
                    EXA_FALLBACKS.append(f"{asset.symbol} ({path.name}, {age_days:.1f}d old)")
                    LOG.warning("exa %s failed (%s); replaying cached news", asset.symbol, exc)
            else:
                results = _search(asset, lookback, cfg, key)
        except Exception as exc:  # noqa: BLE001 - one asset must not sink the run
            failures.append(f"{asset.symbol}: {exc}")
            LOG.warning("exa search failed for %s: %s", asset.symbol, exc)
            continue
        for result in results:
            result = dict(result)
            result["_asset_hint"] = asset.symbol
            rows.append(result)

    if failures and len(failures) == len(config.assets):
        raise RuntimeError("exa search failed for every asset: " + "; ".join(failures[:3]))
    if failures:
        LOG.warning("exa returned no news for %d of %d assets", len(failures), len(config.assets))
    return rows
