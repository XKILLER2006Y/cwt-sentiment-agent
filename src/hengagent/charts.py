"""Hand-rolled SVG charts.

The pipeline ships stdlib-only on purpose, so the report cannot lean on Plotly
or matplotlib. These helpers produce small, dependency-free SVGs.

Colour is never hardcoded here: every stroke and fill is `currentColor` driven by
a CSS class in `report.CSS`. That is what lets the same chart render correctly in
light and dark mode without duplicating the drawing code.
"""

from __future__ import annotations

import html
import math
from typing import Iterable, Sequence

# Kept for callers that need a literal colour (e.g. inline legend dots).
POS = "var(--pos)"
NEG = "var(--neg)"
NEUTRAL = "var(--neutral)"
INK = "var(--ink)"
GRID = "var(--line)"
ACCENT = "var(--primary-2)"


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _nice_bounds(values: Sequence[float], pad: float = 0.08) -> tuple[float, float]:
    low = min(values)
    high = max(values)
    if high <= low:
        delta = abs(high) * 0.01 or 1.0
        return low - delta, high + delta
    span = high - low
    return low - span * pad, high + span * pad


def _nice_ticks(low: float, high: float, target: int = 5) -> list[float]:
    """Round tick values (1/2/2.5/5 x 10^n) so an axis reads 0, 2k, 4k, not 1,636."""
    span = high - low
    if span <= 0:
        return [low]
    raw = span / max(1, target)
    magnitude = 10.0 ** math.floor(math.log10(raw))
    step = magnitude * 10.0
    for multiple in (1.0, 2.0, 2.5, 5.0, 10.0):
        candidate = magnitude * multiple
        if span / candidate <= target + 0.4:
            step = candidate
            break
    first = math.ceil(low / step) * step
    ticks: list[float] = []
    value = first
    while value <= high + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def sparkline(
    closes: Sequence[float],
    *,
    width: int = 132,
    height: int = 34,
    show_band: bool = False,
) -> str:
    if len(closes) < 2:
        return f'<svg class="spark" width="{width}" height="{height}" aria-hidden="true"></svg>'
    low, high = _nice_bounds(closes)
    span = high - low or 1.0
    step = width / (len(closes) - 1)
    points = " ".join(
        f"{index * step:.1f},{height - 3 - ((value - low) / span) * (height - 6):.1f}"
        for index, value in enumerate(closes)
    )
    tone = "c-pos" if closes[-1] >= closes[0] else "c-neg"
    band = ""
    if show_band:
        area = f"0,{height} {points} {width},{height}"
        band = f'<polygon class="{tone}" points="{area}" fill="currentColor" fill-opacity="0.10"/>'
    return (
        f'<svg class="spark {tone}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="price trend, {"rising" if closes[-1] >= closes[0] else "falling"}">{band}'
        f'<polyline points="{points}" fill="none" stroke="currentColor" stroke-width="1.6" '
        f'stroke-linejoin="round" stroke-linecap="round"/></svg>'
    )


def sentiment_bar(score: float) -> str:
    width = max(2.0, min(50.0, abs(score) * 50.0))
    left = 50.0 if score >= 0 else 50.0 - width
    tone = "fill-pos" if score > 0.05 else "fill-neg" if score < -0.05 else "fill-neutral"
    return (
        f'<div class="sentbar" role="img" aria-label="sentiment {score:+.2f}">'
        f'<i class="{tone}" style="left:{left:.1f}%;width:{width:.1f}%"></i></div>'
        f'<span class="num-soft">{score:+.2f}</span>'
    )


