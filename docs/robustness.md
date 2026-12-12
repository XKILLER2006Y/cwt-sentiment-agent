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
| 1 | 64.5% | 51.8% | +12.7 | +0.351 | 0.505% | 3,512 |
| 2 | 60.4% | 52.4% | +8.0 | +0.339 | 0.535% | 3,527 |
| 3 | 64.9% | 49.6% | +15.3 | +0.432 | 0.483% | 3,488 |
| 4 | 60.4% | 50.2% | +10.2 | +0.279 | 0.515% | 3,522 |
| 5 | 65.3% | 52.9% | +12.4 | +0.353 | 0.512% | 3,496 |
| 11 | 65.3% | 50.0% | +15.3 | +0.332 | 0.506% | 3,510 |
| 23 | 65.5% | 52.5% | +12.9 | +0.393 | 0.493% | 3,450 |
| **7 (default)** | **60.4%** | **46.7%** | **+13.6** | **+0.289** | **0.514%** | **3,501** |

| Statistic | Range across seeds |
|---|---|
| Direction accuracy | 60.4% – 65.5% (mean 63.7%) |
| Lift over majority baseline | +8.0 – +15.3 points (mean +12.4) |
| Spearman IC | +0.279 – +0.432 (never negative) |
| Price MAPE | 0.483% – 0.535% |

The aggregate evidence of the real pull — `docs/live-metrics.json` and
`docs/live-manifest.json` — is what those two live files produced; the write-up
is in [`live-run.md`](live-run.md).

## What this does and does not show

**Shows.** The result is not a seed artefact. Every seed clears its own majority
baseline by at least 8 points, the rank correlation is always positive, and the
price error is stable inside a 6 bp band. The default seed 7 is, if anything, one
of the weaker runs — which is the honest direction to be wrong in.

**Does not show.** A durable market edge. The fixture plants a weak sentiment →
next-bar signal *by construction*; these numbers measure whether the pipeline can
recover a known signal without leakage, not whether the signal exists in HKEX or
KRX. That question needs the live run and a much longer window.

## Why this is in the repository

Because the alternative is a reviewer assuming cherry-picking, and having to
defend it in an interview. The variance is measured, published and reproducible
with one environment variable.
