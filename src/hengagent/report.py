"""Self-contained HTML report with a visible author watermark.

Every section maps to a line in the brief:
  coverage     -> "2 different sources per exchange"
  ranked table -> "sorting tickers by social mentions / sentiment score and direction"
  signal table -> "sentiment, direction, position, support/resistance"
  validation   -> "predict the price on n+1 and check your results"
"""

from __future__ import annotations

import hashlib
import html
from datetime import datetime, timezone
from pathlib import Path

from . import AUTHOR_EMAIL, AUTHOR_NAME, PROJECT_NAME, VERSION
from . import charts, watermark
from .config import Config
from .report_assets import CSS, SORT_JS, THEME_JS

# Below this many posts a source is technically present and statistically useless.
# The coverage panel says so instead of showing a green tick that overstates it.
THIN_SOURCE_POSTS = 25


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def _money(value: float) -> str:
    if abs(value) >= 1000:
        return f"{value:,.2f}"
    if abs(value) >= 1:
        return f"{value:,.2f}"
    return f"{value:,.4f}"


def _source_summary(sources: dict[str, int], labels: dict[str, str]) -> str:
    if not sources:
        return '<span class="muted">—</span>'
    parts = [f"{labels.get(key, key)} {value}" for key, value in sorted(sources.items(), key=lambda p: -p[1])]
    return " · ".join(parts)


def _row(item: dict, labels: dict[str, str]) -> str:
    direction = item.get("direction", "flat")
    position = item.get("position", "flat")
    badge = "up" if direction == "up" else "down" if direction == "down" else "flat"
    arrow = "▲" if direction == "up" else "▼" if direction == "down" else "•"
    change = float(item.get("change", 0.0))
    change_class = "pos" if change >= 0 else "neg"
    pred_bps = float(item.get("pred_ret", 0.0)) * 10000.0
    pred_price = float(item.get("pred_price", 0.0))
    price = float(item.get("price", 0.0))
    drift = (pred_price / price - 1.0) if price else 0.0
    shares = item.get("sources", {}) or {}
    return (
        f'<tr data-symbol="{_esc(item["symbol"])}" '
        f'data-mentions="{int(item.get("mentions", 0))}" '
        f'data-sentiment="{float(item.get("sentiment", 0.0)):.6f}" '
        f'data-direction="{"1" if direction == "up" else "-1" if direction == "down" else "0"}">'
        f'<td><div class="ticker">{_esc(item["symbol"])}</div>'
        f'<div class="name">{_esc(item["name"])}</div></td>'
        f'<td class="num">{_money(price)}</td>'
        f'<td class="num {change_class}">{change * 100:+.2f}%</td>'
        f"<td>{charts.sentiment_bar(float(item.get('sentiment', 0.0)))}</td>"
        f'<td class="num">{int(item.get("mentions", 0))}'
        f'<div class="name">{_esc(_source_summary(shares, labels))}</div></td>'
        f'<td><span class="badge {badge}">{arrow} {_esc(direction)}</span></td>'
        f'<td><span class="badge {"long" if position == "long" else "short" if position == "short" else "flat"}">'
        f"{_esc(position)}</span></td>"
        f'<td class="num">{_money(pred_price)}<div class="name">{drift * 100:+.2f}%</div></td>'
        f'<td class="num">{charts.gauge(float(item.get("prob", 0.5)))}</td>'
        f'<td>{charts.sparkline(item.get("spark", []), show_band=True)}</td>'
        "</tr>"
    )


