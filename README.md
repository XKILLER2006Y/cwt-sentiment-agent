# CWT HengSeng Sentiment Agent

Social + news sentiment pipeline that predicts the **next bar's price** for five
assets on each of two exchanges, validated strictly out of sample.

| Exchange | Assets |
|---|---|
| HKEX (Hang Seng) | 0700.HK Tencent · 9988.HK Alibaba · 3690.HK Meituan · 1810.HK Xiaomi · 1299.HK AIA |
| KRX (KOSPI) | 005930.KS Samsung Electronics · 000660.KS SK Hynix · 035420.KS NAVER · 035720.KS Kakao · 373220.KS LG Energy Solution |

**Two different social sources per exchange**, as the brief requires:

| Exchange | Social source 1 | Social source 2 |
|---|---|---|
| HKEX | LIHKG (連登) keyword search | Telegram keyword search |
| KRX | Naver Finance 종목토론실 | Telegram keyword search |

Prices come from Yahoo Finance (60-minute bars, no key needed), news from Exa.
Every 60-minute bar gets a feature row built from the matched posts, news and the
price series itself. A ridge model predicts the next bar's return, a logistic
model predicts its direction, and both are scored by timestamp walk-forward with
an embargo. The output is one self-contained HTML report.

Author: **Samar Rai** · samarrai2612@gmail.com

**Source:** <https://github.com/XKILLER2006Y/cwt-sentiment-agent>
**Landing page:** <https://xkiller2006y.github.io/cwt-sentiment-agent/>
**Rendered report:** <https://xkiller2006y.github.io/cwt-sentiment-agent/preview/report.html>

`docs/preview/report.html` is the committed output of `python run.py demo`, so the
deliverable can be read without running anything.

![The report: masthead, source coverage, ranked tables](docs/preview/report-top.png)

---

## Quick start

Python 3.10+. No third-party packages — the whole pipeline is stdlib.

```bash
python run.py doctor      # config, tokens, actors, output dir
python run.py demo        # offline synthetic run, no API keys
python run.py verify      # report watermark + sha256 sidecar
python run.py selftest    # 115 tests
python tools/package.py   # rebuild the release zip
```

`demo` writes `out/report.html` and the artifacts below in about four seconds.
Open the HTML in any browser.

No credentials at all? `python run.py run` still fetches real Yahoo Finance
60-minute bars, builds the feature matrix and trains both models — it only skips
the social and news blocks, and the report says so instead of pretending
otherwise.

Live mode:

```bash
cp .env.example .env          # paste APIFY_TOKEN and EXA_API_KEY into it
python run.py doctor          # should print "live mode : ready"
python run.py run
```

The CLI loads `.env` automatically. Exported environment variables still win, so
`export APIFY_TOKEN=...` works too if you prefer the shell. Live mode degrades
gracefully: no `APIFY_TOKEN` and the social sources are skipped, no `EXA_API_KEY`
and news is skipped, but Yahoo prices still load and the price model still
trains. `.env.example` lists every variable.

Optional LLM sentiment scorer (OpenAI-compatible); without it the deterministic
multilingual lexicon is used:

```bash
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_API_KEY=sk-...
export LLM_MODEL=gpt-4o-mini
```

Reproduction details — actor IDs, exact input JSON, per-run cost — are in
[`docs/reproduce.md`](docs/reproduce.md). Source contracts and the leakage
analysis are in [`docs/research.md`](docs/research.md).

---

## Pipeline

```
Apify LIHKG ────┐
Apify Naver ────┤
Apify Telegram ─┼─→ normalise ─→ alias match ─→ dedupe ─→ score ─┐
Exa news ───────┘                                                ├─→ features ─→ walk-forward ─→ report
Yahoo 60m bars ──────────────────────────────────────────────────┘
```

| Stage | Module | What it guarantees |
|---|---|---|
| Ingest | `ingest/apify.py`, `ingest/telegram.py`, `ingest/exa.py`, `ingest/prices.py` | synchronous Apify runs, Exa news search, Yahoo chart v8; disk cache by UTC day |
| Normalise | `normalize.py` | UTC timestamps, alias/cashtag matching, per-source dedupe, follower and engagement extraction |
| Score | `sentiment.py` | en / zh-HK / ko finance lexicon with negation; optional LLM fallback |
| Technicals | `technical.py` | causal ATR, Wilder RSI, fractal swings, volume profile, floor pivots, position sizing |
| Features | `features.py` | 18 features per bar, no look-ahead, target = next bar return |
| Validate | `validation.py` | chronological splits, 1-bar embargo, no shuffling |
| Model | `model.py` | ridge (closed form), logistic (Newton/IRLS), baselines |
| Report | `report.py`, `charts.py` | static HTML, per-exchange tables, coverage proof, SVG charts, watermark |

### Feature vector (18)

`sent_mean`, `sent_eng`, `sent_disp`, `log_mentions`, `mention_vel`, `log_reach`,
`news_sent`, `divergence`, `ret_1`, `ret_3`, `vol_5`, `volume_z`, `has_news`,
`rsi_14`, `atr_norm`, `dist_support`, `dist_resist`, `n_sources`.

Targets: `target_ret = close(t+1) / close(t) - 1`, `target_dir = 1[target_ret > 0]`,
and the reported price is `close(t) x (1 + target_ret)`.

### Validation protocol

- Bars are ordered by timestamp. Each test timestamp is predicted by a model
  trained only on rows at least one full bar older, so a target spanning
  `t → t+1` cannot leak into the training set.
- Minimum 40 training rows before the first prediction.
- Metrics: direction accuracy, balanced accuracy, MAE, Spearman IC, and 95%
  bootstrap confidence intervals over out-of-sample predictions.
