"""End-to-end orchestration: ingest -> normalise -> score -> features -> validate -> report."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import AUTHOR_EMAIL, AUTHOR_NAME, PROJECT_NAME, VERSION
from .config import Config
from .features import FEATURE_NAMES, build_features
from .ingest import apify, exa, prices, synthetic, telegram
from .model import evaluate, fit_full
from .models import Bar, News, Post
from .normalize import (
    AliasIndex,
    dedupe_news,
    dedupe_posts,
    normalize_exa,
    normalize_lihkg,
    normalize_naver,
    normalize_telegram,
)
from .report import render_report, write_report
from .sentiment import make_scorer, score_news, score_posts
from .technical import levels_at, position_for
from .util import LOG, ensure_dir, env, iso, write_json, write_jsonl
from .validation import walk_forward

DEMO_DAYS = 10
DEMO_BARS_PER_DAY = 6

# Which social sources feed which exchange. Read back by the report so the
# "two sources per exchange" requirement is visible, not just claimed.
SOURCE_LABELS = {
    "lihkg": "LIHKG",
    "naver": "Naver 종목토론실",
    "telegram": "Telegram",
    "exa": "Exa news",
    "yahoo": "Yahoo Finance bars",
}


@dataclass
class RunResult:
    report_path: Path
    metrics_path: Path
    predictions_path: Path
    manifest_path: Path
    metrics: dict[str, Any]
    manifest: dict[str, Any]


def _synthetic_bundle(config: Config, days: int) -> tuple[list[dict], list[dict], list[dict], list[dict], list[Bar]]:
    data = synthetic.generate(
        config.assets,
        seed=config.seed,
        days=days,
        bars_per_day=DEMO_BARS_PER_DAY,
    )
    return data.lihkg, data.naver, data.telegram, data.exa, data.bars


def _live_bundle(
    config: Config,
    out_dir: Path,
    days: int,
) -> tuple[list[dict], list[dict], list[dict], list[dict], list[Bar]]:
    token = env("APIFY_TOKEN")
    key = env("EXA_API_KEY")
    cache = out_dir / "cache"

    apify.FALLBACKS.clear()
    exa.EXA_FALLBACKS.clear()

    lihkg_raw: list[dict] = []
    naver_raw: list[dict] = []
    telegram_raw: list[dict] = []
    news_raw: list[dict] = []

    if token:
        LOG.info("fetching LIHKG threads (Apify)")
        lihkg_raw = apify.fetch_lihkg(config, token, days=days, cache_dir=cache)
        LOG.info("fetching Naver discussions (Apify)")
        naver_raw = apify.fetch_naver(config, token, days=days, cache_dir=cache)
        LOG.info("fetching Telegram mentions (Apify)")
        telegram_raw = telegram.fetch_all(config, token, days=days, cache_dir=cache)
    else:
        LOG.warning("APIFY_TOKEN missing: social sources skipped, falling back to price+news only")

    if key:
        LOG.info("fetching news (Exa)")
        news_raw = exa.fetch_news(config, key, days=days, cache_dir=cache)
    else:
        LOG.warning("EXA_API_KEY missing: news skipped")

    LOG.info("fetching price bars (Yahoo)")
    bars = prices.fetch_all(config, cache_dir=cache)
    return lihkg_raw, naver_raw, telegram_raw, news_raw, bars


def build_dataset(
    config: Config,
    *,
    mode: str,
    out_dir: Path,
    days: int,
) -> tuple[list[Post], list[News], list[Bar]]:
    if mode == "demo":
        lihkg_raw, naver_raw, telegram_raw, news_raw, bars = _synthetic_bundle(config, days)
    elif mode == "live":
        lihkg_raw, naver_raw, telegram_raw, news_raw, bars = _live_bundle(config, out_dir, days)
    else:
        raise ValueError(f"unknown mode: {mode!r}")

    index = AliasIndex(config.assets)
    posts = (
        normalize_lihkg(lihkg_raw, index)
        + normalize_naver(naver_raw, config, index)
        + normalize_telegram(telegram_raw, config, index)
    )
    news = normalize_exa(news_raw, config, index)
    posts = dedupe_posts(posts)
    news = dedupe_news(news)
    bars = sorted(bars, key=lambda bar: (bar.symbol, bar.ts))
    return posts, news, bars


def _latest_snapshot(
    config: Config,
    bars: list[Bar],
    rows: list,
    fitted,
    posts: list[Post],
    news: list[News],
) -> list[dict]:
    asset_map = config.by_symbol
    bars_by_symbol: dict[str, list[Bar]] = {}
    for bar in bars:
        bars_by_symbol.setdefault(bar.symbol, []).append(bar)

    latest_rows = {row.symbol: row for row in rows if row.target_ret is None}
    items: list[dict] = []
    position_cfg = config.sources.get("position", {})

    sources_by_asset: dict[str, dict[str, int]] = {}
    for post in posts:
        bucket = sources_by_asset.setdefault(post.asset, {})
        bucket[post.source] = bucket.get(post.source, 0) + 1

    news_by_asset: dict[str, int] = {}
    for item in news:
        news_by_asset[item.asset] = news_by_asset.get(item.asset, 0) + 1

    for symbol, row in latest_rows.items():
        asset = asset_map.get(symbol)
        if asset is None:
            continue
        series = sorted(bars_by_symbol.get(symbol, []), key=lambda bar: bar.ts)
        if not series:
            continue

        predicted_ret = fitted.ridge.predict_one(row.x)
        probability = fitted.logistic.predict_proba_one(row.x)

        if predicted_ret > 1e-4:
            direction = "up"
        elif predicted_ret < -1e-4:
            direction = "down"
        else:
            direction = "flat"

        price = series[-1].close
        levels = levels_at(series, len(series) - 1)
        position = position_for(
            price=price,
            levels=levels,
            predicted_ret=predicted_ret,
            probability=probability,
            cfg=position_cfg,
        )

        items.append(
            {
                "symbol": symbol,
                "name": asset.name,
                "exchange": asset.exchange,
                "sector": asset.sector,
                "price": round(price, 4),
                "change": float(row.features.get("ret_1", 0.0)),
                "sentiment": float(row.features.get("sent_eng", 0.0)),
                "sentiment_mean": float(row.features.get("sent_mean", 0.0)),
                "news_sent": float(row.features.get("news_sent", 0.0)),
                "divergence": float(row.features.get("divergence", 0.0)),
                "mentions": int(row.mentions),
                "direction": direction,
                "position": position["position"],
                "entry": position["entry"],
                "stop": position["stop"],
                "target": position["target"],
                "reward_risk": position["reward_risk"],
                "rationale": position["rationale"],
                "pred_ret": predicted_ret,
                "pred_price": round(price * (1.0 + predicted_ret), 4),
                "prob": probability,
                "support": levels.support,
                "resistance": levels.resistance,
                "atr": levels.atr,
                "rsi": levels.rsi,
                "spark": [bar.close for bar in series[-24:]],
                "sources": sources_by_asset.get(symbol, {}),
                "news_count": news_by_asset.get(symbol, 0),
            }
        )

    items.sort(key=lambda item: (item["exchange"], -item["mentions"], item["symbol"]))
    return items


def _write_predictions(path: Path, predictions: list[dict]) -> None:
    fields = [
        "symbol",
        "ts",
        "close",
        "y_dir",
        "y_ret",
        "ridge_ret",
        "ridge_dir",
        "pred_price",
        "actual_price",
        "abs_err",
        "logistic_prob",
        "logistic_dir",
        "majority_dir",
        "momentum_dir",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in predictions:
            close = float(row.get("close") or 0.0)
            pred_price = close * (1.0 + float(row["ridge_ret"]))
            actual_price = close * (1.0 + float(row["y_ret"]))
            writer.writerow(
                {
                    "symbol": row["symbol"],
                    "ts": iso(row["ts"]),
                    "close": f"{close:.6f}",
                    "y_dir": row["y_dir"],
                    "y_ret": f"{row['y_ret']:.8f}",
                    "ridge_ret": f"{row['ridge_ret']:.8f}",
                    "ridge_dir": row["ridge_dir"],
                    "pred_price": f"{pred_price:.6f}",
                    "actual_price": f"{actual_price:.6f}",
                    "abs_err": f"{abs(pred_price - actual_price):.6f}",
                    "logistic_prob": f"{row['logistic_prob']:.6f}",
                    "logistic_dir": row["logistic_dir"],
                    "majority_dir": row["majority_dir"],
                    "momentum_dir": row["momentum_dir"],
                }
            )


def _price_metrics(predictions: list[dict]) -> dict[str, float]:
    """Price-level error, with the persistence baseline beside it.

    The next-bar price is anchored to the current close, so the error is
    dominated by how far the bar moved at all. Quoting MAPE without the
    "assume the price does not move" number makes any model look accurate.
    """
    errors: list[float] = []
    pct_errors: list[float] = []
    squared: list[float] = []
    rel_squared: list[float] = []
    naive_errors: list[float] = []
    naive_pct: list[float] = []
    for row in predictions:
        close = float(row.get("close") or 0.0)
        if close <= 0:
            continue
        pred_price = close * (1.0 + float(row["ridge_ret"]))
        actual_price = close * (1.0 + float(row["y_ret"]))
        error = abs(pred_price - actual_price)
        errors.append(error)
        squared.append(error * error)
        relative = error / actual_price if actual_price else 0.0
        pct_errors.append(relative)
        rel_squared.append(relative * relative)
        naive = abs(close - actual_price)
        naive_errors.append(naive)
        naive_pct.append(naive / actual_price if actual_price else 0.0)
    if not errors:
        return {"n": 0}
    return {
        "n": len(errors),
        # Absolute error is dominated by whichever asset has the largest price
        # (a 400,000-KRW bar next to a 5-HKD one), so the percentage error is
        # the number worth quoting.
        "mae_price": round(sum(errors) / len(errors), 6),
        "rmse_price": round(math.sqrt(sum(squared) / len(squared)), 6),
        "mae_pct": round(100.0 * sum(pct_errors) / len(pct_errors), 4),
        "rmse_pct": round(100.0 * math.sqrt(sum(rel_squared) / len(rel_squared)), 4),
        "mape": round(100.0 * sum(pct_errors) / len(pct_errors), 4),
        "mae_price_naive": round(sum(naive_errors) / len(naive_errors), 6),
        "mape_naive": round(100.0 * sum(naive_pct) / len(naive_pct), 4),
    }


def _source_map(config: Config, posts: list[Post], mode: str) -> dict[str, list[str]]:
    if mode == "demo":
        declared = config.sources.get("social", {}) or {}
        return {exchange: list(declared.get(exchange, [])) for exchange in config.exchanges}
    observed: dict[str, set[str]] = {exchange: set() for exchange in config.exchanges}
    asset_exchange = {asset.symbol: asset.exchange for asset in config.assets}
    for post in posts:
        exchange = asset_exchange.get(post.asset)
        if exchange:
            observed[exchange].add(post.source)
    return {exchange: sorted(found) for exchange, found in observed.items()}


def _window(bars: list[Bar]) -> str:
    stamps = sorted({bar.ts for bar in bars})
    if not stamps:
        return "no bars"
    return f"{stamps[0]:%Y-%m-%d %H:%M} → {stamps[-1]:%Y-%m-%d %H:%M} UTC"


def run_pipeline(
    config: Config,
    *,
    mode: str = "demo",
    out_dir: Path | str = "out",
    days: int = DEMO_DAYS,
) -> RunResult:
    target = Path(out_dir)
    ensure_dir(target)

    posts, news, bars = build_dataset(config, mode=mode, out_dir=target, days=days)
    if not bars:
        raise RuntimeError("no price bars were produced; refusing to train on nothing")
    if not posts and not news:
        LOG.warning("no social posts or news were matched to the asset table; features will be price-only")

    scorer = make_scorer()
    LOG.info("scoring %d posts and %d news docs with %s", len(posts), len(news), scorer.method)
    score_posts(posts, scorer)
    score_news(news, scorer)

    rows = build_features(config.assets, posts, news, bars, bar_minutes=config.bar_minutes)
    if not rows:
        raise RuntimeError("feature construction produced zero rows")

    validation_cfg = config.sources.get("validation", {})
    min_train = int(validation_cfg.get("minTrain", 40))
    embargo = int(validation_cfg.get("embargoBars", 1))
    ridge_lam = float(validation_cfg.get("ridgeLam", 10.0))
    logistic_lam = float(validation_cfg.get("logisticLam", 1.0))
    splits = walk_forward(
        rows,
        min_train=min_train,
        embargo_bars=embargo,
        bar_minutes=config.bar_minutes,
    )
    LOG.info("walk-forward: %d splits over %d feature rows", len(splits), len(rows))
    metrics = evaluate(
        rows,
        splits,
        feature_names=FEATURE_NAMES,
        lam=ridge_lam,
        logistic_lam=logistic_lam,
        seed=config.seed,
    )
    metrics["splits"] = len(splits)

    fitted = fit_full(
        rows,
        feature_names=FEATURE_NAMES,
        lam=ridge_lam,
        logistic_lam=logistic_lam,
    )
    latest = _latest_snapshot(config, bars, rows, fitted, posts, news)
    rendered = {item["symbol"] for item in latest}
    missing = [asset.symbol for asset in config.assets if asset.symbol not in rendered]
    if missing:
        LOG.warning(
            "no feature rows for %d configured symbol(s), so they are absent from the report: %s",
            len(missing), ", ".join(missing),
        )
    price_metrics = _price_metrics(metrics.get("predictions", []))
    source_map = _source_map(config, posts, mode)
    # Actors that failed live and were served from the last successful pull.
    # Recorded rather than hidden: a replayed source is not a fresh source.
    replayed = list(apify.FALLBACKS) + list(exa.EXA_FALLBACKS)

    generated_at = datetime.now(timezone.utc)
    markup = render_report(
        config=config,
        posts=posts,
        news=news,
        latest=latest,
        metrics=metrics,
        price_metrics=price_metrics,
        source_map=source_map,
        source_labels=SOURCE_LABELS,
        mode=mode,
        generated_at=generated_at,
        window=_window(bars),
        replayed=replayed,
    )

    report_path = write_report(target / "report.html", markup)
    metrics_path = write_json(
        target / "metrics.json",
        {
            "n": metrics.get("n", 0),
            "n_direction": metrics.get("n_direction", 0),
            "splits": len(splits),
            "features": list(FEATURE_NAMES),
            "methods": metrics.get("methods", {}),
            "importance": metrics.get("importance", []),
            "price": price_metrics,
            "sources": source_map,
        },
    )
    predictions_path = target / "predictions.csv"
    _write_predictions(predictions_path, metrics.get("predictions", []))

    write_jsonl(target / "posts.jsonl", posts)
    write_jsonl(target / "news.jsonl", news)
    write_jsonl(target / "bars.jsonl", bars)

    manifest = {
        "project": PROJECT_NAME,
        "version": VERSION,
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "mode": mode,
        "generated_at": iso(generated_at),
        "seed": config.seed,
        "days": days,
        "bar_minutes": config.bar_minutes,
        "window": _window(bars),
        "assets": [asset.symbol for asset in config.assets],
        "counts": {
            "posts": len(posts),
            "news": len(news),
            "bars": len(bars),
            "feature_rows": len(rows),
            "splits": len(splits),
            "predictions": metrics.get("n", 0),
            "directional_predictions": metrics.get("n_direction", 0),
        },
        "sources": {
            "social_per_exchange": source_map,
            # What actually produced rows, not what was configured. A live run
            # with no token used to advertise three Apify actors and Exa while
            # carrying zero posts; the manifest is evidence, so it must not lie.
            "social": (
                [f"apify:{name}" for name in sorted({post.source for post in posts})]
                if mode == "live"
                else ["synthetic"]
            ),
            "news": (["exa"] if news else []) if mode == "live" else ["synthetic"],
            "prices": ["yahoo"] if mode == "live" else ["synthetic"],
            "actors": {
                "lihkg": (config.sources.get("apify", {}).get("lihkg", {}) or {}).get("actor", ""),
                "naver": (config.sources.get("apify", {}).get("naver", {}) or {}).get("actor", ""),
                "telegram": (config.sources.get("apify", {}).get("telegram", {}) or {}).get("actor", ""),
            },
        },
        "validation": {"min_train": min_train, "embargo_bars": embargo, "bar_minutes": config.bar_minutes},
        "price_error": price_metrics,
    }

    # Actors that failed live and were served from the last successful pull.
    # Recorded rather than hidden: a replayed source is not a fresh source.
    if replayed:
        manifest["replayed_from_cache"] = replayed
    manifest_path = write_json(target / "manifest.json", manifest)

    return RunResult(
        report_path=report_path,
        metrics_path=metrics_path,
        predictions_path=predictions_path,
        manifest_path=manifest_path,
        metrics=metrics,
        manifest=manifest,
    )
