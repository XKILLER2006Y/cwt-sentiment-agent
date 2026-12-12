"""Apify ingestion for the two social sources (LIHKG + Naver Finance).

Actor contracts (verified against the public actor pages):

LIHKG (`claude_code_reviewer/lihkg-scraper`), search mode:
  input  mode=search, keywords[], order, dateFrom, maxItems (per keyword)
  output thread_id, title, content, own_text, author, reply_count,
         like_count, dislike_count, created_at, thread_url

Naver (`hgservices/naver-stock-discussion-scraper`):
  input  stocks[], dateFrom (YYYY-MM-DD, Korea time), maxResults (per stock)
  output stockCode, stockName, postId, title, text, writtenAt, author,
         isHolderVerified, views, likes, dislikes, url
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import Config
from ..util import LOG, cache_json, http_json

KST = timezone(timedelta(hours=9))


def _actor_url(actor: str) -> str:
    return f"https://api.apify.com/v2/acts/{actor.replace('/', '~')}/run-sync-get-dataset-items"


def run_actor(actor: str, run_input: dict[str, Any], token: str, *, cache_dir: Path | None = None) -> list[dict]:
    if not token:
        raise RuntimeError("APIFY_TOKEN is not set")
    if cache_dir is not None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = f"apify:{actor}:{day}:{json.dumps(run_input, sort_keys=True)}"
        return cache_json(cache_dir, key, lambda: _call_actor(actor, run_input, token))
    return _call_actor(actor, run_input, token)


def _call_actor(actor: str, run_input: dict[str, Any], token: str) -> list[dict]:
    LOG.info("apify run %s", actor)
    response = http_json(
        "POST",
        _actor_url(actor),
        headers={"Authorization": f"Bearer {token}"},
        payload=run_input,
        timeout=300,
        retries=1,
    )
    if isinstance(response, list):
        return [row for row in response if isinstance(row, dict)]
    if isinstance(response, dict) and "error" in response:
        raise RuntimeError(f"apify actor error: {response['error']}")
    return []


def _keywords_for(config: Config, exchange: str) -> list[str]:
    """Search terms for LIHKG.

    One actor run with every term: `maxItems` is *per keyword*, so the keyword
    count is capped per asset and numeric codes are excluded (searching "700"
    on LIHKG matches noise, not Tencent).
    """
    source = config.sources.get("apify", {}).get("lihkg", {})
    limit = int(source.get("maxKeywordsPerAsset", 3))
    keywords: list[str] = []
    seen: set[str] = set()

    for asset in config.assets_for(exchange):
        ordered = [asset.name]
        ordered += [alias for alias in asset.aliases if alias and not alias.isascii()]
        ordered += [alias for alias in asset.aliases if alias and alias.isascii()]
        picked: list[str] = []
        for term in ordered:
            term = term.strip()
            if len(term) < 2 or term.isdigit():
                continue
            key = term.casefold()
            if key in seen or key in {item.casefold() for item in picked}:
                continue
            picked.append(term)
            if len(picked) >= limit:
                break
        for term in picked:
            seen.add(term.casefold())
            keywords.append(term)
    return keywords


def fetch_lihkg(config: Config, token: str, *, cache_dir: Path | None = None) -> list[dict]:
    source = config.sources.get("apify", {}).get("lihkg", {})
    actor = source.get("actor", "claude_code_reviewer/lihkg-scraper")
    run_input = dict(source.get("input", {}))
    run_input["keywords"] = _keywords_for(config, "HKEX")
    return run_actor(actor, run_input, token, cache_dir=cache_dir)


def fetch_naver(
    config: Config,
    token: str,
    *,
    days: int = 10,
    cache_dir: Path | None = None,
) -> list[dict]:
    source = config.sources.get("apify", {}).get("naver", {})
    actor = source.get("actor", "hgservices/naver-stock-discussion-scraper")
    run_input = dict(source.get("input", {}))
    run_input["stocks"] = [asset.code for asset in config.assets_for("KRX")]
    run_input["dateFrom"] = (datetime.now(KST) - timedelta(days=max(1, days))).strftime("%Y-%m-%d")
    return run_actor(actor, run_input, token, cache_dir=cache_dir)
