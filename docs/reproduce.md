# Reproducing a live run

Everything needed to re-run this pipeline against live data: which Apify actors,
the exact input each one receives, which keys are required, and what it costs.

Author: Samar Rai · samarrai2612@gmail.com

---

## 1. What the submission email should carry

The brief asks for "APIFY / exa tokens and actor IDs used for scraping (so we can
reproduce your pipeline)".

Send:

1. Repository link.
2. A **scoped Apify token** (Apify Console → Settings → Integrations → API tokens).
3. An **Exa API key** (dashboard.exa.ai → API Keys).
4. The actor IDs listed in §2 (also printed by `python run.py doctor` and stored in
   `out/manifest.json`).

Never commit keys. `.env` is gitignored; `.env.example` carries only names.

---

## 2. Actors used

| Role | Actor ID | Pricing model | What it returns |
|---|---|---|---|
| HKEX social 1 | `claude_code_reviewer/lihkg-scraper` | pay per event, ~$0.002/thread | LIHKG search results: `thread_id`, `title`, `content`, `own_text`, `author`, `reply_count`, `like_count`, `dislike_count`, `created_at`, `thread_url` |
| KRX social 1 | `hgservices/naver-stock-discussion-scraper` | pay per event | Naver 종목토론실 posts: `stockCode`, `postId`, `title`, `text`, `writtenAt`, `author`, `isHolderVerified`, `views`, `likes`, `dislikes`, `url` |
| Social 2 (both) | `lofomachines/telegram-keyword-search-scraper` | pay per result, from $2.50/1 000 | Telegram posts: `text`, `date`, `source_name`, `source_url`, `view_count`, `reactions`, `channel_info` (subscriber count), `matched_keywords` |
| Social 2 fallback | `silentflow/telegram-scraper` | pay per result | Fixed-channel read: `text`, `date`, `views`, `reactionsCount`, `channelSubscribers`, `channelUsername`, `channelTitle`, `url` |
| News | Exa `/search` (REST) | per search + content | `title`, `url`, `publishedDate`, `text` |
| Prices | Yahoo chart v8 (REST) | free | 60-minute OHLCV |

The Telegram fallback is only called when the keyword actor returns zero rows for
an exchange. Switch providers with `apify.telegram.provider` in
`config/sources.json` (`keyword_search` or `channel`).

---

## 3. Exact inputs sent

### LIHKG — one run, HKEX keywords

```json
{
  "mode": "search",
  "order": "desc_reply_time",
  "dateFrom": "10d",
  "maxItems": 40,
  "keywords": ["Tencent Holdings", "騰訊控股", "騰訊", "Alibaba Group", "阿里巴巴",
               "美團", "Meituan", "小米", "Xiaomi", "友邦", "AIA Group", "3690", "..."]
}
```

`maxItems` is **per keyword**, not per run. Numeric-only aliases are excluded
because "700" matches noise on LIHKG. Keywords are built by `telegram`/`apify`
keyword builders from `config/assets.json`; at most 3 per asset.

### Naver — one run, KRX stocks

```json
{
  "stocks": ["005930", "000660", "035420", "035720", "373220"],
  "dateFrom": "2026-12-01",
  "maxResults": 250
}
```

`dateFrom` is a **date in Korea time**, computed as `now(KST) - lookback days`.

### Telegram — one run per exchange

```json
{
  "mode": "keyword",
  "keywords": ["Tencent", "騰訊", "0700.HK", "Alibaba", "阿里巴巴", "9988.HK", "..."],
  "maxResultsPerKeyword": 30,
  "afterDate": "10 days",
  "countryCode": "hk",
  "languageCode": "en"
}
```

For KRX the same call uses the Korean keyword set and `countryCode: "kr"`.

Fallback shape (`silentflow/telegram-scraper`):

```json
{
  "startUrls": ["financialjuice", "bloomberg", "tradingview"],
  "keywords": ["Tencent", "騰訊", "0700.HK", "..."],
  "maxItems": 40,
  "oldestPostDate": "10 days"
}
```

### Exa — one search per asset

```json
{
  "query": "Tencent Holdings (0700.HK) stock news, earnings, analysts",
  "type": "auto",
  "category": "news",
  "numResults": 5,
  "startPublishedDate": "<now - 10d, ISO-8601 UTC>",
  "contents": { "text": { "maxCharacters": 2000 } }
}
```

### Yahoo — one request per asset

```
GET https://query1.finance.yahoo.com/v8/finance/chart/0700.HK?interval=60m&range=10d
```

No key, no cookie. A browser user-agent is sent.

---

## 4. Run it

```bash
git clone <repo> && cd cwt-sentiment-agent
cp .env.example .env          # paste APIFY_TOKEN and EXA_API_KEY
python run.py doctor          # should print "live mode : ready"
python run.py run             # live pipeline, writes out/
```

Rerunning within the same UTC day reuses `out/cache/` and spends nothing.
Use `--out` to write elsewhere, `--days` to change the lookback.

---

## 5. What the pull actually costs

Measured from the Apify run history on 2026-12-12, not estimated:

| Actor | Pull | Measured |
|---|---|---:|
| Naver | 5 stocks × 250 posts | **$3.15** ($0.0025/post) |
| Telegram | 2 exchanges × 15 keywords × 30 | **$1.37** |
| LIHKG | 15 keywords × 40 threads | **$0.56** |
| Exa | 10 searches × 5 results | free tier |
| Yahoo | 10 requests | $0 |
| | | **$5.08** |

Three things the first live pull taught the configuration:

1. **A failed run is not free.** An aborted LIHKG run still billed $0.42.
2. **Naver is the expensive one**, not Telegram. 5 × 250 posts was 62% of a free
   month.
3. **A free Apify account is $5/month.** The shipped defaults therefore pull
   Naver 100/stock, LIHKG 25/keyword and Telegram 10/keyword, targeting roughly
   $1.20 for a complete run. Raise any of them in `config/sources.json` and the
   cost rises linearly with returned rows.

---

## 6. What a reviewer should check first

```bash
python run.py selftest    # 100 tests, <1 s
python run.py demo        # deterministic offline run, no keys
python run.py verify      # watermark + sha256 of the generated report
```

Then open `out/report.html` and look at:

- **Source coverage** — two sources per exchange with live post counts.
- **Predicted n+1** in each ranked table, and `predictions.csv` for the
  prediction-by-prediction `pred_price` / `actual_price` / `abs_err`.
- **Prediction check** — accuracy against the majority baseline, the confidence
  interval, the cumulative signed return, and the confusion matrix.
- **Evidence** — the posts behind the sentiment numbers, balanced across
  sources, including follower counts where the source exposes them (Telegram).
- **The header theme control** — flips light/dark without a reload and remembers
  the choice; the report also follows the OS setting on first open.

---

## 7. Determinism

`demo` is fully deterministic: same seed (`HENGAGENT_SEED`, default 7) gives the
same dataset, the same metrics and byte-identical `metrics.json`. Two runs into
different directories are compared by the test suite.

`live` is not deterministic by nature — the data changes. Cached raw responses
are stored under `out/cache/` with a UTC-day key so a reviewer can replay what a
given run saw without paying twice.
