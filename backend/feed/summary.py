"""종목 뉴스 요약과 시장 브리핑: 기사를 Claude로 요약하고 종목·시장마다 한 시간에 한 번만 만든다.
설계 docs/superpowers/specs/2026-12-21-news-llm-summary-design.md·2026-12-21-market-briefing-design.md,
명세서 4.3 news-summary·news-briefing."""
import html
import logging
import re
import time
from datetime import date, datetime, timedelta

import anthropic
from django.conf import settings
from django.core.cache import cache

from feed import es
from market.models import Instrument

log = logging.getLogger(__name__)
METHOD = "news-summary@1"
MAX_TOKENS = 300
TIMEOUT = 15
MAX_CHARS = 400
# 같은 종목을 동시에 연 요청 중 하나만 부른다. 잠금은 호출 시간 초과(15초)보다 넉넉히 잡는다
LOCK_SECONDS = 60
LOCK_WAIT = 8
LOCK_POLL = 0.5
# 실패한 종목을 매 요청 다시 부르지 않게 잠깐 쉰다. 실패는 캐시하지 않아 쉼이 끝나면 다시 만든다
BACKOFF_SECONDS = 600
# 기사 부족은 Claude를 부르지 않아 다시 세도 공짜다. 하루 캐시하면 새벽에 연 종목이 그날 기사가 쌓여도 굳는다
FEW_ARTICLES_TTL = 3600
SYSTEM_PROMPT = (
    "너는 한국어 금융 뉴스 요약 도우미다. 사용자가 주는 한 종목의 기사 제목·설명만 근거로 그 종목에 최근 무슨 일이 있었는지 "
    "한국어로 요약한다. 많이 다뤄진 소식 세 개까지, 소식마다 '- '로 시작하는 한 줄에 한 문장(50자 안쪽)으로 쓴다. "
    "기사에 없는 사실·숫자를 만들지 않는다. 매수·매도·보유 권유, 저평가·고평가 같은 판정, 목표가, 주가 전망·예측, "
    "투자 조언을 쓰지 않는다. 그 줄들 말고 제목·머리말·따옴표 인용은 쓰지 않는다."
)

# 하루 호출 상한을 세는 하루의 시작. 01시 전체 회차(약 2,900회 호출)가 받고 색인하는 시간을 둔다
BOUNDARY_HOUR = 2
# 묶음 대표 말고 따로 보낼 최근 기사 수. 같은 사건 기사를 중복으로 보내지 않아 입력이 약 1,000토큰이다
MAX_EXTRA = 8
# 권유형·판정으로 읽히는 말만 막는다(2026-12-22 사용자 결정). '매수'·'매도'·'추천' 낱말만으로 막으면 순매수·공개매수·
# 자사주 매수 같은 사실 서술까지 걸린다. 걸리면 그 줄만 빠지므로 잘못 걸려도 잃는 것은 한 줄이다. 목록은 필요할 때 고친다
# 주가 전망은 '주가'에 묶인 말과 '~할 것' 예측형만 넣는다. '전망' 하나만 넣으면 '실적 전망' 같은 사실 문장까지 걸린다
BANNED = ("저평가", "고평가", "목표가", "목표주가", "목표 주가", "상승 여력", "하락 여력", "투자 의견", "투자의견",
          "비중 확대", "비중 축소", "주가 전망", "주가 예측", "반등할 것", "상승할 것", "하락할 것", "오를 것", "떨어질 것",
          "매수하세요", "매도하세요", "매수 추천", "매도 추천", "매수 의견", "매도 의견", "매수를 권", "매도를 권",
          "사세요", "파세요", "사야", "팔아야", "추천합니다", "추천드립니다",
    # 같은 권유를 풀어 쓴 꼴이다(진단은 위험 기여·한도 초과를 받아 '줄이세요'로 흐르기 쉽다)
    "매수해야", "매도해야", "매수할 때", "매도할 때", "줄이세요", "늘리세요", "줄이는 것이 좋", "늘리는 것이 좋", "정리하세요")
_TAG = re.compile(r"<[^>]+>")

