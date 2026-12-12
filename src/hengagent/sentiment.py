"""Multilingual sentiment scoring.

Default scorer is a deterministic en / zh-HK / ko finance lexicon with simple
negation handling, so the demo and tests run offline and reproducibly. An
OpenAI-compatible LLM scorer can be enabled with environment variables and
falls back to the lexicon on any failure.

Scoring is single-pass: one tokeniser for Latin script, one precompiled
alternation regex for CJK. That keeps ~3k posts under a second on a phone.
"""

from __future__ import annotations

import json
import math
import re
from typing import Iterable

from .models import News, Post, Scored
from .util import LOG, env, http_json

_POS_EN = {
    "beat": 1.0, "beats": 1.0, "surge": 1.2, "surges": 1.2, "rally": 1.0,
    "upgrade": 1.0, "bullish": 1.2, "buy": 0.8, "buying": 0.8, "record": 0.8,
    "growth": 0.7, "profit": 0.7, "strong": 0.9, "breakout": 1.1, "upside": 0.9,
    "outperform": 1.0, "gain": 0.7, "gains": 0.7, "jump": 0.9, "soar": 1.2,
    "optimistic": 0.8, "accumulate": 0.8, "raise": 0.6, "raised": 0.6,
    "positive": 0.6, "overweight": 0.9, "improve": 0.7, "improves": 0.7,
}
_NEG_EN = {
    "miss": -1.0, "misses": -1.0, "plunge": -1.2, "plunges": -1.2, "crash": -1.2,
    "downgrade": -1.0, "bearish": -1.2, "sell": -0.8, "selling": -0.8,
    "loss": -0.8, "losses": -0.8, "weak": -0.9, "lawsuit": -0.9, "probe": -0.8,
    "fraud": -1.2, "cut": -0.7, "cuts": -0.7, "cutting": -0.7, "fall": -0.7,
    "falls": -0.7, "drop": -0.7, "drops": -0.7, "slump": -0.9, "negative": -0.6,
    "overvalued": -0.8, "dilution": -0.8, "warning": -0.8, "risk": -0.5,
    "risks": -0.5, "pressure": -0.6,
}
_ZH_POS = {
    "強勁": 1.0, "強勢": 0.9, "強": 0.6, "突破": 1.0, "利好": 1.1, "買入": 0.9,
    "買": 0.7, "看好": 1.0, "上漲": 0.9, "上升": 0.7, "反彈": 0.8, "增長": 0.7,
    "盈利": 0.7, "超預期": 1.1, "目標價上調": 1.1, "上調": 0.7, "創新高": 1.0,
    "樂觀": 0.7, "好轉": 0.7, "回升": 0.8,
    # LIHKG / Cantonese board vocabulary.
    "升": 0.6, "爆升": 1.1, "炒上": 0.9, "上車": 0.5, "撈底": 0.7, "睇好": 1.0,
    "破頂": 1.1, "新高": 0.9, "賺": 0.8, "掂": 0.6, "勁": 0.6, "爆數": 0.9,
    "有錢賺": 1.0, "追貨": 0.7, "搶高": 0.8, "靚價": 0.6,
}
_ZH_NEG = {
    "弱": 0.7, "走弱": 0.9, "跌": 0.8, "下跌": 0.9, "暴跌": 1.3, "利空": 1.1,
    "沽": 0.8, "賣出": 0.8, "賣": 0.7, "虧損": 0.9, "裁員": 0.8, "訴訟": 0.8,
    "造假": 1.2, "違約": 1.1, "下調": 0.8, "風險": 0.6, "憂慮": 0.7,
    "壓力": 0.6, "回落": 0.7, "受壓": 0.8,
    # LIHKG / Cantonese board vocabulary.
    "插水": 1.0, "潛水": 0.8, "坐艇": 0.9, "蟹貨": 0.9, "蝕": 0.8, "止蝕": 0.6,
    "睇淡": 1.0, "爆煲": 1.1, "摸頂": 0.8, "跌穿": 0.9, "失守": 0.9, "慘": 0.5,
    "冇錢賺": 1.0, "走佬": 0.9, "斬倉": 1.0, "死貨": 0.8,
}
_KO_POS = {
    "상승": 0.9, "상승세": 0.9, "급등": 1.2, "호재": 1.1, "매수": 0.9,
    "강세": 1.0, "목표가 상향": 1.1, "상향": 0.6, "실적 개선": 1.0,
    "흑자": 0.8, "반등": 0.8, "긍정적": 0.7, "개선": 0.6,
    # Naver stock-board vocabulary: retail slang and disclosure terms.
    "떡상": 1.2, "상한가": 1.1, "신고가": 0.9, "폭등": 1.1, "수익": 0.6,
    "이익": 0.5, "영업이익": 0.5, "풀매수": 0.9, "매집": 0.5, "대박": 0.8,
    "존버": 0.4, "불타기": 0.7, "강한": 0.6, "좋다": 0.6, "오른다": 0.7,
    "매수세": 0.7, "실적 호조": 1.0,
}
_KO_NEG = {
    "하락": 0.9, "급락": 1.2, "악재": 1.1, "매도": 0.9, "약세": 1.0,
    "목표가 하향": 1.1, "하향": 0.6, "실적 부진": 1.0, "적자": 0.9,
    "우려": 0.6, "리스크": 0.6, "손실": 0.8, "부진": 0.7,
    # Naver stock-board vocabulary: retail slang and disclosure terms.
    "떡락": 1.2, "하한가": 1.1, "신저가": 0.9, "폭락": 1.2, "손절": 0.9,
    "물림": 0.8, "물리": 0.7, "상폐": 1.2, "관리종목": 0.9, "횡령": 1.1,
    "배임": 1.0, "유상증자": 0.8, "감자": 0.7, "공매도": 0.7, "쪽박": 1.0,
    "멸망": 1.1, "나쁘다": 0.6, "내린다": 0.7, "매도세": 0.7, "투자 심리": 0.4,
}

