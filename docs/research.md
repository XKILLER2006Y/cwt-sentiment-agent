# Research note — CWT HengSeng sentiment brief

Working notes behind the build: what the brief asks for, what each data source
actually returns, where the pipeline can silently lie, and which choices were
made to keep it honest. Contracts were checked against the live actor pages and
API docs on 2026-12-11 and 2026-12-12.

Author: Samar Rai · samarrai2612@gmail.com

---

## 1. Brief → build mapping

| Brief requirement | Implementation |
|---|---|
| Two exchanges, five assets each | `config/assets.json`: HKEX (0700, 9988, 3690, 1810, 1299), KRX (005930, 000660, 035420, 035720, 373220) |
| **Two social sources per exchange** | HKEX: LIHKG + Telegram. KRX: Naver 종목토론실 + Telegram. Declared in `config/sources.json → social` and proven in the report's coverage panel |
| Social posts via Apify | `ingest/apify.py` (LIHKG, Naver), `ingest/telegram.py` (Telegram keyword search) |
| News via Exa | `ingest/exa.py`: `/search` with `category=news`, 10-day `startPublishedDate` |
| Price data | `ingest/prices.py`: Yahoo chart v8, 60-minute bars, 10-day range |
| Timestamps in UTC + bar alignment | `normalize.py` parses every shape to aware UTC; `features.py` buckets by bar window |
| Engagement: likes, reposts, views | `Post.likes / reposts / views`; LIHKG likes+dislikes+replies, Naver views+likes, Telegram views+reactions+forwards |
| **Author follower counts** | Telegram `channel_info` subscriber count / `channelSubscribers`; surfaced in the report's "reach captured" card and evidence table |
| Sentiment features | `features.py`: 18 features across social, news, technical and price |
| Support / resistance | `technical.py`: fractal swings + volume-profile HVN + floor pivots, ATR-clustered |
| Position if any | `technical.py::position_for`: long/short/flat with entry, 1xATR stop, 2xATR target, R:R, rationale |
| Prediction | `model.py`: ridge next-bar return → price, logistic next-bar direction |
| "Check your results" | `pipeline.py::_price_metrics`: MAE / RMSE / MAPE in price units, plus `pred_price` / `actual_price` / `abs_err` per row in `predictions.csv` |
| Validation | `validation.py`: timestamp walk-forward, 1-bar embargo, no shuffle |
| Visual report sorted by mentions/sentiment | `report.py`: per-exchange tables, sortable by mentions / sentiment / direction |
| Reproducibility | `docs/reproduce.md`: actor IDs, exact input JSON, costs |

---

## 2. Source contracts (verified)

### LIHKG — `claude_code_reviewer/lihkg-scraper`

Search mode input:

```json
{
  "mode": "search",
  "keywords": ["騰訊控股", "美團", "阿里巴巴"],
  "order": "desc_reply_time",
  "dateFrom": "10d",
  "maxItems": 40
}
```

- `maxItems` is **per keyword**, not per run.
- `dateFrom` accepts a relative span (`10d`, `12h`, `2w`). Verified live: `10d`
  works; an ISO date (`2026-12-02`) is rejected with HTTP 400, and omitting it is
  also rejected. The schema does not say this — the error message does.
- **Search is a substring match over thread titles, and this is the important
  one.** Verified live over ten days: `騰訊控股` and `Tencent Holdings` match
  nothing at all, `友邦` matches nothing, while `港股` and `股票` match freely and
  slang such as `巴巴` / `阿里` matches. Company legal names are close to useless
  as LIHKG search terms, which is why `config/sources.json → apify.lihkg.marketKeywords`
  holds a broad HK market vocabulary and the per-asset terms are short local
  forms. Attribution is unaffected: the alias index scans the whole post body, so
  a post found by `港股` is still attributed to whichever ticker it names.
- Numeric terms are excluded (`700` matches `7000客戶` and `700呎`).
- Search returns `ThreadRow` records, not replies. Fields used:
  `thread_id`, `title`, `content`, `own_text`, `author`, `reply_count`,
  `like_count`, `dislike_count`, `created_at`, `thread_url`.
- In search/list mode `content` can be null; the normaliser falls back to
  `own_text`, then `title`.
- Billing in search mode is about **$0.002 per thread**.
- LIHKG exposes no author follower count; engagement is likes/dislikes/replies.

### Naver — `hgservices/naver-stock-discussion-scraper`

```json
{
  "stocks": ["005930", "000660", "035420", "035720", "373220"],
  "dateFrom": "2026-12-01",
  "maxResults": 250
}
```

- `stocks` accepts Korean codes, tickers, names, or Naver board URLs.
- `dateFrom` is a **date** in Korea time (`YYYY-MM-DD`), not a relative span.
- `maxResults` is per stock, newest first.
- Output: `stockCode`, `stockName`, `postId`, `title`, `text`, `writtenAt`
  (ISO with `+09:00`), `author`, `isHolderVerified`, `views`, `likes`,
  `dislikes`, `url`.
