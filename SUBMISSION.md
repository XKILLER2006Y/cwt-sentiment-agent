# Submission package

Everything the brief asks for, in the order it asks for it.

Author: Samar Rai · samarrai2612@gmail.com

---

## Checklist before sending

- [ ] Repository pushed (public or link-shared) — see §3.
- [ ] `APIFY_TOKEN` created and scoped, pasted into the email (not committed).
- [ ] `EXA_API_KEY` created, pasted into the email (not committed).
- [ ] `python run.py selftest` green.
- [ ] `python run.py demo` produced `out/report.html`.
- [ ] `python run.py verify` exits 0.
- [ ] `report.html` opened in a browser and read once end to end.
- [ ] No secret in the repo: `git grep -iE "apify_api_|exa_|sk-"` returns nothing.

---

## 1. Email

**To:** gilad@crowdwisdomtrading.com
**Subject:** HengSeng sentiment agent — intern assessment (Samar Rai)

```
Hi Gilad,

Attached is my submission for the AI agents developer internship assessment.

Repository: https://github.com/XKILLER2006Y/cwt-sentiment-agent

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
- Per post I keep timestamp (UTC), text, likes, reposts, views and the
  author/channel follower count where the source exposes it (Telegram).
- 18 features per bar including sentiment level, dispersion, engagement-weighted
  sentiment, mention velocity, reach, social-vs-news divergence, RSI, ATR and
  distance to support/resistance.
- Ridge predicts the next bar's return, logistic predicts direction, both scored
  by timestamp walk-forward with a one-bar embargo and bootstrap confidence
  intervals against majority / momentum / always-long baselines.
- The report sorts each exchange by mentions, sentiment or direction and prints,
  per ticker: price, sentiment, direction, position (with entry, stop, target),
  support/resistance and the predicted n+1 price.

Reproduce in 30 seconds, no keys
--------------------------------
    git clone https://github.com/XKILLER2006Y/cwt-sentiment-agent
    cd cwt-sentiment-agent
    python run.py selftest     # 82 tests
    python run.py demo         # offline run, writes out/report.html
    python run.py verify       # watermark + sha256 check

Live run
--------
    export APIFY_TOKEN=...
    export EXA_API_KEY=...
    python run.py run

Tokens and actor IDs
--------------------
Apify token:  <SCOPED APIFY TOKEN>
Exa key:      <EXA API KEY>

Actors used:
  LIHKG              claude_code_reviewer/lihkg-scraper
  Naver discussions  hgservices/naver-stock-discussion-scraper
  Telegram (primary) lofomachines/telegram-keyword-search-scraper
  Telegram (fallback) silentflow/telegram-scraper

Exact input JSON per actor, per-run cost and the field contracts are in
docs/reproduce.md and docs/research.md. `python run.py doctor` prints the same
actor list, and every run records the actor IDs in out/manifest.json.

Honest limits
-------------
Ten days of hourly bars is a demonstration window, not a research sample, so the
confidence intervals are wide by construction. The demo fixture deliberately
plants a weak signal to prove the machinery; its numbers are not a performance
claim. To make sure that is not a single-seed artefact I re-ran the same pipeline
across seven seeds: direction accuracy 59.3-65.6%, lift over each seed's own
majority baseline +8.5 to +14.7 points, Spearman IC always positive. The table is
in docs/robustness.md. No transaction costs or slippage are modelled. The report
states all of this in the document itself.

One check that cuts the other way, and I would rather send it than have you find
it: with the social and news blocks removed, the same model scores 51.0% against
a 52.3% majority baseline — no edge at all. The sentiment features are what carry
the result, which is the point of the exercise. Run `python run.py run` with no
credentials to reproduce that number in about six seconds.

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
