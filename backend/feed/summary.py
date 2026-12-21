"""종목 뉴스 요약: 최근 24시간 기사를 OpenAI로 2~3문장 요약하고 종목마다 하루 한 번만 만든다.
설계 docs/superpowers/specs/2026-12-21-news-llm-summary-design.md, 명세서 4.3 news-summary."""
import html
import logging
import re
import time
from datetime import date, datetime, timedelta

import requests
from django.conf import settings
from django.core.cache import cache

from feed import es

log = logging.getLogger(__name__)
METHOD = "news-summary@1"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
MAX_TOKENS = 300
TIMEOUT = 15
MAX_CHARS = 400
# 같은 종목을 동시에 연 요청 중 하나만 부른다. 잠금은 호출 시간 초과(15초)보다 넉넉히 잡는다
LOCK_SECONDS = 60
LOCK_WAIT = 8
LOCK_POLL = 0.5
# 실패한 종목을 매 요청 다시 부르지 않게 잠깐 쉰다. 실패는 캐시하지 않아 쉼이 끝나면 다시 만든다
BACKOFF_SECONDS = 600
# 기사 부족은 OpenAI를 부르지 않아 다시 세도 공짜다. 하루 캐시하면 새벽에 연 종목이 그날 기사가 쌓여도 굳는다
FEW_ARTICLES_TTL = 3600
SYSTEM_PROMPT = (
    "너는 한국어 금융 뉴스 요약 도우미다. 사용자가 주는 한 종목의 기사 제목·설명만 근거로 그 종목에 최근 무슨 일이 있었는지 "
    "2~3문장 한국어로 요약한다. 기사에 없는 사실·숫자를 만들지 않는다. 매수·매도·보유 권유, 저평가·고평가 같은 판정, "
    "목표가, 주가 전망·예측, 투자 조언을 쓰지 않는다. 문장만 쓰고 목록·제목·따옴표 인용은 쓰지 않는다."
)

# 01시 전체 회차(약 2,900회 호출)가 받고 색인하는 데 시간이 걸린다. 정각 01시로 두면 01시 직후 연 종목이
# 그날 기사 없이 하루 종일 고정되므로 한 시간 늦춘다
BOUNDARY_HOUR = 2
# 묶음 대표 말고 따로 보낼 최근 기사 수. 같은 사건 기사를 중복으로 보내지 않아 입력이 약 1,000토큰이다
MAX_EXTRA = 8
# 판정·권유로 읽히는 말. 기사 인용으로 잘못 걸려 요약이 빠지는 쪽을 받아들인다(판정 문장이 나가는 것보다 낫다)
# 주가 전망은 '주가'에 묶인 말과 '~할 것' 예측형만 넣는다. '전망' 하나만 넣으면 '실적 전망' 같은 사실 문장까지 걸린다
BANNED = ("매수", "매도", "저평가", "고평가", "목표가", "목표주가", "목표 주가", "추천", "사야", "팔아야", "상승 여력",
          "하락 여력", "투자 의견", "투자의견", "비중 확대", "비중 축소", "주가 전망", "주가 예측", "반등할 것",
          "상승할 것", "하락할 것", "오를 것", "떨어질 것")
_TAG = re.compile(r"<[^>]+>")
MARKET_NAME = {"kr": "국내", "us": "미국"}


def summary_day(now: datetime) -> date:
    t = now.astimezone(es.KST)
    return (t - timedelta(hours=BOUNDARY_HOUR)).date()


def next_boundary(now: datetime) -> datetime:
    day = summary_day(now) + timedelta(days=1)
    return datetime(day.year, day.month, day.day, BOUNDARY_HOUR, tzinfo=es.KST)


def _clean(s: str | None) -> str:
    # NAVER 응답은 검색어를 <b>로 감싸고 따옴표를 &quot;로 준다
    return html.unescape(_TAG.sub("", s or "")).strip()


def build_input(name: str, market: str, rows: list[dict]) -> tuple[str, int]:
    """최신순 기사 행 → (사용자 프롬프트, 서로 다른 기사 수)."""
    stories = es.story_groups(rows)
    used = set().union(*(s["members"] for s in stories))
    lines = [f"종목: {name} ({MARKET_NAME.get(market, market)})"]
    if stories:
        lines.append("많이 다뤄진 이야기(대표 제목과 같은 이야기 기사 수):")
        lines += [f"- {_clean(s['title'])} ({s['count']}건)" for s in stories]
    extra, seen = [], set(used)
    for r in rows:
        if r["doc_id"] in seen:
            continue
        seen.add(r["doc_id"])
        extra.append(r)
        if len(extra) == MAX_EXTRA:
            break
    if extra:
        lines.append("최근 기사(제목: 설명):")
        lines += [f"- {_clean(r['title'])}: {_clean(r.get('description'))}" for r in extra]
    return "\n".join(lines), len({r["doc_id"] for r in rows})


