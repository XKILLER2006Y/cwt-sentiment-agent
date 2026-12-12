# The live run — what actually happened

Author: Samar Rai · samarrai2612@gmail.com

Everything else in this repository is reproducible offline. This page is the one
part that cannot be: it records a real pull of the Apify actors and the Exa API,
what it cost, what came back, and what the model did with it.

Reproduce it yourself with your own tokens:

```bash
cp .env.example .env        # APIFY_TOKEN, EXA_API_KEY
python run.py run           # writes out/report.html from live data
```

---

## Headline

**The live pipeline runs end to end and finds no edge on a ten-day window.**

Direction accuracy 47.4% against a 47.9% majority-class baseline, Spearman IC
−0.057, and a next-bar price error of 0.766% against 0.694% for assuming the
price never moves. That is the honest result, and it is in the report rather than
sanded off. The demo fixture reaches 60% because it *plants* a signal; the live
market did not cooperate over these ten days.

| | Demo (fixture) | Live (real) |
|---|---:|---:|
| Posts | 3,501 | 1,534 |
| News documents | 208 | 50 |
| Bars | 600 | 655 |
| Walk-forward splits | 55 | 120 |
| Out-of-sample predictions | 550 | 600 |
| Direction accuracy | 60.4% | **47.4%** |
| Majority baseline | 46.7% | **47.9%** |
| Spearman IC | +0.289 | **−0.057** |
| Price MAPE | 0.514% | 0.766% |
| Price MAPE, no-change baseline | 0.542% | **0.694%** |

These figures come from the run re-executed after the audit fixes of
2026-12-12, replayed from the same cached pull so the raw inputs are identical.
Two corrections moved them: exactly-flat bars were being labelled "down" and
scored as directional (43 of 600), and the Cantonese lexicon read `唔` as
positive. Both were defects, not tuning; the earlier run reported 50.2% against
52.3%.

The 95% interval is now clustered by bar clock rather than by row, because ten
assets share each timestamp and consecutive hours of one asset are correlated.
On that basis the logistic direction score is **42.1–52.4%** and the majority
baseline is **41.3–54.4%**: the intervals overlap almost completely, which is the
honest reading. The ridge sign scored 49.7%, also inside that band.

The numbers are committed rather than retyped: [`live-metrics.json`](live-metrics.json)
and [`live-manifest.json`](live-manifest.json) are the two files that run produced.
The manifest carries `replayed_from_cache` naming the four sources whose rows
came from the recorded pull, because the account's credit ran out mid-work.

The demo proves the machinery recovers a known signal without leakage. The live
run asks whether the signal is there. Over these ten days it is not.

---

## What the sources actually yielded

Posts per asset inside the window, after alias attribution:

| Exchange | Asset | LIHKG | Naver | Telegram | Total |
|---|---|---:|---:|---:|---:|
| HKEX | 0700.HK Tencent | 0 | — | 78 | 78 |
| HKEX | 9988.HK Alibaba | 1 | — | 45 | 46 |
| HKEX | 3690.HK Meituan | 0 | — | 27 | 27 |
| HKEX | 1810.HK Xiaomi | 2 | — | 78 | 80 |
| HKEX | 1299.HK AIA | 0 | — | 33 | 33 |
| KRX | 005930.KS Samsung | — | 250 | 0 | 250 |
| KRX | 000660.KS SK Hynix | — | 250 | 0 | 250 |
| KRX | 035420.KS NAVER | — | 250 | 8 | 258 |
| KRX | 035720.KS Kakao | — | 250 | 2 | 252 |
| KRX | 373220.KS LG Energy | — | 250 | 4 | 254 |

Two conclusions, both uncomfortable and both in the report:

**LIHKG is a near-zero per-ticker source.** Its `search` mode is a substring
match over thread *titles*. Over ten days "騰訊控股" and "Tencent Holdings" match
nothing; "騰訊" matched nothing attributable; what does appear is "港股", "股票"
and slang like "巴巴". The keyword strategy was changed to a broad HK market
vocabulary plus short local forms, but the residual truth is that a general
Cantonese forum does not discuss these five tickers often enough in ten days to
carry a per-name sentiment signal. The brief's "two social sources per exchange"
is satisfied structurally on HKEX and *thinly* in practice, which is why the
coverage table shows the counts rather than a checkmark.

**The Naver stock board is mostly not about the stock.** The actor returns the
discussion board for a code, and a large share of those posts are politics,
personal arguments and spam — "아직도 독재 하고 있지만…" is a real row from
005930.KS. That is why Samsung and SK Hynix have 250 posts each and still no
directional signal: volume is not information.

**Telegram carries HKEX and not KRX.** With `languageCode: ko` the Korean query
returns rows, but almost none mention the KRX tickers; the Korean Telegram
finance channels found were market-wide rather than per-name.

---

## Sentiment coverage

A lexicon only says something when it matches. Share of posts where it did:

| Source | Posts | Scored | Before lexicon extension |
|---|---:|---:|---:|
| LIHKG | 5 | 60% | 60% |
| Naver | 1,250 | 28% | 22% |
| Telegram | 280 | 63% | 57% |

Extending the Korean and Cantonese tables (retail slang: 떡상/떡락, 상한가,
손절, 물림; 爆升/插水, 坐艇, 蟹貨) moved Naver from 22% to 28%. It did not move
the result, because the unmatched remainder is not sentiment-bearing text — it is
politics and small talk.

---

## What the pull cost

Measured from the Apify run history, not estimated:

| Actor | Runs | USD |
|---|---:|---:|
| `hgservices/naver-stock-discussion-scraper` | 2 | 3.15 |
| `lofomachines/telegram-keyword-search-scraper` | 7 | 1.37 |
| `claude_code_reviewer/lihkg-scraper` | 11 | 0.56 |
| **Total** | 20 | **5.08** |

Two facts worth knowing before you run it:

1. **A failed run is not free.** One aborted LIHKG run still billed $0.42.
2. **Naver dominates the bill** at $0.0025 per post — 5 stocks × 250 posts was
   $3.15, i.e. 62% of a free month in one pull.

The free Apify tier is $5 per month and this window's credit was consumed, mostly
by oversized first pulls. The shipped defaults are therefore much smaller —
Naver 100/stock, LIHKG 25/keyword, Telegram 10/keyword — which puts a complete
run near $1.20 instead of $5.08.

---

## What this taught the code

Every finding above became a fix, and every fix has a test:

- The sync Apify endpoint held one HTTP connection open for the whole actor run;
  a 15-keyword Telegram search outlived it and the socket was closed mid-run,
  discarding a run that had already been billed. Now: start, poll, download.
- A source that fails (out of credit, outage) replays its last successful pull
  and says so, instead of aborting a run whose other sources succeeded. The
  manifest carries `replayed_from_cache`.
- Exa `type: "auto"` resolved to a minute-long deep search; one asset's search
  took 88 s and the connection dropped. Now `type: "fast"`, and one asset's
  failure no longer sinks the other nine.
- LIHKG keywords are the market vocabulary posters actually use, not company
  legal names, and numeric terms are excluded because "700" matches "7000客戶".
- Korean Telegram needed `languageCode: ko`; Cantonese returns fine under `en`,
  Chinese (`zh`) returns nothing.

The last of these is why this page exists at all: none of it is visible from the
demo fixture, and all of it would have surfaced on a reviewer's first live run.
