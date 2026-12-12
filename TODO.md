# TODO — CWT HengSeng Sentiment Agent

Built from the brief: `CWT HengSeng exchange sentiment Agent - intern task.pdf`.
Two exchanges, five assets each, **two social sources per exchange**, news from
Exa, sentiment features, next-bar price prediction, walk-forward validation,
visual report.

Author: Samar Rai · samarrai2612@gmail.com · v1.1.0

## Research (done)

- [x] Apify synchronous endpoint: `POST /v2/acts/{actor}/run-sync-get-dataset-items`, 300 s cap.
- [x] LIHKG actor `claude_code_reviewer/lihkg-scraper`: `search` mode, `maxItems` is per keyword, ThreadRow field map.
- [x] Naver actor `hgservices/naver-stock-discussion-scraper`: per-stock posts, `dateFrom` is a KST date.
- [x] Telegram actor search of the public Store: AAStocks / ETNet / Futu / Moomoo / Daum have no turnkey actors;
      `lofomachines/telegram-keyword-search-scraper` (keyword discovery, `channel_info` subscribers) and
      `silentflow/telegram-scraper` (channel read, exact `channelSubscribers`) do.
- [x] Verified public previews and live post volume for candidate Telegram channels before committing to any list.
- [x] Exa `/search`: `category=news`, `startPublishedDate`, `contents.text.maxCharacters`, `x-api-key`.
- [x] Yahoo chart v8: `interval=60m&range=10d`, HK/KR symbols, confirmed live (70 HK bars, 61 KR bars).
- [x] Zero heavyweight deps: stdlib only, so it runs anywhere.

## Gap found in v1.0 and closed in v1.1

- [x] v1.0 used **one** social source per exchange (LIHKG, Naver) and therefore
      missed "you must use 2 different sources out of the list per each exchange".
- [x] v1.1 adds Telegram as the second source for both exchanges, with
      per-exchange keyword sets and discovery country.
- [x] v1.0 left `followers` hardcoded to 0. v1.1 populates it from Telegram
      `channel_info` / `channelSubscribers`, and the report shows reach captured.
- [x] v1.0 had no reposts field. v1.1 adds `reposts` and weights it in engagement.

## Build (done)

- [x] Project skeleton, config, asset table with `telegramKeywords` and `sector`
- [x] Models + time/JSON/HTTP utilities with retry, cache, logging
- [x] Ingestion: Apify LIHKG, Apify Naver, Apify Telegram (two actor shapes), Exa news, Yahoo prices
- [x] Synthetic fixture generator covering all four sources, deterministic, planted signal
- [x] Normaliser: alias matching, UTC alignment, dedupe, compact-counter parsing (`1.2K`), both Telegram shapes
- [x] Sentiment: en/zh-HK/ko lexicon, negation, engagement weighting, optional LLM adapter
- [x] Technicals: causal ATR, Wilder RSI, fractal swings, volume profile, floor pivots, ATR clustering
- [x] Position engine: LONG/SHORT/FLAT + entry, 1xATR stop, 2xATR target, R:R, rationale
- [x] Features: 18 per bar including RSI, ATR, support/resistance distance, source count
- [x] Validation: timestamp walk-forward with embargo, no shuffle
- [x] Models: ridge regression, logistic direction, majority/momentum/always-long baselines
- [x] Metrics: accuracy, balanced accuracy, MAE, Spearman IC, bootstrap CI, price MAE/RMSE/MAPE
- [x] Report: coverage panel, sortable per-exchange tables, signal table, SVG equity curve,
      scatter, confusion matrix, feature importance, evidence table, method, limits, watermark
- [x] Report presentation: design tokens, light + dark themes with a header override, AA text
      contrast in both, visible keyboard focus, reduced-motion guard, print palette, sticky
      section rail, one choreographed KPI entrance
- [x] Charts: `currentColor` only, so a single SVG renders in either theme; nice-number axes;
      diverging bars for signed weights; balanced evidence sampling across sources
- [x] CLI: `demo`, `run`, `doctor`, `selftest`, `verify`
- [x] Docs: README, STARTUP, docs/research.md, docs/reproduce.md, SUBMISSION.md

## Test (green)

- [x] Alias matching (en / zh-Hant / ko), no false match on adjacent tickers
- [x] UTC conversion incl. naive timestamps, `Z`, offsets, epoch
- [x] Dedupe across sources
- [x] Sentiment polarity, negation, empty text
- [x] No-lookahead: injecting a future post leaves past feature rows unchanged
- [x] Target alignment: features at bar t predict t+1
- [x] Walk-forward: chronological, embargo respected, no overlap
- [x] Ridge recovers known linear structure
- [x] Yahoo URL carries interval/range; parser tolerates null/short arrays
- [x] Telegram: both actor field shapes, compact counters, follower extraction, unmatched drop
- [x] Telegram keywords cover every asset in both exchanges
- [x] Two social sources declared per exchange
- [x] Technical levels are causal; support below price, resistance above; RSI bounded; flat series neutral
- [x] Position engine: long stop below / target above, short mirrored, thin edge stays flat
- [x] Feature vector length matches `FEATURE_NAMES`
- [x] Live clients: actor URL escaping, bearer header, payload shape, response unwrapping, error payloads, day cache, LIHKG keyword budget, KRX stock codes + KST date, Exa payload + one search per asset
- [x] End-to-end demo: report + metrics produced, deterministic
- [x] Watermark present, removal detected
- [x] CLI smoke test (`doctor`)