- The pipeline attributes a post by `stockCode` first, alias matching second.
- Naver exposes no follower count; engagement is views/likes/dislikes.
- **The board is not reliably about the stock.** Measured on the live pull: of
  1,250 posts across the five KRX codes, only 28% contained any finance term the
  lexicon knows, and a large share of the rest is politics, personal argument and
  spam ("아직도 독재 하고 있지만…" is a real row from 005930.KS). Post count is not
  information; this is the main reason the live KRX leg shows no directional
  edge.

### Telegram — `lofomachines/telegram-keyword-search-scraper` (primary)

```json
{
  "mode": "keyword",
  "keywords": ["Tencent", "騰訊", "0700.HK"],
  "maxResultsPerKeyword": 30,
  "afterDate": "10 days",
  "countryCode": "hk",
  "languageCode": "en"
}
```

- Discovers public channels and returns posts whose text matches a keyword;
  every row carries `matched_keywords`.
- `maxResultsPerKeyword` has a hard **minimum of 10** (the schema says so; the
  API rejects 3 with `must be >= 10`).
- **`languageCode` is not a hard text filter, and the right value differs by
  market.** Verified live: a Cantonese query (`騰訊`) returns real Cantonese
  finance posts under `en` and returns **zero** under `zh`; a Korean query
  (`삼성전자`) returns Korean posts under `ko`. So `config/sources.json` uses `en`
  for HKEX and `ko` for KRX. Setting both to `en` silently starved the Korean leg.
- Output used: `text`, `date`, `source_name`, `source_url`, `view_count`,
  `reactions` (dict of emoji → count), `channel_info` (description and
  subscriber count), `matched_keywords`.
- This is the only source in the pipeline that reports an author-side reach
  figure, which is why it carries the brief's follower-count requirement.
- `channel_info` is a dict on this actor and a description string on the
  fallback, so `normalize._channel_info_subscribers` accepts both shapes.

### Telegram — `silentflow/telegram-scraper` (fallback)

```json
{
  "startUrls": ["financialjuice", "bloomberg", "tradingview"],
  "keywords": ["Tencent", "騰訊", "0700.HK"],
  "maxItems": 40,
  "oldestPostDate": "10 days"
}
```

- Output used: `text`, `date` (RFC 3339 UTC), `views` (integer),
  `reactionsCount`, `channelSubscribers` (exact integer), `channelUsername`,
  `channelTitle`, `url`.
- Exact `channelSubscribers` is better than the `10.7M` string shown on the
  public preview; the adapter prefers the exact field when present.

### Exa — `POST /search`

- Auth: `x-api-key` or `Authorization: Bearer`.
- `category: "news"`, `numResults` 1–100, `startPublishedDate` ISO-8601.
- Text extraction: `contents.text.maxCharacters`. The requested 2,000
  characters is comfortably inside the schema.
- Results without a usable `publishedDate` are dropped by the normaliser:
  a news item that cannot be timestamped cannot be aligned to a bar.

### Yahoo — `GET /v8/finance/chart/{symbol}`

- Query params: `interval=60m`, `range=10d`.
- Unauthenticated; a browser user-agent is sent.
- Halted or missing intervals come back as `null` in the quote arrays; the
  parser skips null closes and falls back to close for missing OHLC fields.

### Sources that do not exist as turnkey actors

The brief lists AAStocks, ETNet, Futu/Moomoo and Daum Finance. Searched the
public Apify Store on 2026-12-12 (`GET /v2/store?search=...`):

| Query | Result |
|---|---|
| `aastocks` | no relevant actor |
| `etnet` | no relevant actor |
| `futu`, `moomoo` | no relevant actor |
| `daum finance` | no relevant actor |
| `lihkg` | `claude_code_reviewer/lihkg-scraper` (plus two alternatives) |
| `telegram` | several active actors, `lofomachines` and `silentflow` chosen |

LIHKG and Naver both have dedicated, maintained actors, so those were used.
Telegram is the only remaining brief-listed source that is both available and
exposes a follower/subscriber count, so it is the second source for both
exchanges — with per-exchange keyword sets and discovery country.

---

## 3. Market session geometry

| Exchange | Local session | UTC (winter) | 60m bars/day |
|---|---|---|---|
| HKEX | 09:30–16:00 HKT | 01:30–08:00 | 6–7 |
| KRX | 09:00–15:30 KST | 00:00–06:30 | 6–7 |

Ten calendar days of 60-minute bars yield roughly 60 bars per asset (Yahoo
returned 70 for HK and 61 for KR in the check run). With ten assets that is
~600 rows, enough for ~55 walk-forward test timestamps once the first 40
training rows are reserved. This is a demonstration sample, not a research panel.