def _exchange_table(exchange: str, items: list[dict], labels: dict[str, str]) -> str:
    if not items:
        return ""
    table_id = f"tbl-{_esc(exchange.lower())}"
    rows = "".join(_row(item, labels) for item in items)
    return (
        f'<div data-table-group data-exchange="{_esc(exchange)}">'
        '<div class="toolbar"><span>Sort</span>'
        f'<button type="button" data-key="mentions" data-dir="-1" aria-pressed="true">mentions</button>'
        f'<button type="button" data-key="sentiment" data-dir="-1" aria-pressed="false">sentiment</button>'
        f'<button type="button" data-key="direction" data-dir="-1" aria-pressed="false">direction</button>'
        f'<span class="muted" data-live aria-live="polite">sorted by mentions</span>'
        "</div>"
        '<div class="tbl-wrap">'
        f'<table id="{table_id}"><thead><tr>'
        '<th scope="col">Ticker</th><th scope="col" class="num">Price</th>'
        '<th scope="col" class="num">Bar chg</th><th scope="col">Sentiment</th>'
        '<th scope="col" class="num">Mentions</th><th scope="col">Direction</th>'
        '<th scope="col">Position</th><th scope="col" class="num">Pred n+1</th>'
        '<th scope="col" class="num">P(up)</th><th scope="col">Trend</th>'
        f"</tr></thead><tbody>{rows}</tbody></table></div></div>"
    )