def equity_curve(returns: Sequence[float], *, width: int = 560, height: int = 190) -> str:
    """Running sum of signed next-bar returns, in basis points.

    Deliberately a *sum over pooled predictions*, not a compounded portfolio
    return: the rows are 550 one-bar forecasts across ten assets, so presenting
    it as a book's equity curve would overstate what it is. The caption says so.
    """
    if not returns:
        return '<p class="muted">Not enough out-of-sample predictions for a curve.</p>'
    cumulative: list[float] = []
    total = 0.0
    for value in returns:
        total += value
        cumulative.append(total)
    cumulative = [value * 10_000.0 for value in cumulative]

    low, high = _nice_bounds(cumulative + [0.0], pad=0.12)
    span = high - low or 1.0
    left, right = 48.0, width - 12.0
    top, bottom = 14.0, height - 24.0
    plot_w = right - left
    plot_h = bottom - top
    step = plot_w / max(1, len(cumulative) - 1)

    def x(index: int) -> float:
        return left + index * step

    def y(value: float) -> float:
        return bottom - ((value - low) / span) * plot_h

    line = " ".join(f"{x(index):.1f},{y(value):.1f}" for index, value in enumerate(cumulative))
    area = f"{left:.1f},{y(0.0):.1f} {line} {right:.1f},{y(0.0):.1f}"
    up = cumulative[-1] >= 0
    tone = "c-pos" if up else "c-neg"

    grid_lines = []
    for value in _nice_ticks(low, high):
        grid_y = y(value)
        if not (top - 1 <= grid_y <= bottom + 1):
            continue
        grid_lines.append(
            f'<line class="c-grid" x1="{left}" y1="{grid_y:.1f}" x2="{right}" y2="{grid_y:.1f}" '
            f'stroke="currentColor" stroke-width="1"/>'
            f'<text class="c-axis" x="{left - 7:.1f}" y="{grid_y + 3:.1f}" text-anchor="end" '
            f'font-size="9" fill="currentColor">{value:,.0f}</text>'
        )

    final = cumulative[-1]
    return (
        f'<svg class="{tone}" viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" '
        f'aria-label="cumulative out-of-sample signal return, {final:,.0f} basis points">'
        + "".join(grid_lines)
        + f'<line class="c-grid" x1="{left}" y1="{y(0.0):.1f}" x2="{right}" y2="{y(0.0):.1f}" '
        f'stroke="currentColor" stroke-width="1" stroke-dasharray="3 3"/>'
        f'<polygon points="{area}" fill="currentColor" fill-opacity="0.10"/>'
        f'<polyline points="{line}" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linejoin="round"/>'
        f'<text x="{right:.1f}" y="{top + 4:.1f}" text-anchor="end" font-size="11" '
        f'font-weight="700" fill="currentColor">{final:+,.0f} bp</text>'
        f'<text class="c-axis" x="{left:.1f}" y="{height - 5:.1f}" font-size="9" fill="currentColor">'
        f"sum of the out-of-sample predictions, in bp · a signal diagnostic, not a portfolio return</text>"
        "</svg>"
    )


def confusion_matrix(truth: Sequence[int], predicted: Sequence[int]) -> str:
    cells = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    for actual, guess in zip(truth, predicted):
        if actual == 1 and guess == 1:
            cells["tp"] += 1
        elif actual == 0 and guess == 1:
            cells["fp"] += 1
        elif actual == 0 and guess == 0:
            cells["tn"] += 1
        else:
            cells["fn"] += 1
    total = sum(cells.values()) or 1

    def cell(count: int, label: str, tone: str) -> str:
        share = count / total
        return (
            f'<div class="cm-cell {tone}">'
            f'<div class="cm-n">{count}</div><div class="cm-l">{_esc(label)}</div>'
            f'<div class="cm-p">{share * 100:.0f}%</div></div>'
        )

    return (
        '<div class="cm" role="table" aria-label="direction confusion matrix">'
        '<div class="cm-head"></div>'
        '<div class="cm-head">predicted up</div>'
        '<div class="cm-head">predicted down</div>'
        '<div class="cm-head">actual up</div>'
        + cell(cells["tp"], "true positive", "cm-good")
        + cell(cells["fn"], "false negative", "cm-bad")
        + '<div class="cm-head">actual down</div>'
        + cell(cells["fp"], "false positive", "cm-bad")
        + cell(cells["tn"], "true negative", "cm-good")
        + "</div>"
    )


