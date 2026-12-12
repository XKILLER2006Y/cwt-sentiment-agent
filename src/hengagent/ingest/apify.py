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
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import Config
from ..util import LOG, cache_json, http_json, latest_cached

KST = timezone(timedelta(hours=9))
APIFY_API = "https://api.apify.com/v2"

# Actors whose live call failed and whose last cached pull was replayed instead.
# The pipeline copies this into the manifest so the report can disclose it.
FALLBACKS: list[str] = []

# Run states. Everything else (READY, RUNNING, ABORTING, TIMING-OUT) is a reason
# to keep polling rather than to fail.
_OK_STATES = {"SUCCEEDED"}
_BAD_STATES = {"FAILED", "ABORTED", "TIMED-OUT"}


def _actor_url(actor: str) -> str:
    """Start-run endpoint. Asynchronous — see `_call_actor` for why."""
    return f"{APIFY_API}/acts/{actor.replace('/', '~')}/runs"


def run_actor(
    actor: str,
    run_input: dict[str, Any],
    token: str,
    *,
    cache_dir: Path | None = None,
    stream: str = "",
) -> list[dict]:
    """Run an actor, or replay its last successful pull if the call fails.

    `stream` disambiguates callers that share one actor but fetch different
    slices (Telegram is queried once per exchange), so a replay returns the rows
    from the same stream rather than whichever run happened last.
    """
    if not token:
        raise RuntimeError("APIFY_TOKEN is not set")
    if cache_dir is None:
        return _call_actor(actor, run_input, token)

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"apify:{actor}:{stream}:{day}:{json.dumps(run_input, sort_keys=True)}"
    label = f"apify:{actor}:{stream}" if stream else f"apify:{actor}"
    try:
        return cache_json(
            cache_dir,
            key,
            lambda: _call_actor(actor, run_input, token),
            label=label,
        )
    except (RuntimeError, OSError) as exc:
        # A paid source that is out of credit or drops the connection must not
        # sink a run whose other sources already succeeded. Replay what that
        # actor last returned, and record it so the report can say so.
        replay = latest_cached(cache_dir, label)
        if replay is None:
            raise
        path, rows = replay
        rows = rows if isinstance(rows, list) else []
        try:
            age_days = max(0.0, (time.time() - path.stat().st_mtime) / 86400.0)
        except OSError:
            age_days = 0.0
        FALLBACKS.append(
            f"{actor}{':' + stream if stream else ''} "
            f"({len(rows)} rows from {path.name}, {age_days:.1f}d old)"
        )
        LOG.warning(
            "apify %s failed (%s); replaying %d cached rows instead",
            actor, exc, len(rows),
        )
        return rows


def _call_actor(actor: str, run_input: dict[str, Any], token: str) -> list[dict]:
    """Start an actor run, wait for it, download the dataset.

    Deliberately *not* `run-sync-get-dataset-items`. That endpoint has to hold a
    single HTTP connection open for the entire run; a 15-keyword Telegram search
    outlives the plaintext connection, which closes mid-run with "Remote end
    closed connection without response" and throws away an actor run that was
    already paid for. Start, poll, then download uses short requests that cannot
    be truncated that way.
    """
    LOG.info("apify run %s", actor)
    run = _start_run(actor, run_input, token)

    if isinstance(run, list):
        # Some deployments answer the start call with dataset rows directly.
        return [row for row in run if isinstance(row, dict)]
    if not run:
        return []

    dataset_id = str(run.get("defaultDatasetId") or "")
    status = str(run.get("status") or "")
    if run.get("id") and status not in _OK_STATES:
        run = _await_run(str(run["id"]), token, label=actor)
        dataset_id = str(run.get("defaultDatasetId") or dataset_id)

    if not dataset_id:
        LOG.warning("apify run for %s produced no dataset", actor)
        return []
    return _dataset_items(dataset_id, token)