def _signal_table(items: list[dict]) -> str:
    active = [item for item in items if item.get("position") != "flat"]
    target = active or items
    if not target:
        return '<p class="muted">No assets in the window.</p>'
    rows = []
    for item in target:
        level = "flat"
        if item.get("position") == "long":
            level = "long"
        elif item.get("position") == "short":
            level = "short"
        entry = item.get("entry") or 0.0
        stop = item.get("stop") or 0.0
        take = item.get("target") or 0.0
        rows.append(
            "<tr>"
            f'<td><div class="ticker">{_esc(item["symbol"])}</div>'
            f'<div class="name">{_esc(item["name"])}</div></td>'
            f'<td><span class="badge {level}">{_esc(item.get("position", "flat"))}</span></td>'
            f'<td class="num">{_money(float(item.get("support", 0.0)))}</td>'
            f'<td class="num">{_money(float(item.get("resistance", 0.0)))}</td>'
            f'<td class="num">{_money(float(item.get("atr", 0.0)))}</td>'
            f'<td class="num">{float(item.get("rsi", 50.0)):.0f}</td>'
            f'<td class="num">{_money(float(entry))}</td>'
            f'<td class="num">{_money(float(stop))}</td>'
            f'<td class="num">{_money(float(take))}</td>'
            f'<td class="num">{float(item.get("reward_risk", 0.0)):.2f}</td>'
            f'<td class="name">{_esc(item.get("rationale", ""))}</td>'
            "</tr>"
        )
    return (
        "<table><thead><tr>"
        "<th scope='col'>Ticker</th><th scope='col'>Position</th>"
        "<th scope='col' class='num'>Support</th><th scope='col' class='num'>Resistance</th>"
        "<th scope='col' class='num'>ATR</th><th scope='col' class='num'>RSI</th>"
        "<th scope='col' class='num'>Entry</th><th scope='col' class='num'>Stop</th>"
        "<th scope='col' class='num'>Target</th><th scope='col' class='num'>R:R</th>"
        "<th scope='col'>Why</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def _metrics_table(metrics: dict) -> str:
    methods = metrics.get("methods", {})
    if not methods:
        return "<p class='muted'>No walk-forward predictions were produced.</p>"
    labels = [
        ("logistic", "Logistic direction model", True),
        ("ridge", "Ridge return model", False),
        ("majority", "Baseline: majority class", False),
        ("momentum", "Baseline: momentum", False),
        ("always_long", "Baseline: always long", False),
    ]
    rows = []
    for key, label, show_ci in labels:
        summary = methods.get(key)
        if not summary:
            continue
        mae_text = f"{summary['mae']:.5f}" if "mae" in summary else "—"
        ic_text = f"{summary['ic']:+.3f}" if "ic" in summary else "—"
        band = (
            charts.confidence_band(summary["ci_low"], summary["ci_high"], summary["accuracy"])
            + f' <span class="num-soft">{summary["ci_low"] * 100:.1f}–{summary["ci_high"] * 100:.1f}%</span>'
            if show_ci
            else f'<span class="muted">{summary["ci_low"] * 100:.1f}–{summary["ci_high"] * 100:.1f}%</span>'
        )
        style = ' style="font-weight:600"' if key in ("logistic", "ridge") else ""
        rows.append(
            f"<tr{style}>"
            f"<td>{_esc(label)}</td>"
            f'<td class="num">{summary["n"]}</td>'
            f'<td class="num">{summary["accuracy"] * 100:.1f}%</td>'
            f'<td class="num">{summary["balanced_accuracy"] * 100:.1f}%</td>'
            f'<td class="num">{band}</td>'
            f'<td class="num">{mae_text}</td>'
            f'<td class="num">{ic_text}</td>'
            "</tr>"
        )
    return (
        "<table class='metrics'><thead><tr>"
        "<th scope='col'>Method</th><th scope='col' class='num'>n</th>"
        "<th scope='col' class='num'>Direction acc.</th>"
        "<th scope='col' class='num'>Balanced acc.</th>"
        "<th scope='col' class='num'>95% CI</th><th scope='col' class='num'>MAE</th>"
        "<th scope='col' class='num'>IC</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )


def _coverage_panel(exchange: str, items: list[dict], source_map: dict[str, list[str]],
                    labels: dict[str, str]) -> str:
    counts: dict[str, int] = {}
    for item in items:
        for key, value in (item.get("sources") or {}).items():
            counts[key] = counts.get(key, 0) + value
    observed = sorted(counts)
    required = source_map.get(exchange, [])
    covered = [name for name in required if name in observed]
    checks = []
    # "Present" and "carrying a signal" are different claims. Five posts next to
    # three hundred satisfies the brief's two-source rule on paper and means
    # nothing statistically, so say which one it is.
    thin = [name for name in covered if counts.get(name, 0) < THIN_SOURCE_POSTS]
    if len(covered) >= 2 and thin:
        detail = ", ".join(f"{_esc(labels.get(n, n))} {counts.get(n, 0)}" for n in thin)
        checks.append(f'<span class="check warn">2 sources present, thin: {detail}</span>')
    elif len(covered) >= 2:
        checks.append(f'<span class="check ok">✓ {len(covered)} social sources present</span>')
    elif len(covered) == 1:
        checks.append('<span class="check warn">1 social source present</span>')
    else:
        checks.append('<span class="check warn">social coverage not observed in this run</span>')
    for name in required:
        state = "ok" if name in observed else "warn"
        mark = "✓" if name in observed else "·"
        checks.append(f'<span class="check {state}">{mark} {_esc(labels.get(name, name))}</span>')
    total_posts = sum(counts.values())
    return (
        '<div class="panel">'
        f"<h3>{_esc(exchange)} — {total_posts:,} matched social posts</h3>"
        + charts.coverage_bars(counts, labels)
        + f'<div class="checks">{"".join(checks)}</div>'
        "</div>"
    )


def _evidence_table(posts: list, limit: int = 8) -> str:
    if not posts:
        return '<p class="muted">No social posts in this run.</p>'
    # Rank within each source, then interleave, so one high-reach source cannot
    # fill every row and hide the other source's evidence.
    buckets: dict[str, list] = {}
    for post in sorted(posts, key=lambda p: p.likes + p.views + p.followers, reverse=True):
        buckets.setdefault(post.source, []).append(post)
    per_source = max(1, limit // max(1, len(buckets)))
    chosen: list = []
    for name in sorted(buckets):
        chosen.extend(buckets[name][:per_source])
    if len(chosen) < limit:
        seen = {id(post) for post in chosen}
        for post in sorted(posts, key=lambda p: p.likes + p.views + p.followers, reverse=True):
            if len(chosen) >= limit:
                break
            if id(post) not in seen:
                chosen.append(post)
    chosen.sort(key=lambda post: post.likes + post.views + post.followers, reverse=True)
    ranked = chosen[:limit]
    rows = []
    for post in ranked:
        label = post.label or "neutral"
        css = "pos" if (post.score or 0) > 0.05 else "neg" if (post.score or 0) < -0.05 else "muted"
        text = (post.text or "").replace("\n", " ")
        if len(text) > 150:
            text = text[:147] + "…"
        reach = f"{post.followers:,}" if post.followers else "—"
        rows.append(
            "<tr>"
            f'<td><span class="badge flat">{_esc(post.source)}</span></td>'
            f'<td><div class="ticker">{_esc(post.asset)}</div>'
            f'<div class="name">{_esc(post.created_at.strftime("%Y-%m-%d %H:%M"))} UTC</div></td>'
            f'<td class="name">{_esc(text)}</td>'
            f'<td class="num">{f"{post.likes:,}" if post.likes else "—"}</td>'
            f'<td class="num">{f"{post.views:,}" if post.views else "—"}</td>'
            f'<td class="num">{reach}</td>'
            f'<td class="num {css}">{(post.score or 0):+.2f}</td>'
            f'<td><span class="badge {"up" if label == "positive" else "down" if label == "negative" else "flat"}">'
            f"{_esc(label)}</span></td>"
            "</tr>"
        )
    return (
        "<table><thead><tr><th scope='col'>Source</th><th scope='col'>Asset / time</th>"
        "<th scope='col'>Text</th><th scope='col' class='num'>Likes</th>"
        "<th scope='col' class='num'>Views</th><th scope='col' class='num'>Followers</th>"
        "<th scope='col' class='num'>Score</th><th scope='col'>Label</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def render_report(
    *,
    config: Config,
    posts: list,
    news: list,
    latest: list[dict],
    metrics: dict,
    price_metrics: dict | None = None,
    source_map: dict[str, list[str]] | None = None,
    source_labels: dict[str, str] | None = None,
    mode: str,
    generated_at: datetime | None = None,
    window: str = "",
    replayed: list[str] | None = None,
) -> str:
    stamp = (generated_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    labels = source_labels or {}
    source_map = source_map or {}
    price_metrics = price_metrics or {}

    # A symbol whose bars never arrived is silently absent from the table, so the
    # card has to count what was rendered, not what was configured.
    shown_assets = len(latest) or len(config.assets)
    if shown_assets == len(config.assets):
        per_exchange = len(config.assets) // max(1, len(config.exchanges))
        asset_hint = f"{len(config.exchanges)} exchanges × {per_exchange}"
    else:
        asset_hint = f"{shown_assets} of {len(config.assets)} configured — one symbol has no bars"

    replay_note = ""
    if replayed:
        replay_note = (
            '<p class="lede"><b>Served from cache.</b> '
            + _esc("; ".join(replayed))
            + " — these sources returned no fresh rows for this run, so the figures"
            " below replay their last successful pull.</p>"
        )

    sources: dict[str, int] = {}
    for post in posts:
        sources[post.source] = sources.get(post.source, 0) + 1
    source_text = " · ".join(f"{labels.get(key, key)}: {value}" for key, value in sorted(sources.items())) or "none"
    followers_known = sum(1 for post in posts if post.followers > 0)

    methods = metrics.get("methods", {})
    headline = methods.get("logistic") or {}
    ridge = methods.get("ridge") or {}
    baseline = methods.get("majority") or {}
    accuracy_text = _pct(headline.get("accuracy", 0.0)) if headline else "—"
    baseline_text = _pct(baseline.get("accuracy", 0.0)) if baseline else "—"
    ic_text = f"{ridge.get('ic', 0.0):+.3f}" if "ic" in ridge else "—"
    lift = (headline.get("accuracy", 0.0) - baseline.get("accuracy", 0.0)) * 100.0 if headline and baseline else 0.0

    exchange_sections = []
    coverage_panels = []
    for exchange in config.exchanges:
        items = [item for item in latest if item["exchange"] == exchange]
        items.sort(key=lambda item: (-int(item.get("mentions", 0)), item["symbol"]))
        if not items:
            continue
        coverage_panels.append(_coverage_panel(exchange, items, source_map, labels))
        exchange_sections.append(
            f"<h3>{_esc(exchange)} — ranked by social mentions</h3>"
            + _exchange_table(exchange, items, labels)
        )

    predictions = metrics.get("predictions", [])
    strategy = [
        (1.0 if row["ridge_ret"] > 0 else -1.0) * float(row["y_ret"])
        for row in predictions
        if float(row.get("y_ret") or 0.0) != 0.0
    ]
    truth = [row["y_dir"] for row in predictions]
    guesses = [row["logistic_dir"] for row in predictions]
    pred_rets = [float(row["ridge_ret"]) for row in predictions]
    real_rets = [float(row["y_ret"]) for row in predictions]

    banner = ""
    if mode == "demo":
        banner = (
            '<div class="banner"><b>DEMO / SYNTHETIC DATA.</b> Every number below comes from the '
            "deterministic fixture generator, not from a market. That fixture deliberately plants a weak "
            "sentiment-to-next-bar signal so the alignment, the two-source coverage and the walk-forward "
            "logic can be verified end to end without spending API credit. The demo accuracy and return "
            "figures are therefore a proof of machinery, not a performance claim. Run "
            "<code>python run.py run</code> with Apify and Exa tokens for live output.</div>"
        )
    elif mode == "live":
        banner = (
            '<div class="banner live"><b>LIVE RUN.</b> Social posts from Apify (LIHKG, Naver, Telegram), '
            "news from Exa, prices from Yahoo Finance. Sentiment is scored by the method recorded in the "
            "manifest.</div>"
        )

    price_cards = ""
    if price_metrics.get("n"):
        price_cards = (
            f'<div class="card"><div class="label">Next-bar price error</div>'
            f'<div class="value">{price_metrics.get("mae_pct", 0):.3f}%</div>'
            f'<div class="hint">mean absolute error, as a share of the price</div></div>'
            f'<div class="card"><div class="label">MAPE</div>'
            f'<div class="value">{price_metrics.get("mape", 0):.3f}%</div>'
            f'<div class="hint">vs {price_metrics.get("mape_naive", 0):.3f}% if the price never moved</div></div>'
        )

    return f"""<!DOCTYPE html>
<html lang="en" data-author="{_esc(AUTHOR_NAME)}" data-author-email="{_esc(AUTHOR_EMAIL)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{_esc(PROJECT_NAME)} — {_esc(AUTHOR_NAME)}</title>
<meta name="author" content="{_esc(f'{AUTHOR_NAME} <{AUTHOR_EMAIL}>')}">
<meta name="copyright" content="{_esc(f'{AUTHOR_NAME} · {AUTHOR_EMAIL}')}">
<meta name="description" content="Sentiment-driven next-bar price prediction for five HKEX and five KRX assets, validated out of sample.">
<meta name="generator" content="{_esc(PROJECT_NAME)} {VERSION}">
<!-- {_esc(f'© {AUTHOR_NAME} · {AUTHOR_EMAIL}')} -->
<style>{CSS}</style>
</head>
<body>
{watermark.markup()}
<div class="page">
<header class="masthead">
  <div class="brand">
    <div class="mark" aria-hidden="true">CW</div>
    <div>
      <div class="eyebrow">CrowdWisdomTrading · intern assessment</div>
      <h1>{_esc(PROJECT_NAME)}</h1>
      <div class="sub">HKEX + KRX · five assets each · two social sources per exchange ·
        {_esc(window or "10-day window")} · 60-minute bars · next-bar price prediction</div>
    </div>
  </div>
  <div class="author">
    <b>{_esc(AUTHOR_NAME)}</b><br>{_esc(AUTHOR_EMAIL)}
    <div class="stamp">generated {stamp.strftime("%Y-%m-%d %H:%M UTC")} · v{_esc(VERSION)}</div>
    <button type="button" class="icon-btn" id="theme-toggle" aria-pressed="false"
            title="Switch to dark theme" aria-label="Switch to dark theme">
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.6"/>
        <path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>
      </svg>
    </button>
  </div>
</header>
<nav class="rail" aria-label="Report sections">
  <a href="#coverage">Coverage</a>
  <a href="#ranked">Ranked</a>
  <a href="#signals">Signals</a>
  <a href="#validation">Validation</a>
  <a href="#evidence">Evidence</a>
  <a href="#method">Method</a>
  <span class="mode">{"demo · synthetic" if mode == "demo" else "live run"}</span>
</nav>
{banner}
<div class="cards">
  <div class="card"><div class="label">Assets</div><div class="value">{shown_assets}</div><div class="hint">{_esc(asset_hint)}</div></div>
  <div class="card"><div class="label">Social posts</div><div class="value">{len(posts):,}</div><div class="hint">{_esc(source_text)}</div></div>
  <div class="card"><div class="label">News docs</div><div class="value">{len(news):,}</div><div class="hint">{_esc("Exa news search" if mode == "live" else "synthetic news fixture")}</div></div>
  <div class="card {'good' if lift > 0 else 'bad'}"><div class="label">Direction accuracy</div><div class="value">{accuracy_text}</div><div class="hint">majority baseline {baseline_text} · {lift:+.1f} pts</div></div>
  <div class="card"><div class="label">Spearman IC</div><div class="value">{ic_text}</div><div class="hint">predicted vs realised return</div></div>
  <div class="card"><div class="label">Out-of-sample n</div><div class="value">{metrics.get("n", 0):,}</div><div class="hint">{metrics.get("splits", 0)} splits · {metrics.get("n_direction") or metrics.get("n", 0):,} directional</div></div>
  <div class="card"><div class="label">Reach captured</div><div class="value">{followers_known:,}</div><div class="hint">posts carrying an author/channel follower count</div></div>
  {price_cards}
</div>

<div class="sec" id="coverage"><span class="n">01</span><h2>Source coverage</h2><span class="tag">two per exchange</span></div>
<p class="lede">The brief requires two different social sources for each exchange. HKEX reads LIHKG and
Telegram; KRX reads Naver Finance discussion boards and Telegram. The counts below are posts that both
matched an asset and carried a usable timestamp, so a zero here is a real coverage gap, not a rendering
choice.</p>
{replay_note}
<div class="grid3">{"".join(coverage_panels)}</div>

<div class="sec" id="ranked"><span class="n">02</span><h2>Ranked snapshot</h2><span class="tag">sortable</span></div>
<p class="lede">Latest bar per asset. Sort by mentions, sentiment or direction inside each exchange;
the default order is mentions, descending. "Pred n+1" is the model's next-bar price and the figure under
it is the implied move from the current close.</p>
<div class="legend">
  <span><b>Sentiment</b> −1 to +1, engagement-weighted</span>
  <span><b>P(up)</b> logistic probability the next bar closes higher</span>
  <span><b>Position</b> flat unless probability and expected return agree</span>
</div>
{"".join(exchange_sections)}

<div class="sec" id="signals"><span class="n">03</span><h2>Signals, levels and sizing</h2></div>
<p class="lede">Support and resistance blend fractal swing points, volume-profile high-volume nodes and
floor pivots, clustered at half an ATR so the table shows defensible prices rather than a dozen that
disagree. Positions stay flat unless both the probability and the expected return clear a threshold;
stops sit one ATR away, targets two.</p>
<div class="tbl-wrap">{_signal_table(latest)}</div>

<div class="sec" id="validation"><span class="n">04</span><h2>Prediction check</h2><span class="tag">out of sample</span></div>
<p class="lede">Chronological walk-forward: each prediction comes from a model trained only on earlier
bars, with a one-bar embargo so a t+1 target cannot leak into training. Metrics carry 95% bootstrap
confidence intervals over the out-of-sample predictions.</p>
<div class="tbl-wrap">{_metrics_table(metrics)}</div>
<div class="grid2" style="margin-top:16px">
  <div class="panel">
    <h3>Cumulative signed return</h3>
    <p class="muted">Running sum of the {len(strategy):,} out-of-sample signed next-bar returns, in basis
    points. Predictions are pooled across assets, so this checks that the sign has skill; it is not the
    return of a tradable book. Gross of fees and slippage.</p>
    {charts.equity_curve(strategy)}
  </div>
  <div class="panel">
    <h3>Predicted vs realised</h3>
    <p class="muted">Each dot is one prediction. The dashed diagonal is a perfect forecast, so a cloud
    stretched along it means rank skill; a flat blob means none.</p>
    {charts.scatter(pred_rets, real_rets)}
  </div>
</div>
<div class="grid2" style="margin-top:16px">
  <div class="panel">
    <h3>Direction confusion</h3>
    {charts.confusion_matrix(truth, guesses)}
  </div>
  <div class="panel">
    <h3>What the model is using</h3>
    <p class="muted" style="margin-top:-4px">Ridge weight per 1 SD, in basis points of next-bar return.</p>
    {charts.horizontal_weights(metrics.get("importance", []))}
  </div>
</div>

<div class="sec" id="evidence"><span class="n">05</span><h2>Evidence</h2><span class="tag">top engagement</span></div>
<p class="lede">The highest-engagement matched posts, so the sentiment numbers above can be traced back to
text. Follower counts exist only where the source exposes them, which is why Telegram — and not LIHKG or
Naver — carries that column.</p>
<div class="tbl-wrap">{_evidence_table(posts)}</div>

<div class="sec" id="method"><span class="n">06</span><h2>Method</h2></div>
<div class="method">
<ol>
  <li><b>Ingest.</b> Apify actors for LIHKG, Naver Finance discussion boards and Telegram keyword search;
      Exa for news; Yahoo Finance chart v8 for 60-minute bars. Every response is cached by UTC day.</li>
  <li><b>Normalise.</b> Timestamps parsed to UTC, tickers matched on name, local-language alias and cashtag,
      duplicates collapsed per source.</li>
  <li><b>Score.</b> Deterministic en / zh-HK / ko finance lexicon with clause negation, or an
      OpenAI-compatible LLM scorer when keys are present, with the lexicon as fallback.</li>
  <li><b>Align.</b> Each post or news item lands in the bar whose window contains its UTC timestamp.
      Features for bar t use nothing after bar t.</li>
  <li><b>Model.</b> Ridge for next-bar return, logistic for direction, both refit per walk-forward fold.</li>
  <li><b>Report.</b> This file: ranked tables, coverage, levels, positions and the out-of-sample check.</li>
</ol>
</div>

<div class="note">
<b>What this sample cannot prove.</b>
<ul>
  <li>Ten days of 60-minute bars is a demonstration window, not a research sample. The confidence intervals are wide by construction.</li>
  <li>Social sentiment is noisy and non-representative; engagement counts are snapshots, not final totals.</li>
  <li>Directional accuracy above the majority baseline is necessary, not sufficient: no transaction costs, slippage or borrow costs are modelled.</li>
  <li>Telegram keyword search returns only posts in publicly discoverable channels, so its recall is a lower bound.</li>
  <li>The reported positions are research signals, not investment advice.</li>
</ul>
</div>

<footer>
  <div><b>{_esc(AUTHOR_NAME)}</b> · {_esc(AUTHOR_EMAIL)}</div>
  <div>{_esc(PROJECT_NAME)} · built for the CWT intern assessment · {_esc(VERSION)}</div>
</footer>
</div>
<script>{SORT_JS}</script>
<script>{THEME_JS}</script>
</body>
</html>
"""


def write_report(path: Path | str, markup: str) -> Path:
    """Write the report and a sha256 sidecar so edits to the file are visible."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markup, encoding="utf-8")
    digest = hashlib.sha256(markup.encode("utf-8")).hexdigest()
    sidecar = target.with_suffix(target.suffix + ".sha256")
    sidecar.write_text(f"{digest}  {target.name}\n", encoding="utf-8")
    return target