def scatter(predicted: Sequence[float], realised: Sequence[float], *, width: int = 560, height: int = 240) -> str:
    pairs = list(zip(predicted, realised))
    if len(pairs) < 4:
        return '<p class="muted">Not enough predictions for a scatter.</p>'
    limit = 0.0
    for a, b in pairs:
        limit = max(limit, abs(a), abs(b))
    limit = limit or 0.01
    # round the half-range to 0.5% steps so the axis reads +-2.0%, not +-2.7%
    limit = math.ceil(limit * 1.08 * 200.0) / 200.0
    left, right, top, bottom = 52.0, width - 12.0, 14.0, height - 28.0

    def px(value: float) -> float:
        return left + ((value + limit) / (2 * limit)) * (right - left)

    def py(value: float) -> float:
        return bottom - ((value + limit) / (2 * limit)) * (bottom - top)

    dots = "".join(
        f'<circle class="c-accent" cx="{px(a):.1f}" cy="{py(b):.1f}" r="2.1" '
        f'fill="currentColor" fill-opacity="0.55"/>'
        for a, b in pairs
    )
    ticks = []
    for fraction in (-1.0, -0.5, 0.0, 0.5, 1.0):
        value = limit * fraction
        ticks.append(
            f'<line class="c-grid" x1="{px(value):.1f}" y1="{top}" x2="{px(value):.1f}" y2="{bottom}" '
            f'stroke="currentColor" stroke-width="1"/>'
            f'<text class="c-axis" x="{px(value):.1f}" y="{bottom + 14}" text-anchor="middle" '
            f'font-size="9" fill="currentColor">{value * 100:+.1f}%</text>'
        )
        if fraction != 0.0:
            ticks.append(
                f'<line class="c-grid" x1="{left}" y1="{py(value):.1f}" x2="{right}" y2="{py(value):.1f}" '
                f'stroke="currentColor" stroke-width="1"/>'
                f'<text class="c-axis" x="{left - 7:.1f}" y="{py(value) + 3:.1f}" text-anchor="end" '
                f'font-size="9" fill="currentColor">{value * 100:+.1f}%</text>'
            )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" '
        f'aria-label="predicted versus realised next-bar return, {len(pairs)} predictions">'
        + "".join(ticks)
        + f'<line class="c-axis" x1="{left}" y1="{py(0):.1f}" x2="{right}" y2="{py(0):.1f}" '
        f'stroke="currentColor" stroke-width="1" stroke-opacity=".5"/>'
        + f'<line class="c-axis" x1="{px(0):.1f}" y1="{top}" x2="{px(0):.1f}" y2="{bottom}" '
        f'stroke="currentColor" stroke-width="1" stroke-opacity=".5"/>'
        + f'<line class="c-neutral" x1="{left}" y1="{bottom}" x2="{right}" y2="{top}" '
        f'stroke="currentColor" stroke-width="1" stroke-dasharray="4 4"/>'
        + dots
        + f'<text class="c-axis" x="{(left + right) / 2:.1f}" y="{height - 4:.1f}" text-anchor="middle" '
        f'font-size="9" fill="currentColor">predicted next-bar return</text>'
        + f'<text class="c-axis" x="10" y="{(top + bottom) / 2:.1f}" font-size="9" fill="currentColor" '
        f'transform="rotate(-90 10 {(top + bottom) / 2:.1f})" text-anchor="middle">realised</text>'
        "</svg>"
    )


def coverage_bars(counts: dict[str, int], labels: dict[str, str], *, width: int = 520) -> str:
    if not counts:
        return '<p class="muted">No social posts matched in this run.</p>'
    peak = max(counts.values()) or 1
    rows = []
    for key, value in sorted(counts.items(), key=lambda pair: pair[1], reverse=True):
        share = value / peak
        tone = f"src-{_esc(key)}"
        rows.append(
            '<div class="cov-row">'
            f'<span class="cov-label">{_esc(labels.get(key, key))}</span>'
            f'<span class="cov-track"><i class="{tone}" style="width:{share * 100:.1f}%"></i></span>'
            f'<span class="cov-n">{value:,}</span>'
            "</div>"
        )
    return f'<div class="cov" style="max-width:{width}px">' + "".join(rows) + "</div>"


