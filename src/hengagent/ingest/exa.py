"""Exa news ingestion."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import Config
from ..models import Asset
from ..util import LOG, cache_json, http_json, iso

EXA_URL = "https://api.exa.ai/search"


def _search(asset: Asset, days: int, cfg: dict[str, Any], key: str) -> list[dict]:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    payload = {
        "query": f"{asset.name} ({asset.symbol}) stock news, earnings, analysts",
        "type": "auto",
        "category": cfg.get("category", "news"),
        "numResults": int(cfg.get("numResults", 5)),
        "startPublishedDate": iso(start),
        "contents": {"text": {"maxCharacters": int(cfg.get("maxTextChars", 2000))}},
    }
    LOG.info("exa search %s", asset.symbol)
    response = http_json(
        "POST",
        EXA_URL,
        headers={"x-api-key": key},
        payload=payload,
        timeout=90,
        retries=2,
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
    for asset in config.assets:
        if cache_dir is not None:
            day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            key_str = f"exa:{asset.symbol}:{lookback}:{day}"
            results = cache_json(cache_dir, key_str, lambda a=asset: _search(a, lookback, cfg, key))
        else:
            results = _search(asset, lookback, cfg, key)
        for result in results:
            result = dict(result)
            result["_asset_hint"] = asset.symbol
            rows.append(result)
    return rows