def _start_run(actor: str, run_input: dict[str, Any], token: str) -> dict[str, Any] | list[Any]:
    # No retry on purpose. This POST creates a billable run, so a retry after a
    # timeout or a 5xx can start (and bill) a second one whose dataset nobody
    # reads. A lost start costs nothing; a duplicate start costs money.
    response = http_json(
        "POST",
        _actor_url(actor),
        headers={"Authorization": f"Bearer {token}"},
        payload=run_input,
        timeout=120,
        retries=0,
    )
    if isinstance(response, list):
        return response
    if isinstance(response, dict):
        if "error" in response:
            raise RuntimeError(f"apify actor error: {response['error']}")
        data = response.get("data")
        if isinstance(data, dict):
            return data
        if "id" in response or "defaultDatasetId" in response:
            return response
    return {}


def _await_run(
    run_id: str,
    token: str,
    *,
    label: str = "",
    timeout_s: float = 1800.0,
    interval_s: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last = "unknown"
    while True:
        response = http_json(
            "GET",
            f"{APIFY_API}/actor-runs/{run_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
            retries=2,
        )
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, dict):
            data = response if isinstance(response, dict) else {}
        last = str(data.get("status") or "") or "unknown"
        if last in _OK_STATES:
            return data
        if last in _BAD_STATES:
            raise RuntimeError(f"apify run {run_id} for {label} ended {last}")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"apify run {run_id} for {label} still {last} after {timeout_s:.0f}s")
        time.sleep(interval_s)


def _dataset_items(dataset_id: str, token: str) -> list[dict]:
    response = http_json(
        "GET",
        f"{APIFY_API}/datasets/{dataset_id}/items?clean=true&format=json",
        headers={"Authorization": f"Bearer {token}"},
        timeout=180,
        retries=3,
    )
    if isinstance(response, list):
        return [row for row in response if isinstance(row, dict)]
    if isinstance(response, dict) and "error" in response:
        raise RuntimeError(f"apify dataset error: {response['error']}")
    return []


def _keywords_for(config: Config, exchange: str) -> list[str]:
    """Search terms for LIHKG, ordered by how likely a poster is to type them.

    LIHKG's `search` mode is a substring match over thread titles, which makes
    formal company names close to useless: over ten days "騰訊控股" and "Tencent
    Holdings" match nothing, while "港股" and "巴巴" match freely. So the query is
    a broad HK market vocabulary — which is what people actually post — plus the
    short local-language forms of each ticker. Attribution is unaffected, because
    the alias index scans the whole post body, not the search terms.

    Numeric-only terms are dropped: "700" matches "7000客戶" and "700呎", not
    Tencent. `maxItems` is per keyword, so the per-asset count is capped.
    """
    source = config.sources.get("apify", {}).get("lihkg", {})
    limit = int(source.get("maxKeywordsPerAsset", 3))
    keywords: list[str] = []
    seen: set[str] = set()

    for term in source.get("marketKeywords") or []:
        term = str(term).strip()
        if len(term) < 2 or term.isdigit() or term.casefold() in seen:
            continue
        seen.add(term.casefold())
        keywords.append(term)

    for asset in config.assets_for(exchange):
        aliases = [alias.strip() for alias in asset.aliases if alias and alias.strip()]
        local = sorted((a for a in aliases if not a.isascii()), key=lambda a: (len(a), a))
        latin = [a for a in aliases if a.isascii()]
        ordered = local + [asset.name] + latin

        picked: list[str] = []
        for term in ordered:
            term = term.strip() if isinstance(term, str) else ""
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


def fetch_lihkg(
    config: Config,
    token: str,
    *,
    days: int = 10,
    cache_dir: Path | None = None,
) -> list[dict]:
    source = config.sources.get("apify", {}).get("lihkg", {})
    actor = source.get("actor", "claude_code_reviewer/lihkg-scraper")
    run_input = dict(source.get("input", {}))
    run_input["keywords"] = _keywords_for(config, "HKEX")
    # The actor accepts a relative span only (an ISO date or an omission is a
    # 400). Without this the CLI's --days applied to every source but this one,
    # while the manifest recorded a single window for all of them.
    if days:
        run_input["dateFrom"] = f"{max(1, days)}d"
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