---

## 4. Target and leakage controls

- Feature row at bar `t` uses only posts/news with timestamps up to the end of
  bar `t`. The target is `close(t+1) / close(t) - 1`.
- Technical indicators are causal by construction: `levels_at(bars, index)` only
  reads `bars[:index+1]`. `tests/test_telegram_technical.py::test_causality`
  asserts that appending later bars cannot change an earlier level.
- Training rows must satisfy `ts <= test_ts - embargo`, embargo = one bar.
  A training row at `test_ts - 1 bar` has a target ending exactly at the test
  bar's start, so its target cannot overlap the test target.
- Posts and news before the first bar or after the last bar end are dropped
  rather than clamped into the nearest bucket.
- `test_future_post_does_not_change_past_row` injects a future post and asserts
  the earlier feature vector is byte-identical.

---

## 5. Error sources and mitigations

| Failure | Why it happens | Mitigation |
|---|---|---|
| Look-ahead | Aligning a post to a bar by day instead of by timestamp | UTC timestamps, bucket ends, embargo, no-shuffle splits, regression test |
| Timezone drift | LIHKG HKT, Naver KST, Telegram UTC, Exa UTC, Yahoo UTC | Everything converted to aware UTC at parse time |
| Alias collision | `700` matching `17000`, `NAVER` matching `naver.com` | Alphanumeric boundaries; numeric-only aliases excluded from LIHKG keywords |
| Duplicate posts | Same thread returned by several keywords | Dedupe by `(source, post_id, asset)` |
| Stale threads | Search finds old threads with recent replies | Drop items older than the first bar |
| Compact counters | Telegram prints `1.2K`, `9.48M` | `_safe_count` parses suffixes; exact integer fields preferred |
| Two actor shapes | Keyword actor and channel actor disagree on field names | One normaliser that accepts both; unit tests for both |
| Engagement inflation | Likes/views are snapshots, not final | `log1p` compression; engagement-weighted mean alongside the plain mean |
| Language and sarcasm | Lexicon reads words, not intent | en/zh-HK/ko tables with negation; optional LLM scorer with lexicon fallback |
| Short sample | 10 days, 10 assets | Bootstrap CI, majority/momentum/always-long baselines, explicit caveat in report |
| Missing news timestamps | Some search results have no `publishedDate` | Drop, do not impute |
| API caps | Apify sync 300 s, per-keyword limits | Bounded keywords, per-stock caps, disk cache by day |
| Actor schema drift | Public actors evolve | Contracts documented here; live run fails loudly on shape changes |
| Survivorship | Fixed large-cap list chosen today | Stated as a universe choice, not a breadth study |
| Flat market in one asset | A trendless asset produces degenerate levels | ATR floor and a min-edge threshold force flat instead of a fake signal |

---

## 6. Modelling choices

- **Ridge for return.** 18 standardised features, ~600 rows, closed form,
  `lambda = 10`. The signal-to-noise ratio does not justify anything heavier.
- **Logistic for direction.** Fitted by IRLS/Newton with `lambda = 1`; converges
  in under ten iterations, which keeps 55 walk-forward refits cheap.
- **Hyperparameters are fixed a priori**, not tuned per fold. Nothing is selected
  on the test window.
- **Baselines are mandatory.** A 60% direction accuracy means nothing if the
  majority class already gets 47%. The report prints majority, momentum and
  always-long next to the models.
- **Bootstrap CI over out-of-sample hits.** 1,000 resamples, seeded, so the
  interval is reproducible.
- **Feature importance in basis points per standard deviation.** The target is
  a return, so raw coefficients are ~0.005; multiplying by 10,000 makes the
  table readable.
- **Price error in price units.** The brief asks for a predicted price, so
  `pred_price`, `actual_price` and `abs_err` are written per prediction and
  summarised as MAE / RMSE / MAPE.

---

## 7. Feasibility and cost

- Demo: free, deterministic, ~4 seconds.
- Live: one LIHKG run (≤15 keywords × 40 threads, ≈$1.20 at $0.002/thread),
  one Naver run (5 × 250 posts), two Telegram keyword runs (15 keywords × 30
  results each), 10 Exa searches, 10 Yahoo requests. A few dollars at the caps.
- No paid dependency is required to prove the pipeline: the synthetic fixture
  plants a weak, known signal so the walk-forward logic can be tested end to
  end. The report labels that fixture as synthetic on every page.

---

## 8. What this sample cannot prove

Ten days of social chatter on ten large caps is a pipeline demonstration. It
cannot establish a durable edge, and it does not model transaction costs,
slippage, borrow, or liquidity. The report says so in plain language. The
honest claim is: the data path works, the alignment is leak-free, the two-source
requirement is met with real actors, and the validation is chronological.
