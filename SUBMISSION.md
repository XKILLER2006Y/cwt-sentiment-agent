# Submission package

Everything the brief asks for, in the order it asks for it.

Author: Samar Rai · samarrai2612@gmail.com

---

## Checklist before sending

- [x] Repository pushed — `https://github.com/XKILLER2006Y/cwt-sentiment-agent`.
- [x] `APIFY_TOKEN` and `EXA_API_KEY` supplied (pasted in the email, never committed).
- [x] `python run.py selftest` green — 115 tests.
- [x] `python run.py demo` produced `out/report.html`.
- [x] `python run.py verify` exits 0.
- [x] A real live pull was performed; results in `docs/live-run.md`.
- [ ] **Decide what to do about Apify credit** — see §5. The free month is spent.
- [ ] `report.html` opened in a browser and read once end to end.
- [ ] No secret in the repo: `git grep -iE "apify_api_|exa_|sk-"` returns nothing.

---

## 1. Email

**To:** gilad@crowdwisdomtrading.com
**Subject:** HengSeng sentiment agent — intern assessment (Samar Rai)

```
Hi Gilad,

My submission for the AI agents developer internship assessment.

Repository: https://github.com/XKILLER2006Y/cwt-sentiment-agent
Report:     https://xkiller2006y.github.io/cwt-sentiment-agent/preview/report.html

What it does
------------
A stdlib-only Python pipeline that predicts the next bar's price for five HKEX
and five KRX assets from social sentiment plus news, validated strictly out of
sample.

- Two exchanges, five assets each: 0700.HK / 9988.HK / 3690.HK / 1810.HK /
  1299.HK and 005930.KS / 000660.KS / 035420.KS / 035720.KS / 373220.KS.
- Two different social sources per exchange, as required:
    HKEX  LIHKG (連登) keyword search  +  Telegram keyword search
    KRX   Naver Finance 종목토론실      +  Telegram keyword search
- News via Exa, prices via Yahoo Finance 60-minute bars over the last 10 days.
- Per post: UTC timestamp, text, likes, reposts, views and the author/channel
  follower count where the source exposes it (Telegram is the only one that does).
- 18 features per bar: sentiment level, dispersion, engagement-weighted
  sentiment, mention velocity, reach, social-vs-news divergence, RSI, ATR,
  distance to support and resistance.
- Ridge predicts the next bar's return, logistic predicts direction; both scored
  by timestamp walk-forward with a one-bar embargo and bootstrap intervals
  against majority / momentum / always-long baselines.
- The report sorts each exchange by mentions, sentiment or direction and prints
  per ticker: price, sentiment, direction, position (entry, stop, target),
  support/resistance and the predicted n+1 price.

I ran it live, and it says the signal is not there
--------------------------------------------------
I would rather lead with this than bury it. The full run over ten days of real
data — 1,534 social posts, 50 news documents, 120 walk-forward splits, 600
out-of-sample predictions — scores:

    direction accuracy   47.4%      majority-class baseline  47.9%
    Spearman IC          -0.057     price MAPE               0.766%
                                   price MAPE, no-change     0.694%

No edge, and the price model is beaten by assuming nothing moves. The demo in the
repository reaches 60% only because the offline fixture
plants a weak signal to prove the machinery recovers it without leakage; that is
not a performance claim and the report says so in the document.

What the live run did teach, and what I changed because of it (docs/live-run.md):

- LIHKG's search mode matches thread TITLES only. "騰訊控股" and "Tencent
  Holdings" return nothing in ten days; "港股" and slang like "巴巴" return
  plenty. So the query is now a HK market vocabulary plus short local forms, and
  numeric terms are excluded because "700" matches "7000客戶".
- The Naver stock board is largely politics, argument and spam rather than
  opinion about the stock — 250 posts per KRX name, no directional signal.
- Telegram's languageCode is not a hard text filter: a Cantonese query returns
  Cantonese posts under "en" and zero under "zh", while a Korean query needs
  "ko". Getting this wrong is why my first KRX leg was empty.
- The sync Apify endpoint holds one connection open for the whole actor run; a
  15-keyword Telegram search outlived it and was cut off mid-run, discarding a
  run I had already been billed for. It now starts a run, polls, then downloads.
- A source that fails now replays its last successful pull and records that in
  the manifest instead of aborting a run whose other sources succeeded. That is
  not theory: my Apify credit ran out mid-work and the pipeline still produced a
  complete report.

Reproduce in 30 seconds, no keys
--------------------------------
    git clone https://github.com/XKILLER2006Y/cwt-sentiment-agent
    cd cwt-sentiment-agent
    python run.py selftest     # 115 tests
    python run.py demo         # offline run, writes out/report.html
    python run.py verify       # watermark + sha256 check

Tokens and actor IDs
--------------------
Apify token:  <APIFY TOKEN>
Exa key:      <EXA API KEY>

(The real values are in the email body, never in this repository. `.env` holds
them locally and is gitignored.)

Actors used:
  LIHKG               claude_code_reviewer/lihkg-scraper
  Naver discussions   hgservices/naver-stock-discussion-scraper
  Telegram (primary)  lofomachines/telegram-keyword-search-scraper
  Telegram (fallback) silentflow/telegram-scraper

One thing you should know before you run it: a free Apify account includes $5 of
monthly credit, and the live pull above cost $5.08 — 62% of it on the Naver
actor alone at $0.0025 per post. So that token will return 403
"monthly usage hard limit exceeded" until the cycle resets on 2027-01-11. The
Exa key works normally. The shipped defaults are now sized for about $1.20 per
run, so a fresh free account completes a full pull comfortably, and the measured
cost breakdown is in docs/reproduce.md.

Since I would rather you could verify the claim than take my word for it,
docs/live-run.md has the run's counts, per-source yield, cost and result, and
the committed metrics/manifest are the ones that run produced.

Honest limits
-------------
Ten days of hourly bars is a demonstration window, not a research sample, so the
confidence intervals are wide by construction. The demo fixture plants a signal;
across seven seeds direction accuracy is 60.4-65.5% and IC is always positive,
which shows the harness recovers a known signal reliably and nothing more
(docs/robustness.md). With the social and news blocks removed the model scores
48.4% against a 46.7% baseline, so the sentiment features are what carry the
demo result. No transaction costs or slippage modelled. Signals are research
output, not advice.

Thanks for the time — happy to walk through any part of it.

Samar Rai
samarrai2612@gmail.com
```