100 tests, under one second.

## Fix log (found during build)

- [x] Chinese/Korean negative lexicon weights were merged unsigned, so bearish
      CJK posts scored positive. Caught by `test_negative_korean`.
- [x] Yahoo chart URL was missing `interval` and `range`, so live runs would have
      fetched the default range.
- [x] Logistic regression was gradient descent with 400 epochs per split
      (~minutes on a phone). Replaced with IRLS/Newton.
- [x] Lexicon scoring recompiled 120 regexes per post. Replaced with one Latin
      token pass + one precompiled CJK alternation regex.
- [x] Naver input key was `maxPostsPerStock`; the actor expects `maxResults`.
- [x] Telegram `channel_info` is a dict on one actor and a description string on
      the other, which silently zeroed follower counts. Normaliser now accepts both.
- [x] Tuning hyperparameters against the demo fixture is meaningless — the RNG
      stream shifts whenever the fixture changes. Fixed `ridgeLam=10`,
      `logisticLam=1` a priori and documented that nothing is selected on the
      evaluation window.
- [x] The report had no dark mode, so opening it on a dark desktop meant a white
      flash and a low-contrast page. Both palettes are now declared as tokens,
      with a header control and a stored choice.
- [x] Charts hardcoded hex colours, which would have needed a second copy of every
      drawing for dark mode. Everything is `currentColor` now, driven by classes.
- [x] The predicted-vs-realised scatter had no y-axis ticks: a reader could see
      rank skill but not its scale. Both axes are labelled and round-numbered.
- [x] Feature importance drew a negative weight as a rightward bar, which reads as
      a small positive. Negative now extends left of a centre zero line.
- [x] The evidence table ranked globally, so Telegram's follower counts filled
      every row and LIHKG/Naver evidence never appeared. Ranking is per source.
- [x] The demo banner was a flex container, so its text broke into three columns.
      Block flow now, with the accent on a left border.
- [x] The docs told a reviewer to `cp .env.example .env` but nothing read that file, so the documented first command reported every token as missing. The CLI now loads it, with real environment variables taking precedence.
- [x] The equity curve is a pooled sum of 550 signed returns, not a portfolio
      return. The axis caption and panel copy now say exactly that.

## Live run (done 2026-12-12)

- [x] First live pull: 1,535 posts, 50 news, 655 bars, 120 splits, 600 OOS
      predictions. Direction 50.2% vs 52.3% baseline, IC −0.063. No edge. Written
      up in `docs/live-run.md` with the aggregate evidence committed.
- [x] `run-sync-get-dataset-items` held one connection open for the whole actor
      run; a 15-keyword Telegram search outlived it and the socket was closed
      mid-run, discarding a run that had already been billed. Now: start, poll,
      download.
- [x] A source that fails replays its last successful pull and records it under
      `replayed_from_cache`. Verified for real — Apify credit ran out mid-work and
      the pipeline still produced a complete report.
- [x] Exa `type: "auto"` resolved to a minute-long deep search; one asset took
      88 s and the connection dropped. Now `type: "fast"`, and one asset's
      failure no longer sinks the other nine.
- [x] LIHKG search is a substring match over thread titles: company legal names
      return nothing in ten days, market vocabulary returns plenty. Keyword
      strategy replaced, numeric terms excluded ("700" matches "7000客戶").
- [x] Telegram `languageCode` is not a hard text filter: Cantonese returns under
      `en` and nothing under `zh`; Korean needs `ko`. KRX was silently starved.
- [x] Korean and Cantonese lexicons extended with retail slang (떡상/떡락, 상한가,
      손절, 물림; 爆升/插水, 坐艇, 蟹貨). Naver coverage 22% → 28%, Telegram
      57% → 63%. It did not change the result, because the unmatched remainder is
      politics rather than sentiment.
- [x] Cost measured from the run history: Naver $3.15, Telegram $1.37, LIHKG
      $0.56, total $5.08 — an entire free Apify month in one pull. Defaults
      resized to about $1.20 per run.
- [x] A failed or aborted actor run is still billed (one aborted LIHKG run cost
      $0.42). Noted in the cost documentation.

## Open / next

- [ ] **Apify credit is exhausted for the cycle** (`monthly usage hard limit
      exceeded`, resets 2027-01-11). Options and consequences in `SUBMISSION.md`
      §5.
- [ ] With fresh credit, re-pull LIHKG and KRX Telegram using the corrected
      keyword sets and language code, then re-run to see whether the thin HKEX
      leg improves.
- [ ] Replace the Naver board with a per-ticker source that is actually about the
      stock; the current board is mostly politics and spam.
- [ ] Add a transaction-cost band to the position mapping.
- [ ] Optional: extend the price range beyond 10 days and gate social features by
      availability, for a larger training sample.