BRIEFING_METHOD = "news-briefing@1"
BRIEFING_SYSTEM_PROMPT = (
    "너는 한국어 금융 뉴스 브리핑 도우미다. 사용자가 주는 한 시장의 최근 24시간 기사 묶음(대표 제목, 같은 이야기 기사 수, 관련 종목)만 "
    "근거로 그 시장에서 무엇이 많이 다뤄졌는지 한국어로 요약한다. 기사가 가장 많은 이야기 세 개까지, 이야기마다 '- '로 시작하는 "
    "한 줄에 한 문장(50자 안쪽)으로 쓰고 건수는 쓰지 않는다. 기사에 없는 사실·숫자를 만들지 않는다. 매수·매도·보유 권유, "
    "저평가·고평가 같은 판정, 목표가, 주가·시장 전망·예측, 투자 조언을 쓰지 않는다. 그 줄들 말고 제목·머리말·따옴표 인용은 쓰지 않는다."
)
# 시장 전체라 종목 요약(5건)보다 기준을 높인다. 01시 전체 회차가 돌면 시장마다 수백 건이라 평소에는 넘는다
BRIEFING_MIN = 20
BRIEFING_STORIES = 8
# 첫 화면·피드 맨 위에 두 시장이 나란히 놓여, 3~4문장(약 250자)이면 화면을 가린다. 소식마다 한 줄로 나눠 화면이 목록으로
# 그린다(2026-12-21 사용자 요청)
BRIEFING_MAX_TOKENS = 250
BRIEFING_MAX_CHARS = 250
# 묶음마다 보낼 관련 종목 이름 수. 시장 이야기는 여러 종목에 걸쳐 있어 대표 몇 개면 무슨 이야기인지 알 수 있다
BRIEFING_NAMES = 3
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


def _source(row: dict, count: int) -> dict:
    # doc_id는 화면이 근거 링크 클릭을 open_news로 남길 때 쓴다(명세서 4.3 POST /events)
    return {"title": _clean(row["title"]), "url": row["url"], "doc_id": row["doc_id"], "count": count}


def build_input(name: str, market: str, rows: list[dict]) -> tuple[str, int, list[dict]]:
    """최신순 기사 행 → (사용자 프롬프트, 서로 다른 기사 수, 프롬프트에 넣은 기사 순서대로의 근거 출처)."""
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
    # 명세서 4.3 news-summary sources: 프롬프트에 넣은 기사만 근거로 준다(과제 F1308). 묶음은 대표 기사 하나로 센다
    sources = [_source(s, s["count"]) for s in stories] + [_source(r, 1) for r in extra]
    return "\n".join(lines), len({r["doc_id"] for r in rows}), sources


def violates(text: str) -> bool:
    return any(w in text for w in BANNED)


def keep_lines(text: str) -> list[str]:
    """LLM 답에서 금지어에 걸리지 않은 줄. 모든 AI 문장은 한 줄 한 문장으로 시켜 줄 단위로 거른다."""
    return [s for s in (line.strip() for line in text.splitlines()) if s and not violates(s)]


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> list[tuple[float, int]]:
    """(값, 소수 자릿수). 부호는 보지 않는다('-5%'와 '5% 아래'를 같은 숫자로 쓴다)."""
    out = []
    for m in _NUMBER.findall(text):
        s = m.replace(",", "").rstrip(".")
        out.append((float(s), len(s.split(".")[1]) if "." in s else 0))
    return out


def numbers_ok(line: str, facts: str) -> bool:
    """줄의 숫자가 모두 사실 글에 있는가. 줄 숫자의 자릿수로 반올림해 같으면 같은 숫자로 본다(12.34 → 12.3, 12).
    단위 환산(1,234,000원 ↔ 123만 원)은 같게 보지 않는다. 프롬프트가 사실 글의 표기를 그대로 쓰게 시킨다(설계 '공용 생성 틀')."""
    known = [v for v, _ in _numbers(facts)]
    return all(any(abs(f - n) <= 0.5 * 10 ** -d + 1e-9 for f in known) for n, d in _numbers(line))


def llm_lines(text: str, facts: str, limit: int) -> list[str]:
    """해설·진단의 LLM 답 → 금지어·숫자 검사를 통과한 줄(앞의 '- ' 없이) limit개까지."""
    return [s.removeprefix("-").strip() for s in keep_lines(text) if numbers_ok(s, facts)][:limit]


class SummaryUnavailable(Exception):
    pass