def violates(text: str) -> bool:
    return any(w in text for w in BANNED)


class SummaryUnavailable(Exception):
    pass


def call_openai(prompt: str) -> str:
    """Chat Completions를 한 번 부른다. 실패는 모두 SummaryUnavailable(메시지에 키를 넣지 않는다)."""
    try:
        r = requests.post(OPENAI_URL, timeout=TIMEOUT,
                          headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                          # max_tokens는 추론 계열 모델이 400으로 거절한다. max_completion_tokens는 지금 채팅 모델이 모두 받는다
                          json={"model": settings.OPENAI_MODEL, "max_completion_tokens": MAX_TOKENS,
                                "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                             {"role": "user", "content": prompt}]})
    except requests.RequestException as e:
        raise SummaryUnavailable(type(e).__name__) from None
    if r.status_code != 200:
        # 오류 본문에 요청 일부가 섞여 올 수 있어 상태 코드만 남긴다
        log.warning("뉴스 요약 OpenAI 응답 %s", r.status_code)
        raise SummaryUnavailable(f"status {r.status_code}")
    try:
        choice = r.json()["choices"][0]
        text = choice["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise SummaryUnavailable("bad response") from None
    # 길이 한도에서 잘린 답은 문장이 중간에 끊겨 있다
    if choice.get("finish_reason") == "length":
        raise SummaryUnavailable("truncated")
    if not isinstance(text, str) or not text.strip():
        raise SummaryUnavailable("empty")
    return text.strip()


def _key(market: str, symbol: str, now: datetime) -> str:
    return f"news-summary:{market}:{symbol}:{summary_day(now).isoformat()}"


def _ttl(now: datetime) -> int:
    return max(int((next_boundary(now) - now).total_seconds()), 1)


def cached(market: str, symbol: str, now: datetime) -> dict | None:
    return cache.get(_key(market, symbol, now))


def get_summary(market: str, symbol: str, name: str, now: datetime) -> dict:
    """그날(02시 경계) 그 종목 요약. 처음 부르면 만들고 다음 경계까지 캐시한다. 못 만들면 summary None과 reason."""
    key = _key(market, symbol, now)
    hit = cache.get(key)
    if hit is not None:
        return hit
    base = {"summary": None, "reason": None, "count": 0, "from": (now - timedelta(hours=24)).isoformat(),
            "to": now.isoformat(), "generated_at": None, "model": settings.OPENAI_MODEL or None, "method": METHOD,
            # 화면이 '몇 건 이상이면 요약'을 쓸 때 쓴다(문구에 숫자를 박지 않는다)
            "min_count": es.MIN_24H}
    unavailable = {**base, "reason": "unavailable"}
    if not (settings.OPENAI_API_KEY and settings.OPENAI_MODEL) or cache.get(key + ":backoff"):
        return unavailable
    try:
        rows = es.recent_rows(market, symbol, now)
    except es.FeedUnavailable:
        return unavailable
    prompt, count = build_input(name, market, rows)
    base["count"] = count
    if count < es.MIN_24H:
        result = {**base, "reason": "few_articles"}
        cache.set(key, result, min(FEW_ARTICLES_TTL, _ttl(now)))
        return result
    if not cache.add(key + ":lock", 1, LOCK_SECONDS):
        waited = 0.0
        while waited < LOCK_WAIT:
            time.sleep(LOCK_POLL)
            waited += LOCK_POLL
            hit = cache.get(key)
            if hit is not None:
                return hit
        return {**unavailable, "count": count}
    try:
        calls = f"news-summary:calls:{summary_day(now).isoformat()}"
        cache.add(calls, 0, _ttl(now))
        if cache.incr(calls) > settings.NEWS_SUMMARY_DAILY_LIMIT:
            result = {**base, "reason": "daily_limit"}
            cache.set(key, result, _ttl(now))
            return result
        text = call_openai(prompt)
        if violates(text) or len(text) > MAX_CHARS:
            # 같은 기사로 다시 불러도 대개 또 걸려(공개매수·자사주 매수 기사 등) 10분마다 부르면 하루 상한을 태운다.
            # 그날은 요약 없이 둔다
            result = {**unavailable, "count": count}
            cache.set(key, result, _ttl(now))
            return result
        result = {**base, "summary": text, "generated_at": now.astimezone(es.KST).isoformat(timespec="seconds")}
        cache.set(key, result, _ttl(now))
        return result
    except SummaryUnavailable:
        cache.set(key + ":backoff", 1, BACKOFF_SECONDS)
        return {**unavailable, "count": count}
    finally:
        cache.delete(key + ":lock")
