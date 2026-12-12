"""Normalisation: alias matching, UTC alignment, deduplication."""

from __future__ import annotations

import re
from typing import Any, Iterable

from .config import Config
from .models import Asset, News, Post
from .util import parse_dt, sha256_text


# Characters that turn a bare number into a quantity in HK Chinese text.
MEASURE_WORDS = "呎蚊元年月日萬万倍層樓戶間張隻位名歲次米克噸"


class AliasIndex:
    """Matches asset names, tickers and cashtags in free text."""

    def __init__(self, assets: Iterable[Asset]):
        self._patterns: list[tuple[Asset, re.Pattern[str]]] = []
        for asset in assets:
            alternatives = [self._alias_pattern(alias) for alias in asset.aliases if alias]
            alternatives += [rf"\${re.escape(tag)}(?![A-Za-z0-9])" for tag in asset.cashtags if tag]
            if not alternatives:
                continue
            self._patterns.append((asset, re.compile("|".join(alternatives), re.IGNORECASE)))

    @staticmethod
    def _alias_pattern(alias: str) -> str:
        escaped = re.escape(alias)
        if alias.isdigit():
            # HK Chinese puts a measure word straight after a number, so a bare
            # ticker alias matches quantities: "700呎" is a flat's size and
            # "1299年" is a year. Numbers inside Latin text keep the word
            # boundary they already had.
            return rf"(?<![0-9A-Za-z]){escaped}(?![0-9A-Za-z{MEASURE_WORDS}])"
        if _has_hangul(alias):
            # "삼성" must not match inside "삼성SDI" or "삼성전자": those are
            # different listed companies, and the full form has its own alias.
            return rf"(?<![가-힣A-Za-z0-9]){escaped}(?![가-힣A-Za-z0-9])"
        if alias.isascii():
            return rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])"
        return escaped

    def match(self, text: str) -> list[Asset]:
        if not text:
            return []
        return [asset for asset, pattern in self._patterns if pattern.search(text)]