# Negated terms flip sign with this damping, so "not strong" is bearish but
# not as loud as "weak".
_NEGATION_DAMPING = 0.8

_EN_LEXICON: dict[str, float] = {**_POS_EN, **_NEG_EN}
_CJK_LEXICON: dict[str, float] = {}
for _table, _sign in ((_ZH_POS, 1.0), (_ZH_NEG, -1.0), (_KO_POS, 1.0), (_KO_NEG, -1.0)):
    _CJK_LEXICON.update({term: _sign * weight for term, weight in _table.items()})

_CJK_PATTERN = re.compile(
    "|".join(re.escape(term) for term in sorted(_CJK_LEXICON, key=len, reverse=True))
)

_EN_TOKEN = re.compile(r"[a-z']+")
_NEGATORS_EN = frozenset({"not", "no", "never", "without", "isn't", "aren't", "don't", "doesn't", "won't"})
# `唔` is the ordinary Cantonese negator for verbs and adjectives ("唔升",
# "唔好", "唔會"). Without it every Cantonese negation scored the opposite way.
_NEGATORS_ZH = ("不", "沒", "冇", "無", "未", "唔", "勿", "咪", "甭")
_NEGATORS_KO = ("안", "않", "없", "못")

# Compounds that contain a negator glyph but do not negate what follows.
# "不過" is "however" and "無啦啦" is "for no reason"; treating their `不`/`無`
# as a negator inverted the next sentiment term in the most common HK phrasing.
_NON_NEGATING_ZH = (
    "不過", "唔過", "無啦啦", "冇啦啦", "無論", "唔通", "唔單止", "不單", "不只",
    "唔止", "不嬲", "不斷",
)

# Negation is preverbal and adjacent, so only the characters immediately before
# the term count. A wider window turns "唔知幾時跌" (don't know when it falls)
# into a positive statement about falling.
_NEGATION_WINDOW = 3


def _negated(text: str, start: int, negators: tuple[str, ...]) -> bool:
    window = text[max(0, start - _NEGATION_WINDOW):start]
    if not window:
        return False
    for phrase in _NON_NEGATING_ZH:
        window = window.replace(phrase, "\u3000" * len(phrase))
    return any(negator in window for negator in negators)

POSITIVE_CUT = 0.15
NEGATIVE_CUT = -0.15


def _is_hangul(term: str) -> bool:
    return any("\uac00" <= ch <= "\ud7a3" for ch in term)