def build_briefing_input(market: str, rows: list[dict], names: dict[tuple[str, str], str]) -> tuple[str, int, int, list[dict]]:
    """시장 최근 24시간 기사 행 → (사용자 프롬프트, 서로 다른 기사 수, 묶인 이야기 수, 근거 출처)."""
    # 대표 제목이 금지어에 걸리는 이야기(증권사 목표가·투자 의견 기사)는 뺀다. 모델이 제목을 옮겨 쓰면 그 줄이 빠져
    # 그 이야기가 24시간 창에 남는 동안 회차마다 브리핑이 한 줄씩 비고 다른 이야기가 그 자리를 못 받는다
    stories = [st for st in es.story_groups(rows, top=len(rows)) if not violates(st["title"])][:BRIEFING_STORIES]
    lines = [f"시장: {MARKET_NAME.get(market, market)} 주식", "많이 다뤄진 이야기(대표 제목, 같은 이야기 기사 수, 관련 종목):"]
    for st in stories:
        who = ", ".join(names.get((x["market"], x["symbol"]), x["symbol"]) for x in st["symbols"][:BRIEFING_NAMES])
        lines.append(f"- {_clean(st['title'])} ({st['count']}건, {who})")
    sources = [_source(st, st["count"]) for st in stories]
    return "\n".join(lines), len({r["doc_id"] for r in rows}), len(stories), sources


def call_claude(prompt: str, system: str = SYSTEM_PROMPT, max_tokens: int = MAX_TOKENS) -> str:
    """Claude Messages API를 한 번 부른다. 실패는 모두 SummaryUnavailable(메시지에 키를 넣지 않는다)."""
    # 재시도하면 한 요청이 15초를 넘겨 기다리는 다른 요청(LOCK_WAIT)과 화면이 늦어진다. 실패는 10분 쉼(BACKOFF)이 맡는다
    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=TIMEOUT, max_retries=0)
    try:
        # 짧은 요약이라 생각을 끈다. 켜 두면 생각 토큰이 max_tokens를 먼저 써서 답이 잘린다. 끄기는 Haiku 5.5 같은 일부 모델만
        # effort high 이하에서 받고 Sonnet 5.5·Opus 5.5는 400이라, ANTHROPIC_MODEL을 바꾸면 요약이 늘 unavailable이 된다
        r = client.messages.create(model=settings.ANTHROPIC_MODEL, max_tokens=max_tokens, system=system,
                                   thinking={"type": "disabled"}, output_config={"effort": "low"},
                                   messages=[{"role": "user", "content": prompt}])
    except anthropic.APIStatusError as e:
        # 오류 본문에 요청 일부가 섞여 올 수 있어 상태 코드만 남긴다
        log.warning("뉴스 요약 Claude 응답 %s", e.status_code)
        raise SummaryUnavailable(f"status {e.status_code}") from None
    except anthropic.APIConnectionError as e:
        raise SummaryUnavailable(type(e).__name__) from None
    except anthropic.APIError as e:
        # 응답 검증 실패 같은 나머지 SDK 오류. 새면 로그인 없는 첫 화면 브리핑이 500이 되고 하루 상한 되돌리기·쉼도 건너뛴다
        raise SummaryUnavailable(type(e).__name__) from None
    # 길이 한도에서 잘린 답은 문장이 중간에 끊겨 있다. 거절(refusal)은 요약이 없다
    if r.stop_reason == "max_tokens":
        raise SummaryUnavailable("truncated")
    if r.stop_reason == "refusal":
        raise SummaryUnavailable("refusal")
    text = "".join(b.text for b in r.content if b.type == "text")
    if not text.strip():
        raise SummaryUnavailable("empty")
    return text.strip()


# 종목 요약·브리핑은 매시 새로 만든다(2026-12-21 사용자 결정, 전에는 02시 경계로 하루 한 번). hourly_news가 매시 05분에
# 돌고 색인까지 걸리므로 HH:20부터 그 시각 정각까지 24시간을 요약한다. 정각에 바로 만들면 직전 한 시간 기사가 빠진 채
# 한 시간 동안 굳는다. 하루 호출 상한은 그대로 02시 경계로 센다(summary_day)
SLOT_DELAY = timedelta(minutes=20)


