# CWT HengSeng Sentiment Agent — Startup Guide

**Samar Rai** · samarrai2612@gmail.com · v1.1.0 · Python 3.10+, stdlib only

**Repo:** <https://github.com/XKILLER2006Y/cwt-sentiment-agent> · **Report:** <https://xkiller2006y.github.io/cwt-sentiment-agent/preview/report.html>

---

## 1. Run it (no keys needed)

```bash
cd cwt-sentiment-agent
python run.py doctor      # config, tokens, actor IDs, output dir
python run.py demo        # synthetic 10-day run, writes out/report.html
python run.py verify      # watermark + sha256 check on the report
python run.py selftest    # 78 unit tests
```

- `demo` is deterministic: same seed → same numbers → same report.
- Open `out/report.html` in any browser. It is one self-contained file.
- Expected demo output: ~3,500 posts across LIHKG / Naver / Telegram · 208 news ·
  600 bars · 55 walk-forward splits · 550 out-of-sample predictions ·
  direction accuracy ~60% vs ~47% majority baseline · price MAPE ~0.5%.
  Synthetic data with a planted signal — a proof of machinery, not a market claim.

## 2. What is measured

| Requirement | Where it shows |
|---|---|
| 2 social sources per exchange | report "Source coverage" panel, `config/sources.json → social` |
| Follower counts | report "Reach captured" card and the evidence table's Followers column |
| Sentiment, direction, position | ranked table columns; entry/stop/target in the signal table |
| Support / resistance | signal table, from fractals + volume profile + pivots, ATR-clustered |
| n+1 price prediction | "Pred n+1" column; `out/predictions.csv` has `pred_price`, `actual_price`, `abs_err` |
| Checked results | "Prediction check": metrics with CIs, equity curve, scatter, confusion matrix |

## 3. Live mode (keys needed)

```bash
export APIFY_TOKEN=apify_api_...
export EXA_API_KEY=exa_...
python run.py run
```

- One LIHKG run (≤15 keywords × 40 threads), one Naver run (5 × 250 posts),
  two Telegram keyword runs (15 keywords × 30 results), 10 Exa news searches,
  10 Yahoo chart calls. Roughly a few dollars in credit per pull; the cache means
  one paid pull per UTC day.
- Partial credentials degrade gracefully: no Apify token and social is skipped,
  no Exa key and news is skipped, prices always load.
- Optional LLM sentiment instead of the built-in lexicon:
  `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` (OpenAI-compatible).
- All knobs are env vars; names are in `.env.example`.

## 4. Actors (for reproduction)

| Role | Actor |
|---|---|
| LIHKG | `claude_code_reviewer/lihkg-scraper` |
| Naver 종목토론실 | `hgservices/naver-stock-discussion-scraper` |
| Telegram (primary) | `lofomachines/telegram-keyword-search-scraper` |
| Telegram (fallback) | `silentflow/telegram-scraper` |

Exact input JSON per actor and the cost table are in `docs/reproduce.md`.
`python run.py doctor` prints the same list, and each run writes the actor IDs
into `out/manifest.json`.

## 5. Outputs (`out/`)

| File | What it holds |
|---|---|
| `report.html` | The deliverable: coverage, ranked tables, signals, validation, evidence |
| `report.html.sha256` | Hash of the report at generation time |
| `metrics.json` | Walk-forward metrics, bootstrap CIs, price error, feature importance, source map |
| `predictions.csv` | Every out-of-sample prediction including predicted and actual price |
| `posts.jsonl` / `news.jsonl` / `bars.jsonl` | Raw evidence per source |
| `manifest.json` | Mode, window, counts, actor IDs, validation settings |

## 6. Watermark — four layers, self-healing

1. `<title>`, `<meta name="author">`, `<meta name="copyright">`, `<html data-author>`, header and footer credit.
2. Four fixed rotated CSS marks inside `#wmg`, offset so deleting one leaves three.
3. Tiled SVG `<text>` — vector, not a text node, survives strip-text edits.
4. Guard script: `MutationObserver` + 900 ms interval rebuilds layers 2–3 from an
   embedded base64 payload; a failed rebuild shows a red `MODIFIED COPY` banner.

`python run.py verify` returns 0 only if every layer and the sha256 sidecar match.

## 7. Layout

```
run.py                  zero-install entrypoint
src/hengagent/          pipeline: ingest → normalize → sentiment → technical → features → model → report
config/assets.json      10 assets, aliases, local-language names, Telegram keywords
config/sources.json     actors, sources per exchange, Exa/Yahoo knobs, validation and position settings
docs/research.md        source contracts, leakage controls, error taxonomy
docs/reproduce.md       actor IDs, exact inputs, cost
SUBMISSION.md           email draft and pre-send checklist
out/                    generated artifacts
```

## 8. Honest limits

- Ten days × 60-minute bars is a demonstration window. CIs are wide by design.
- Social sentiment is noisy, engagement counts are snapshots, no fees or slippage
  modelled. Signals are research output, not advice.
- The demo fixture contains a planted signal; its accuracy and return figures are
  not a performance claim.
- The Telegram keyword actor reaches only publicly discoverable channels, so its
  recall is a lower bound.