---

## 2. What is where

| Brief line | Where to look |
|---|---|
| Sentiment & price ingestion, UTC alignment | `docs/research.md` §2–4, `src/hengagent/normalize.py`, `features.py` |
| Two social sources per exchange | `config/sources.json → social`, report "Source coverage" panel |
| Per-ticker fields | `out/report.html` ranked tables + signal table |
| Sorted visual report | `out/report.html`, sort buttons per exchange |
| Predict n+1 and check | `out/predictions.csv` (`pred_price`, `actual_price`, `abs_err`), report "Prediction check" |
| Actor IDs for reproduction | `docs/reproduce.md` §2, `out/manifest.json → sources.actors` |

---

## 3. Pushing the repository

```bash
cd cwt-sentiment-agent
git init
git add .
git commit -m "CWT HengSeng sentiment agent: two social sources per exchange, walk-forward next-bar price model"
git branch -M main
git remote add origin <YOUR REPO URL>
git push -u origin main
```

`.gitignore` already excludes `out/`, `.env`, caches and `__pycache__`.

If the repo stays private, share it with the reviewer's GitHub account or send a
zip from `python tools/package.py`.

---

## 4. Security notes

- Tokens are pasted in the email only. They are never in the repo, the report or
  the artifacts.
- The Apify token can be scoped/rotated after review; revoke it once the
  assessment is graded.
- `out/cache/` can contain raw third-party data. It is gitignored. Delete it
  before archiving if the reviewer should not see cached responses.
- The live report itself is not committed for the same reason: it quotes
  third-party posts with their author handles. What is committed is the aggregate
  evidence — `docs/live-run/metrics.json` and `manifest.json` — plus the write-up
  in `docs/live-run.md`.

---

## 5. The Apify credit decision (blocking, choose one)

The live pull consumed the free account's entire $5 monthly allowance. That
account is refused with `monthly usage hard limit exceeded` until 2027-01-11, so
the token above cannot be used by the reviewer as-is.

| Option | Cost | Effect |
|---|---|---|
| **Send as-is, with the note already in the email** | $0 | Honest and complete; the reviewer can sign up for a free account in a minute and use their own token, or wait for the reset. The measured cost table proves the pipeline fits in a free month once the defaults are sized correctly. |
| Add billing to the existing Apify account | from ~$39/mo Starter | The included token works immediately for the reviewer. |
| New Apify account, new key in the email | $0 | Fresh $5. Requires a second signup; the email must be rewritten with the new key. |

The email is written for the first option, which needs no action. Do not send a
token that returns 403 without the note explaining why.