- Price-level error is reported too (MAE as a share of price, RMSE, MAPE) beside
  the "assume the price never moves" baseline, because the brief asks for a
  predicted price and an absolute error across a 5-HKD and a 400,000-KRW stock
  says nothing.
- Baselines: majority class, momentum, always long, price persistence.
- **Seed robustness:** the demo numbers are not a lucky seed. Across seeds 1–23
  direction accuracy is 60.4–65.5%, lift over each seed's own majority baseline is
  +8.0 to +15.3 points, and Spearman IC is always positive. The default seed 7 is
  one of the weaker runs. Table and method in [`docs/robustness.md`](docs/robustness.md).

---

## Artifacts (`out/`)

| File | Contents |
|---|---|
| `report.html` | the deliverable: coverage, ranked tables, signals, validation, evidence |
| `report.html.sha256` | hash of the report at generation time |
| `metrics.json` | method scores, CIs, price error, feature importance, source map |
| `predictions.csv` | one row per out-of-sample prediction, including `pred_price`, `actual_price`, `abs_err` |
| `posts.jsonl` | scored social posts with source, asset, sentiment, engagement, followers |
| `news.jsonl` | scored news docs |
| `bars.jsonl` | price bars used |
| `manifest.json` | mode, counts, seed, window, actor IDs, validation settings, author |

Cached API responses live in `out/cache/` keyed by UTC day, so reruns within a
day do not spend Apify or Exa credit.

### What the report shows

1. **Source coverage per exchange** — post counts by source plus an explicit
   "2 social sources present" check, so the requirement is visible rather than
   claimed.
2. **Ranked snapshot per exchange** — sortable by mentions, sentiment or
   direction; price, bar change, sentiment bar, mention split by source,
   direction, position, predicted n+1 price, P(up), trend sparkline.
3. **Signals, levels and sizing** — support, resistance, ATR, RSI, entry, stop,
   target, reward-to-risk and a one-line rationale per asset.
4. **Prediction check** — metrics table with confidence intervals, cumulative
   out-of-sample signal return, predicted-vs-realised scatter, confusion matrix,
   feature importance.
5. **Evidence** — the highest-engagement matched posts with likes, views,
   followers and sentiment labels, so every number can be traced to text.
   Ranking is balanced per source, so one high-reach channel cannot fill the
   table and hide the other's evidence.

### Presentation

The report is one self-contained file: no CDN, no webfont, no external
stylesheet, nothing to load before it reads. It ships **light and dark themes** —
system preference first, with a header control to override and a stored choice —
meets AA contrast on body text in both, keeps keyboard focus visible, and drops
its entrance animation under `prefers-reduced-motion`. Every chart is drawn with
`currentColor`, so one SVG renders correctly in either theme instead of two
copies drifting apart. Print forces the light palette.

---

## Cost

Demo mode is free. A live run makes:

- 1 LIHKG search run: a broad HK market vocabulary plus short local forms, 25
  threads per keyword.
- 1 Naver run: 5 stocks x 100 posts, capped by `dateFrom`.
- 2 Telegram keyword runs (one per exchange), 15 keywords each at 10 results per
  keyword, billed per returned result.
- 10 Exa searches, 5 news results each, with extracted text.
- 10 Yahoo chart requests, unauthenticated and free.

Measured on the first full pull: Naver $3.15, Telegram $1.37, LIHKG $0.56 — $5.08
total, which is an entire free Apify month. The shipped defaults are sized for
about **$1.20** per run instead. A failed or aborted actor run is still billed, so
`sources.json` is deliberately conservative; raise the caps once you know your
budget.

If a paid source fails mid-run (out of credit, connection dropped), the pipeline
replays that source's last successful pull and records it under
`replayed_from_cache` in the manifest rather than aborting a run whose other
sources succeeded.

Caching means one paid pull per day per configuration.

---

## Limitations

- Ten days of 60-minute bars is a demonstration window, not a research sample.
  Confidence intervals are wide by construction.
- Social sentiment is noisy, non-representative, and engagement counts are
  snapshots rather than final totals.
- The lexicon handles common finance terms and negation. Sarcasm, slang and
  code-switching are where it fails; the LLM scorer exists for that reason.
- Telegram keyword search only reaches publicly discoverable channels with web
  previews, so its recall is a lower bound.
- No transaction costs, slippage, borrow costs or liquidity constraints are
  modelled. Signals are research output, not investment advice.
- The demo fixture deliberately contains a planted signal; its accuracy and
  return figures prove the machinery, not a market edge.
- **The live run finds no edge on a ten-day window**: 47.4% direction accuracy
  against a 47.9% majority baseline, IC −0.057, and a next-bar price error of
  0.766% against 0.694% for assuming the price never moves. The demo reaches 60%
  because the fixture plants a signal; the market did not cooperate. Two
  structural reasons are measured in [`docs/live-run.md`](docs/live-run.md):
  LIHKG's search matches thread titles only, so it yields almost nothing per
  ticker, and the Naver stock board is mostly politics and spam rather than
  sentiment about the stock. Both are disclosed in the report itself rather than
  hidden.

---

## Layout

```
config/            assets.json, sources.json
docs/              research.md (contracts, leakage), reproduce.md (actor IDs, inputs,
                   cost), robustness.md (seed sweep), live-run.md (the real pull,
                   what it cost and why it found no edge), preview/ (rendered report)
src/hengagent/     pipeline, ingest, normalize, sentiment, technical, features,
                   validation, model, charts, report, report_assets, cli
tests/             97 deterministic unit + integration tests
run.py             zero-install entrypoint
out/               generated artifacts
```