def _safe_int(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    digits = re.sub(r"[^0-9\-]", "", str(value))
    try:
        return int(digits) if digits not in ("", "-") else 0
    except ValueError:
        return 0


_MAGNITUDE = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def _safe_count(value: Any) -> int:
    """Parse counters that may arrive as ints or as Telegram's "1.2K" strings."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "").replace("\u00a0", "")
    if not text:
        return 0
    match = re.match(r"^(-?\d+(?:\.\d+)?)\s*([kKmMbB])?$", text)
    if match:
        number = float(match.group(1))
        suffix = (match.group(2) or "").lower()
        return int(number * _MAGNITUDE.get(suffix, 1))
    digits = re.sub(r"[^0-9]", "", text)
    return int(digits) if digits else 0


def _channel_info_subscribers(raw: Any) -> int:
    """`channel_info` is a dict on one actor and a description string on another."""
    if isinstance(raw, dict):
        for key in ("subscribers", "subscriberCount", "subscriber_count", "members", "participants"):
            if key in raw and raw[key] not in (None, ""):
                found = _safe_count(raw[key])
                if found:
                    return found
        return 0
    if isinstance(raw, str):
        match = re.search(r"([\d.,]+\s*[kKmMbB]?)\s*(?:subscribers|members|followers)", raw)
        if match:
            return _safe_count(match.group(1))
        match = re.search(r"([\d.,]+\s*[kKmMbB]?)\s*[A-Za-z]", raw)
        if match:
            return _safe_count(match.group(1))
    return 0


def _reaction_total(raw: Any) -> int:
    if isinstance(raw, dict):
        return sum(_safe_count(value) for value in raw.values())
    if isinstance(raw, list):
        total = 0
        for item in raw:
            if isinstance(item, dict):
                total += _safe_count(item.get("count"))
            else:
                total += _safe_count(item)
        return total
    return _safe_count(raw)



def _post_id(raw_id: Any, source: str, text: str, ts: Any, asset: str) -> str:
    if raw_id not in (None, ""):
        return str(raw_id)
    digest = sha256_text(f"{text}|{ts}")[:16]
    return f"{source}:{asset}:{digest}"


def normalize_lihkg(items: Iterable[dict], index: AliasIndex) -> list[Post]:
    posts: list[Post] = []
    for item in items:
        text = str(item.get("own_text") or item.get("content") or item.get("title") or "").strip()
        if len(text) < 2:
            continue
        try:
            created = parse_dt(item.get("created_at") or item.get("createdAt") or item.get("time"))
        except (TypeError, ValueError):
            continue
        for asset in index.match(text):
            posts.append(
                Post(
                    source="lihkg",
                    post_id=_post_id(item.get("thread_id"), "lihkg", text, created, asset.symbol),
                    asset=asset.symbol,
                    created_at=created,
                    text=text,
                    likes=_safe_int(item.get("like_count")),
                    dislikes=_safe_int(item.get("dislike_count")),
                    replies=_safe_int(item.get("reply_count")),
                    author=str(item.get("author") or ""),
                    url=str(item.get("thread_url") or ""),
                    channel="LIHKG",
                )
            )
    return posts


def normalize_naver(items: Iterable[dict], config: Config, index: AliasIndex) -> list[Post]:
    posts: list[Post] = []
    code_map = config.by_code
    for item in items:
        text = str(item.get("text") or item.get("content") or item.get("title") or "").strip()
        if len(text) < 2:
            continue
        try:
            created = parse_dt(item.get("writtenAt") or item.get("created_at") or item.get("time"))
        except (TypeError, ValueError):
            continue
        code = str(item.get("stockCode") or "").strip()
        asset = code_map.get(code)
        candidates = [asset] if asset else index.match(str(item.get("stockName") or "") + " " + text)
        for matched in candidates:
            posts.append(
                Post(
                    source="naver",
                    post_id=_post_id(item.get("postId"), "naver", text, created, matched.symbol),
                    asset=matched.symbol,
                    created_at=created,
                    text=text,
                    likes=_safe_int(item.get("likes")),
                    dislikes=_safe_int(item.get("dislikes")),
                    replies=0,
                    views=_safe_int(item.get("views")),
                    followers=0,
                    author=str(item.get("author") or ""),
                    url=str(item.get("url") or ""),
                    channel="Naver 종목토론실",
                )
            )
    return posts


def normalize_exa(items: Iterable[dict], config: Config, index: AliasIndex) -> list[News]:
    news: list[News] = []
    symbol_map = config.by_symbol
    for item in items:
        title = str(item.get("title") or "").strip()
        body = str(item.get("text") or item.get("summary") or "").strip()
        combined = (title + "\n" + body).strip()
        if len(combined) < 2:
            continue
        try:
            published = parse_dt(item.get("publishedDate") or item.get("published_at") or item.get("date"))
        except (TypeError, ValueError):
            continue
        hint = str(item.get("_asset_hint") or "")
        asset = symbol_map.get(hint)
        candidates = [asset] if asset else index.match(combined)
        for matched in candidates:
            news.append(
                News(
                    asset=matched.symbol,
                    published_at=published,
                    title=title,
                    text=body,
                    url=str(item.get("url") or ""),
                    source="exa",
                )
            )
    return news


def _has_hangul(text: str) -> bool:
    return any("\uac00" <= char <= "\ud7a3" for char in text)


def _term_pattern(term: str) -> re.Pattern[str]:
    """A keyword pattern that cannot run into a longer company name.

    Plain substring matching credited every "삼성SDI" post to Samsung
    Electronics and every "카카오뱅크" post to Kakao Corp; both are separate
    listed companies. A Latin or Hangul keyword now needs a non-word character
    on both sides, so `삼성` matches "삼성 좋다" but not "삼성전자".
    """
    escaped = re.escape(term)
    if _has_hangul(term):
        return re.compile(rf"(?<![가-힣A-Za-z0-9]){escaped}(?![가-힣A-Za-z0-9])", re.IGNORECASE)
    if term.isascii():
        return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.IGNORECASE)
    return re.compile(escaped)


def _keyword_asset_index(config: Config) -> list[tuple[re.Pattern[str], Any]]:
    """Compiled (keyword, asset) patterns used to attribute Telegram posts.

    The keyword actor bills per keyword and reports `matched_keywords`, so the
    exact term that found the post is the most precise attribution available.
    """
    pairs: list[tuple[str, Any]] = []
    for asset in config.assets:
        terms = list(asset.telegram_keywords) or list(asset.aliases)
        for term in terms:
            if term:
                pairs.append((str(term), asset))
    # Longest first, so "삼성전자" wins over "삼성" when both appear.
    pairs.sort(key=lambda pair: len(pair[0]), reverse=True)
    return [(_term_pattern(term), asset) for term, asset in pairs]


def normalize_telegram(
    items: Iterable[dict],
    config: Config,
    index: AliasIndex,
) -> list[Post]:
    """Normalise either supported Telegram actor into `Post` records.

    Field map, keyword actor (`lofomachines/*`):
      text, date, source_name, source_url, view_count, reactions,
      channel_info, matched_keywords, id
    Field map, channel actor (`silentflow/*`):
      text, date, channelTitle, url, views, reactionsCount,
      channelSubscribers, channelUsername, author, id
    """
    pairs = _keyword_asset_index(config)
    posts: list[Post] = []
    for item in items:
        text = str(item.get("text") or item.get("caption") or item.get("message") or "").strip()
        if len(text) < 2:
            continue
        try:
            created = parse_dt(item.get("date") or item.get("datetime") or item.get("published_at"))
        except (TypeError, ValueError):
            continue

        matched_terms = item.get("matched_keywords") or item.get("keywords") or []
        if isinstance(matched_terms, str):
            matched_terms = [matched_terms]
        haystack = " ".join(str(term) for term in matched_terms) + " " + text

        candidates: list[Any] = []
        for pattern, asset in pairs:
            if pattern.search(haystack):
                if asset not in candidates:
                    candidates.append(asset)
        if not candidates:
            candidates = index.match(text)

        channel = str(
            item.get("source_name")
            or item.get("channelTitle")
            or item.get("channelUsername")
            or ""
        )
        followers = _channel_info_subscribers(item.get("channel_info"))
        if not followers:
            followers = _safe_count(item.get("channelSubscribers") or item.get("subscribers"))
        views = _safe_count(item.get("view_count") or item.get("views"))
        likes = _reaction_total(item.get("reactions"))
        if not likes:
            likes = _safe_count(item.get("reactionsCount") or item.get("likes"))
        url = str(item.get("source_url") or item.get("url") or "")

        for matched in candidates:
            posts.append(
                Post(
                    source="telegram",
                    post_id=_post_id(item.get("id") or item.get("messageId"), "telegram", text, created, matched.symbol),
                    asset=matched.symbol,
                    created_at=created,
                    text=text,
                    likes=likes,
                    reposts=_safe_count(item.get("forwards") or item.get("forwardCount")),
                    views=views,
                    followers=followers,
                    author=str(item.get("author") or item.get("sender") or channel),
                    url=url,
                    channel=channel,
                )
            )
    return posts


def dedupe_posts(posts: Iterable[Post]) -> list[Post]:
    seen: set[tuple[str, str, str]] = set()
    kept: list[Post] = []
    for post in posts:
        key = (post.source, post.post_id, post.asset)
        if key in seen:
            continue
        seen.add(key)
        kept.append(post)
    kept.sort(key=lambda post: post.created_at)
    return kept


def dedupe_news(news: Iterable[News]) -> list[News]:
    seen: set[tuple[str, str, str]] = set()
    kept: list[News] = []
    for item in news:
        key = (item.asset, item.url, item.title)
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    kept.sort(key=lambda item: item.published_at)
    return kept
