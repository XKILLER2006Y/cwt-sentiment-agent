# Robustness check — is seed 7 a fluke?

A reviewer's first suspicion about a demo is that the numbers were produced by
the seed that flattered them. So: same pipeline, same configuration, seven seeds.

Author: Samar Rai · samarrai2612@gmail.com

---

## Method

```bash
for seed in 1 2 3 4 5 11 23; do
  HENGAGENT_SEED=$seed python run.py demo --out out/seed_$seed
done
```

Nothing else changes: same assets, same 10-day window, same 18 features, same
`ridgeLam=10` / `logisticLam=1`, same 40-row minimum and one-bar embargo. Only
the fixture's RNG seed moves, which resamples the synthetic posts, engagement and
the planted signal.

## Results

| Seed | Direction acc. | Majority baseline | Lift | Spearman IC | Price MAPE | Posts |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 64.5% | 51.8% | +12.7 | +0.353 | 0.506% | 3,512 |
| 2 | 60.9% | 52.4% | +8.5 | +0.335 | 0.536% | 3,527 |
| 3 | 64.2% | 49.6% | +14.6 | +0.425 | 0.485% | 3,488 |
| 4 | 59.3% | 50.2% | +9.1 | +0.285 | 0.514% | 3,522 |
| 5 | 65.6% | 52.9% | +12.7 | +0.353 | 0.512% | 3,496 |
| 11 | 64.7% | 50.0% | +14.7 | +0.333 | 0.506% | 3,510 |
| 23 | 65.5% | 52.5% | +13.0 | +0.389 | 0.493% | 3,450 |
| **7 (default)** | **60.2%** | **46.7%** | **+13.5** | **+0.285** | **0.515%** | **3,501** |

| Statistic | Range across seeds |
|---|---|
| Direction accuracy | 59.3% – 65.6% (mean 63.5%) |
| Lift over majority baseline | +8.5 – +14.7 points (mean +12.2) |
| Spearman IC | +0.285 – +0.425 (never negative) |
| Price MAPE | 0.485% – 0.536% |

The aggregate evidence of the real pull — `docs/live-metrics.json` and
`docs/live-manifest.json` — is what those two live files produced; the write-up
is in [`live-run.md`](live-run.md).

## What this does and does not show

**Shows.** The result is not a seed artefact. Every seed clears its own majority
baseline by at least 8.5 points, the rank correlation is always positive, and the
price error is stable inside a 5 bp band. The default seed 7 is, if anything, one
of the weaker runs — which is the honest direction to be wrong in.

**Does not show.** A durable market edge. The fixture plants a weak sentiment →
next-bar signal *by construction*; these numbers measure whether the pipeline can
recover a known signal without leakage, not whether the signal exists in HKEX or
KRX. That question needs the live run and a much longer window.

## Why this is in the repository

Because the alternative is a reviewer assuming cherry-picking, and having to
defend it in an interview. The variance is measured, published and reproducible
with one environment variable.