def summary_slot(now: datetime) -> datetime:
    """지금 보일 요약의 창 끝(KST 정각)."""
    return (now - SLOT_DELAY).astimezone(es.KST).replace(minute=0, second=0, microsecond=0)


def slot_expire(end: datetime, now: datetime) -> int:
    """다음 회차(end 한 시간 뒤 HH:20)까지 남은 초."""
    return max(int((end + timedelta(hours=1) + SLOT_DELAY - now).total_seconds()), 1)


def _key(market: str, symbol: str, now: datetime) -> str:
    return f"news-summary:{market}:{symbol}:{summary_slot(now):%Y-%m-%dT%H}"


def _ttl(now: datetime) -> int:
    return max(int((next_boundary(now) - now).total_seconds()), 1)


def cached(market: str, symbol: str, now: datetime) -> dict | None:
    return cache.get(_key(market, symbol, now))


def _base(start: datetime, end: datetime, method: str, min_count: int) -> dict:
    return {"summary": None, "reason": None, "count": 0, "from": start.isoformat(), "to": end.isoformat(),
            "generated_at": None, "model": settings.ANTHROPIC_MODEL or None, "method": method,
            # 화면이 '몇 건 이상이면 요약'을 쓸 때 쓴다(문구에 숫자를 박지 않는다)
            "min_count": min_count, "sources": []}


def get_summary(market: str, symbol: str, name: str, now: datetime) -> dict:
    """그 종목 요약. 창은 summary_slot까지 24시간이고, 처음 부르면 만들어 다음 회차까지 캐시한다.
    못 만들면 summary None과 reason."""
    end = summary_slot(now)

    def fetch():
        prompt, count, sources = build_input(name, market, es.recent_rows(market, symbol, end))
        return prompt, {"count": count, "sources": sources}, None if count >= es.MIN_24H else "few_articles"
    return _generate(_key(market, symbol, now), now, _base(end - timedelta(hours=24), end, METHOD, es.MIN_24H), fetch,
                     SYSTEM_PROMPT, MAX_TOKENS, MAX_CHARS, slot_expire(end, now))


def get_briefing(market: str, now: datetime) -> dict:
    """그 시장 브리핑. 창은 summary_slot까지 24시간이고, 처음 부르면 만들어 다음 회차까지 캐시한다."""
    end = summary_slot(now)

    def fetch():
        rows = es.market_rows(market, end)
        names = {(i.market, i.symbol): i.name for i in Instrument.objects.filter(
            market=market, symbol__in={r["symbol"] for r in rows})}
        prompt, count, n_stories, sources = build_briefing_input(market, rows, names)
        # 최신 BRIEFING_POOL건에서 잘렸으면 24시간을 다 덮지 못한다. 화면이 '24시간'이라고 잘못 말하지 않게 알린다
        extra = {"count": count, "capped": len(rows) >= es.BRIEFING_POOL, "sources": sources}
        # 묶인 이야기가 없으면 보낼 것이 없다(기사가 모두 따로 노는 날)
        return prompt, extra, None if count >= BRIEFING_MIN and n_stories > 0 else "few_articles"
    base = {**_base(end - timedelta(hours=24), end, BRIEFING_METHOD, BRIEFING_MIN), "market": market, "capped": False}
    return _generate(f"news-briefing:{market}:{end:%Y-%m-%dT%H}", now, base, fetch,
                     BRIEFING_SYSTEM_PROMPT, BRIEFING_MAX_TOKENS, BRIEFING_MAX_CHARS, slot_expire(end, now))


def _news_finish(text: str) -> dict | None:
    kept = keep_lines(text)
    return {"summary": "\n".join(kept)} if kept else None


# 해설·진단은 하루 상한의 이만큼까지만 쓴다. 요약·브리핑은 규칙 문장 대체가 없어 상한에 막히면 칸이 비므로 몫을 남긴다(MR !113 리뷰)
AI_SHARE = 0.7


def _plain_fallback(reason: str, base: dict) -> dict:
    return {**base, "reason": reason}


