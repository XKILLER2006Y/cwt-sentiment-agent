"""Telegram ingestion — the second social source for both exchanges.

Two public Apify actors are supported behind one interface, selected by
`config/sources.json -> apify.telegram.provider`:

`keyword_search` (default) — `lofomachines/telegram-keyword-search-scraper`
  Discover public channels and return posts whose text matches a keyword.
  Higher recall for ticker chatter than reading a fixed channel list.
  input  mode=keyword, keywords[], maxResultsPerKeyword, afterDate,
         countryCode, languageCode
  output text, date, source_name, source_url, view_count, reactions,
         channel_info (description and subscriber count), matched_keywords

`channel` — `silentflow/telegram-scraper`
  Read a fixed set of public channels and search inside each one.
  input  startUrls[], keywords[], maxItems, oldestPostDate
  output text, date, views, reactionsCount, channelSubscribers,
         channelUsername, channelTitle, url

Both contracts were read off the published actor pages (see
`docs/reproduce.md` for the exact URLs and input JSON). Telegram is the only
source in this pipeline that exposes an author-side reach figure, which is why
it carries the brief's "author follower counts" requirement: `channel_info`
subscribers on the keyword actor, `channelSubscribers` on the channel actor.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import Config
from ..util import LOG
from .apify import run_actor


def telegram_keywords(config: Config, exchange: str) -> list[str]:
    """Keyword list for one exchange: the brief's ticker, cashtag and name forms."""
    terms: list[str] = []
    seen: set[str] = set()
    for asset in config.assets_for(exchange):
        candidates = list(asset.telegram_keywords)
        if not candidates:
            candidates = [asset.name, *asset.aliases[:2], *asset.cashtags[:1]]
        for term in candidates:
            term = str(term).strip()
            if len(term) < 2:
                continue
            key = term.casefold()
            if key in seen:
                continue
            seen.add(key)
            terms.append(term)
    return terms


def _cfg(config: Config) -> dict[str, Any]:
    return config.sources.get("apify", {}).get("telegram", {}) or {}


def _keyword_run(config: Config, token: str, exchange: str, days: int, cache_dir: Path | None) -> list[dict]:
    cfg = _cfg(config)
    actor = str(cfg.get("actor", "lofomachines/telegram-keyword-search-scraper"))
    run_input = {
        "mode": "keyword",
        "keywords": telegram_keywords(config, exchange),
        "maxResultsPerKeyword": int(cfg.get("maxResultsPerKeyword", 30)),
        "afterDate": f"{max(1, days)} days",
        "countryCode": str((cfg.get("countryCode") or {}).get(exchange, "us")),
        "languageCode": str((cfg.get("languageCode") or {}).get(exchange, "en")),
    }
    LOG.info("telegram keyword search for %s (%d keywords)", exchange, len(run_input["keywords"]))
    return run_actor(actor, run_input, token, cache_dir=cache_dir, stream=exchange)


def _channel_run(config: Config, token: str, exchange: str, days: int, cache_dir: Path | None) -> list[dict]:
    cfg = _cfg(config)
    actor = str(cfg.get("fallbackActor", "silentflow/telegram-scraper"))
    channels = list((cfg.get("channels") or {}).get(exchange, []))
    if not channels:
        return []
    run_input = {
        "startUrls": channels,
        "keywords": telegram_keywords(config, exchange),
        "maxItems": int(cfg.get("fallbackMaxItems", 40)),
        "oldestPostDate": f"{max(1, days)} days",
    }
    LOG.info("telegram channel search for %s (%d channels)", exchange, len(channels))
    return run_actor(actor, run_input, token, cache_dir=cache_dir, stream=f"{exchange}:channel")


def fetch_telegram(
    config: Config,
    token: str,
    exchange: str,
    *,
    days: int = 10,
    cache_dir: Path | None = None,
) -> list[dict]:
    """Return raw Telegram rows for one exchange, tagged with `_exchange`."""
    provider = str(_cfg(config).get("provider", "keyword_search"))
    rows: list[dict] = []
    if provider == "channel":
        rows = _channel_run(config, token, exchange, days, cache_dir)
    else:
        rows = _keyword_run(config, token, exchange, days, cache_dir)
        if not rows:
            LOG.warning("telegram keyword search returned nothing for %s; trying channel mode", exchange)
            rows = _channel_run(config, token, exchange, days, cache_dir)
    for row in rows:
        row["_exchange"] = exchange
    return rows


def fetch_all(
    config: Config,
    token: str,
    *,
    days: int = 10,
    cache_dir: Path | None = None,
) -> list[dict]:
    rows: list[dict] = []
    for exchange in config.exchanges:
        rows.extend(fetch_telegram(config, token, exchange, days=days, cache_dir=cache_dir))
    return rows