def lexicon_score(text: str) -> Scored:
    if not text or not text.strip():
        return Scored(score=0.0, label="neutral", confidence=0.0, method="lexicon")

    lowered = text.lower()
    total = 0.0
    hits = 0

    tokens = _EN_TOKEN.findall(lowered)
    for index, token in enumerate(tokens):
        weight = _EN_LEXICON.get(token)
        if weight is None:
            continue
        window = tokens[max(0, index - 3):index]
        if any(negator in _NEGATORS_EN for negator in window):
            weight = -weight * _NEGATION_DAMPING
        total += weight
        hits += 1

    for match in _CJK_PATTERN.finditer(text):
        term = match.group(0)
        weight = _CJK_LEXICON[term]
        negators = _NEGATORS_KO if _is_hangul(term) else _NEGATORS_ZH
        if _negated(text, match.start(), negators):
            weight = -weight * _NEGATION_DAMPING
        total += weight
        hits += 1

    if hits == 0:
        return Scored(score=0.0, label="neutral", confidence=0.2, method="lexicon")

    score = math.tanh(total / 2.5)
    confidence = min(1.0, 0.25 + 0.2 * hits)
    if score >= POSITIVE_CUT:
        label = "positive"
    elif score <= NEGATIVE_CUT:
        label = "negative"
    else:
        label = "neutral"
    return Scored(score=round(score, 4), label=label, confidence=round(confidence, 4), method="lexicon")


class LexiconScorer:
    method = "lexicon"

    def score(self, text: str) -> Scored:
        return lexicon_score(text)


class LLMScorer:
    """OpenAI-compatible chat scorer with lexicon fallback."""

    def __init__(self, base_url: str, api_key: str, model: str, fallback: LexiconScorer | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.fallback = fallback or LexiconScorer()
        self._cache: dict[str, Scored] = {}

    @property
    def method(self) -> str:
        return f"llm:{self.model}"

    def score(self, text: str) -> Scored:
        if not text.strip():
            return Scored(0.0, "neutral", 0.0, self.method)
        cached = self._cache.get(text)
        if cached is not None:
            return cached
        try:
            payload = {
                "model": self.model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a financial sentiment classifier for Hong Kong and Korean equities. "
                            "Return strict JSON: {\"score\": number in [-1,1], \"label\": "
                            "\"positive\"|\"negative\"|\"neutral\"}. Score the post's stance toward the "
                            "ticker, not general mood. Sarcasm and slang must be read in context."
                        ),
                    },
                    {"role": "user", "content": text[:2000]},
                ],
            }
            response = http_json(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                payload=payload,
                timeout=30,
                retries=1,
            )
            content = response["choices"][0]["message"]["content"].strip()
            content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.MULTILINE).strip()
            data = json.loads(content)
            score = max(-1.0, min(1.0, float(data.get("score", 0.0))))
            label = str(data.get("label") or ("positive" if score >= POSITIVE_CUT else "negative" if score <= NEGATIVE_CUT else "neutral"))
            scored = Scored(round(score, 4), label, 0.8, self.method)
            self._cache[text] = scored
            return scored
        except Exception as exc:  # noqa: BLE001 - fallback is the contract
            LOG.warning("LLM scorer failed (%s); using lexicon", exc)
            return self.fallback.score(text)


def make_scorer(use_llm: bool = True) -> LexiconScorer | LLMScorer:
    if not use_llm:
        return LexiconScorer()
    base = env("LLM_BASE_URL")
    key = env("LLM_API_KEY")
    model = env("LLM_MODEL")
    if base and key and model:
        return LLMScorer(base, key, model)
    return LexiconScorer()


def score_posts(posts: Iterable[Post], scorer: LexiconScorer | LLMScorer | None = None) -> list[Post]:
    engine = scorer or LexiconScorer()
    for post in posts:
        result = engine.score(post.text)
        post.score = result.score
        post.label = result.label
        post.confidence = result.confidence
        post.method = result.method
    return list(posts)


def score_news(news: Iterable[News], scorer: LexiconScorer | LLMScorer | None = None) -> list[News]:
    engine = scorer or LexiconScorer()
    for item in news:
        result = engine.score(item.title + "\n" + item.text)
        item.score = result.score
        item.label = result.label
        item.confidence = result.confidence
        item.method = result.method
    return list(news)
