"""Technical levels and position sizing. Every function here is causal.

`*_at(bars, index)` only ever reads `bars[: index + 1]`, so a feature built for
bar *t* cannot see bar *t+1*. `tests/test_technical.py` pins that down.

Support/resistance blends three independent readings and clusters them:

1. Fractal swing highs/lows (a bar that exceeds its `k` neighbours on both sides).
2. A volume profile: closes bucketed into price bins, each bin weighted by volume.
   The heaviest bins are high-volume nodes, which act as magnets then barriers.
3. Classic floor pivots from the most recent bar.

Levels within `cluster_atr` x ATR of each other merge, so the report shows a few
defensible prices rather than a dozen that disagree.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .models import Bar


def true_ranges(bars: Sequence[Bar], index: int, period: int) -> list[float]:
    ranges: list[float] = []
    start = max(1, index - period + 1)
    for cursor in range(start, index + 1):
        high = bars[cursor].high
        low = bars[cursor].low
        prior = bars[cursor - 1].close
        ranges.append(max(high - low, abs(high - prior), abs(low - prior)))
    return ranges


def atr_at(bars: Sequence[Bar], index: int, *, period: int = 14) -> float:
    """Average true range, simple mean over the available window."""
    ranges = true_ranges(bars, index, period)
    return sum(ranges) / len(ranges) if ranges else 0.0


def rsi_at(bars: Sequence[Bar], index: int, *, period: int = 14) -> float:
    """Wilder RSI. 50 when there is not enough history or no movement.

    Wilder's average is recursive: seed with the simple mean of the first
    `period` changes, then smooth each later change. Taking a simple mean of the
    last `period` changes instead is a different (and noisier) oscillator.
    """
    if index < 1:
        return 50.0
    changes = [bars[cursor].close - bars[cursor - 1].close for cursor in range(1, index + 1)]
    if not changes:
        return 50.0
    gains = [change if change > 0 else 0.0 for change in changes]
    losses = [-change if change < 0 else 0.0 for change in changes]
    if len(changes) <= period:
        avg_gain = sum(gains) / len(gains)
        avg_loss = sum(losses) / len(losses)
    else:
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period
        for gain, loss in zip(gains[period:], losses[period:]):
            avg_gain = (avg_gain * (period - 1) + gain) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_gain == 0.0 and avg_loss == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))


def _fractal_levels(bars: Sequence[Bar], index: int, *, k: int = 2) -> tuple[list[float], list[float]]:
    highs: list[float] = []
    lows: list[float] = []
    start = max(k, index - 40)
    for cursor in range(start, index - k + 1):
        window = bars[cursor - k: cursor + k + 1]
        if not window:
            continue
        value = bars[cursor].high
        if value >= max(bar.high for bar in window):
            highs.append(value)
        value = bars[cursor].low
        if value <= min(bar.low for bar in window):
            lows.append(value)
    return highs, lows


def _volume_profile(bars: Sequence[Bar], index: int, *, bins: int = 12, lookback: int = 40) -> list[float]:
    window = list(bars[max(0, index - lookback + 1): index + 1])
    if not window:
        return []
    low = min(bar.low for bar in window)
    high = max(bar.high for bar in window)
    if high <= low:
        return [round((high + low) / 2.0, 6)]
    width = (high - low) / bins
    volume = [0.0] * bins
    for bar in window:
        slot = min(bins - 1, max(0, int((bar.close - low) / width)))
        volume[slot] += max(bar.volume, 1.0)
    ranked = sorted(range(bins), key=lambda slot: volume[slot], reverse=True)
    return [round(low + (slot + 0.5) * width, 6) for slot in ranked[:3]]


def _cluster(levels: list[float], tolerance: float) -> list[float]:
    if not levels:
        return []
    ordered = sorted(levels)
    clusters: list[list[float]] = [[ordered[0]]]
    for value in ordered[1:]:
        # Compare against the cluster's first member, not the last one added.
        # Single linkage lets a chain of levels each within `tolerance` of the
        # previous merge a band far wider than `tolerance`.
        if value - clusters[-1][0] <= tolerance:
            clusters[-1].append(value)
        else:
            clusters.append([value])
    return [round(sum(group) / len(group), 6) for group in clusters]


@dataclass
class Levels:
    support: float
    resistance: float
    pivot: float
    s1: float
    r1: float
    atr: float
    rsi: float
    method: str
    touches: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "support": self.support,
            "resistance": self.resistance,
            "pivot": self.pivot,
            "s1": self.s1,
            "r1": self.r1,
            "atr": self.atr,
            "rsi": self.rsi,
            "method": self.method,
            "touches": self.touches,
        }


def levels_at(bars: Sequence[Bar], index: int, *, swing: int = 2) -> Levels:
    """Support/resistance, ATR and RSI for the bar at `index`."""
    bar = bars[index]
    price = bar.close
    atr = atr_at(bars, index)
    tolerance = max(atr * 0.5, price * 0.0015)

    pivot = (bar.high + bar.low + bar.close) / 3.0
    s1 = 2.0 * pivot - bar.high
    r1 = 2.0 * pivot - bar.low

    swing_highs, swing_lows = _fractal_levels(bars, index, k=swing)
    profile = _volume_profile(bars, index)

    support_pool = [value for value in (swing_lows + profile + [s1]) if value < price * 0.9999]
    resistance_pool = [value for value in (swing_highs + profile + [r1]) if value > price * 1.0001]

    clusters_down = _cluster(support_pool, tolerance)
    clusters_up = _cluster(resistance_pool, tolerance)

    support = max([value for value in clusters_down if value < price], default=min(bar.low, price))
    resistance = min([value for value in clusters_up if value > price], default=max(bar.high, price))

    window = bars[max(0, index - 39): index + 1]
    touches = {
        "support": sum(1 for item in window if abs(item.low - support) <= tolerance),
        "resistance": sum(1 for item in window if abs(item.high - resistance) <= tolerance),
    }

    return Levels(
        support=round(support, 6),
        resistance=round(resistance, 6),
        pivot=round(pivot, 6),
        s1=round(s1, 6),
        r1=round(r1, 6),
        atr=round(atr, 6),
        rsi=round(rsi_at(bars, index), 2),
        method="fractal swings + volume profile HVN + floor pivots, ATR-clustered",
        touches=touches,
    )


def position_for(
    *,
    price: float,
    levels: Levels,
    predicted_ret: float,
    probability: float,
    cfg: dict | None = None,
) -> dict:
    """Map model output to a position with entry, stop, target and a reason.

    Deliberately conservative: a signal needs both a directional probability and
    an expected return worth more than `minEdgeBps`, otherwise it stays flat.
    """
    cfg = cfg or {}
    stop_atr = float(cfg.get("stopAtr", 1.0))
    target_atr = float(cfg.get("targetAtr", 2.0))
    min_prob_long = float(cfg.get("minProbLong", 0.55))
    max_prob_short = float(cfg.get("maxProbShort", 0.45))
    min_edge = float(cfg.get("minEdgeBps", 5.0)) / 10_000.0

    atr = levels.atr if levels.atr > 0 else max(price * 0.005, 1e-6)
    direction = "flat"
    if probability >= min_prob_long and predicted_ret >= min_edge:
        direction = "long"
    elif probability <= max_prob_short and predicted_ret <= -min_edge:
        direction = "short"

    if direction == "long":
        stop = max(levels.support - 0.25 * atr, price - stop_atr * atr)
        target = price + target_atr * atr
        entry = price
        edge = (target - price) / price
        risk = (price - stop) / price
        rationale = (
            f"P(up)={probability:.2f} above {min_prob_long:.2f}; expected next-bar return "
            f"{predicted_ret * 10000:+.0f} bp. Support {levels.support:,.2f}, RSI {levels.rsi:.0f}."
        )
    elif direction == "short":
        stop = min(levels.resistance + 0.25 * atr, price + stop_atr * atr)
        target = price - target_atr * atr
        entry = price
        edge = (price - target) / price
        risk = (stop - price) / price
        rationale = (
            f"P(up)={probability:.2f} below {max_prob_short:.2f}; expected next-bar return "
            f"{predicted_ret * 10000:+.0f} bp. Resistance {levels.resistance:,.2f}, RSI {levels.rsi:.0f}."
        )
    else:
        stop = 0.0
        target = 0.0
        entry = 0.0
        edge = 0.0
        risk = 0.0
        rationale = (
            f"No position: P(up)={probability:.2f} and expected return "
            f"{predicted_ret * 10000:+.0f} bp do not clear the edge threshold."
        )

    reward_risk = (edge / risk) if risk > 0 else 0.0
    return {
        "position": direction,
        "entry": round(entry, 6),
        "stop": round(stop, 6),
        "target": round(target, 6),
        "reward_risk": round(reward_risk, 2),
        "rationale": rationale,
    }