def _generate(key: str, now: datetime, base: dict, fetch, system: str, max_tokens: int, max_chars: int,
              expire: int, *, finish=_news_finish, fallback=_plain_fallback, fallback_ttl: int | None = None,
              share: float = 1.0) -> dict:
    """캐시를 보고 없으면 fetch()가 준 (프롬프트, base에 덧붙일 값, 부족 까닭)으로 한 번 만들어 expire초 둔다.
    뉴스 요약·브리핑·종목 해설·포트폴리오 진단이 잠금·쉼·하루 상한을 함께 쓴다(설계 2026-12-22 '공용 생성 틀').
    finish(text)는 성공 결과에 덧붙일 값(남는 것이 없으면 None), fallback(reason, base)는 LLM 결과를 못 낼 때의 결과다.
    fallback_ttl을 주면 키 없음·쉼·실패·상한 결과도 그만큼 캐시한다(해설·진단의 규칙 문장은 재료 계산을 되풀이하지 않게).
    share는 함께 쓰는 하루 횟수 중 이 호출이 쓸 수 있는 몫이다."""
    hit = cache.get(key)
    if hit is not None:
        return hit

    def soft(reason: str, b: dict) -> dict:
        result = fallback(reason, b)
        if fallback_ttl:
            cache.set(key, result, fallback_ttl)
        return result

    if not (settings.ANTHROPIC_API_KEY and settings.ANTHROPIC_MODEL) or cache.get(key + ":backoff"):
        return soft("unavailable", base)
    # 잠금을 재료 조회보다 먼저 잡는다. 브리핑은 로그인 없는 첫 화면이 부르므로, 회차가 바뀐 직후 몰린 요청이
    # 저마다 기사 3,000건 조회·묶기를 되풀이하지 않게 한다
    if not cache.add(key + ":lock", 1, LOCK_SECONDS):
        waited = 0.0
        while waited < LOCK_WAIT:
            time.sleep(LOCK_POLL)
            waited += LOCK_POLL
            hit = cache.get(key)
            if hit is not None:
                return hit
        # 다른 요청이 만드는 중이라 곧 주 키가 채워진다. 여기서 캐시하면 그 결과를 덮을 수 있다
        return fallback("unavailable", base)
    calls = f"news-summary:calls:{summary_day(now).isoformat()}"
    counted = False
    try:
        prompt, extra, short = fetch()
        # 근거 출처는 요약이 나간 결과에만 싣는다. 못 만든 결과는 base의 빈 목록 그대로다(명세서 4.3 news-summary)
        extra = dict(extra)
        sources = extra.pop("sources", None)
        base = {**base, **extra}
        if short:
            result = {**base, "reason": short}
            cache.set(key, result, min(FEW_ARTICLES_TTL, expire))
            return result
        cache.add(calls, 0, _ttl(now))
        counted = True
        if cache.incr(calls) > settings.NEWS_SUMMARY_DAILY_LIMIT * share:
            # 막힌 시도는 부르지 않았으니 되돌린다. 두면 해설·진단이 막힌 뒤에도 요약·브리핑 몫을 갉아먹는다
            cache.decr(calls)
            result = fallback("daily_limit", base)
            cache.set(key, result, fallback_ttl or expire)
            return result
        text = call_claude(prompt, system, max_tokens)
        kept = None if len(text) > max_chars else finish(text)
        if kept is None:
            # 같은 재료로 다시 불러도 대개 또 걸려 10분마다 부르면 하루 상한을 태운다. 그 회차는 대체 결과로 둔다
            result = fallback("unavailable", base)
            cache.set(key, result, expire)
            return result
        result = {**base, **kept, "generated_at": now.astimezone(es.KST).isoformat(timespec="seconds")}
        # 해설·진단은 기사를 쓰지 않아 fetch가 sources를 주지 않는다. 그 응답에는 키를 만들지 않는다
        if sources is not None:
            result["sources"] = sources
        cache.set(key, result, expire)
        return result
    except es.FeedUnavailable:
        return soft("unavailable", base)
    except SummaryUnavailable:
        # 실패는 하루 상한에서 되돌린다. Claude API가 몇 시간 꺼지면 10분 쉼과 매시 새 회차로 재시도가 쌓여,
        # 살아난 뒤에도 그날 02시까지 모든 요약이 daily_limit으로 막혔다
        if counted:
            cache.decr(calls)
        cache.set(key + ":backoff", 1, BACKOFF_SECONDS)
        return soft("unavailable", base)
    finally:
        cache.delete(key + ":lock")