def horizontal_weights(importance: Iterable[dict], *, limit: int = 10) -> str:
    """Diverging bars: weight grows right when positive, left when negative.

    A left-anchored bar for a negative coefficient reads as a small positive, so
    the zero line is the centre of the track, not its left edge.
    """
    items = list(importance)[:limit]
    if not items:
        return '<p class="muted">Not available.</p>'
    peak = max(abs(float(item["weight"])) for item in items) or 1.0
    rows = []
    for item in items:
        weight = float(item["weight"])
        share = abs(weight) / peak * 50.0
        tone = "fill-pos" if weight >= 0 else "fill-neg"
        left = 50.0 if weight >= 0 else 50.0 - share
        rows.append(
            '<div class="imp-row">'
            f"<code>{_esc(item['feature'])}</code>"
            f'<span class="imp-track"><i class="{tone}" style="left:{left:.1f}%;width:{max(0.8, share):.1f}%"></i></span>'
            f'<span class="imp-n">{weight * 10_000:+.1f}</span>'
            "</div>"
        )
    return '<div class="imp">' + "".join(rows) + "</div>"


def price_with_levels(
    closes: Sequence[float],
    support: float,
    resistance: float,
    *,
    width: int = 260,
    height: int = 96,
) -> str:
    if len(closes) < 2:
        return ""
    low, high = _nice_bounds(list(closes) + [support, resistance])
    span = high - low or 1.0
    step = width / (len(closes) - 1)

    def y(value: float) -> float:
        return height - 8 - ((value - low) / span) * (height - 16)

    points = " ".join(f"{index * step:.1f},{y(value):.1f}" for index, value in enumerate(closes))
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" '
        f'aria-label="price with support and resistance">'
        f'<line class="c-neg" x1="0" y1="{y(resistance):.1f}" x2="{width}" y2="{y(resistance):.1f}" '
        f'stroke="currentColor" stroke-width="1" stroke-dasharray="4 3" stroke-opacity="0.7"/>'
        f'<line class="c-pos" x1="0" y1="{y(support):.1f}" x2="{width}" y2="{y(support):.1f}" '
        f'stroke="currentColor" stroke-width="1" stroke-dasharray="4 3" stroke-opacity="0.7"/>'
        f'<polyline class="c-ink" points="{points}" fill="none" stroke="currentColor" stroke-width="1.5" '
        f'stroke-linejoin="round"/>'
        f'<text class="c-neg" x="{width - 2}" y="{y(resistance) - 3:.1f}" text-anchor="end" '
        f'font-size="8" fill="currentColor">R {resistance:,.2f}</text>'
        f'<text class="c-pos" x="{width - 2}" y="{y(support) + 10:.1f}" text-anchor="end" '
        f'font-size="8" fill="currentColor">S {support:,.2f}</text>'
        "</svg>"
    )


def gauge(probability: float, *, width: int = 120, height: int = 8) -> str:
    pct = max(0.0, min(1.0, probability)) * 100.0
    tone = "fill-pos" if probability >= 0.55 else "fill-neg" if probability <= 0.45 else "fill-neutral"
    return (
        f'<div class="gauge" style="width:{width}px" role="img" aria-label="probability of an up bar '
        f'{probability * 100:.0f} percent">'
        f'<i class="{tone}" style="width:{pct:.1f}%"></i></div>'
        f'<span class="num-soft">{probability * 100:.0f}%</span>'
    )


def confidence_band(low: float, high: float, point: float, *, width: int = 120) -> str:
    low = max(0.0, min(1.0, low))
    high = max(0.0, min(1.0, high))
    point = max(0.0, min(1.0, point))
    return (
        f'<div class="ci" style="width:{width}px" role="img" '
        f'aria-label="95 percent confidence interval {low * 100:.1f} to {high * 100:.1f} percent, '
        f'point estimate {point * 100:.1f} percent">'
        f'<i style="left:{low * 100:.1f}%;width:{max(1.5, (high - low) * 100):.1f}%"></i>'
        f'<b style="left:{point * 100:.1f}%"></b></div>'
    )
