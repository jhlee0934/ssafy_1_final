"""종목 AI 해설: 서버가 만든 사실 글로 LLM이 그 숫자가 뜻하는 바를 세 문장 안쪽으로 해석한다. 상세를 열 때 만들고 그 종목 점수 기준일마다 한 번이다.
설계 docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md '종목 해설', 명세서 4.3 commentary."""
from datetime import date, datetime

from django.conf import settings
from django.core.cache import cache

from feed import es, summary
from market.models import Fundamentals, Instrument, RiskScore, VolForecast
from market.names import short_name
from market.queries import fundamentals_as_of, sector_stats

METHOD = "commentary@2"
MAX_LINES = 3
# 해석 문장은 줄마다 90자 안쪽을 부탁하지만 조금 넘겨도 버리지 않게 글자 한도에 여유를 둔다.
# 한글은 글자당 토큰이 많아 토큰 한도가 빠듯하면 답이 잘려(max_tokens) 통째로 버려진다
MAX_TOKENS = 700
MAX_CHARS = 450
# 규칙 문장(키 없음·쉼·실패·상한)은 짧게만 둔다. 상한이 풀리거나 Claude API가 살아나면 LLM 문장으로 바뀌어야 한다
RULE_TTL = 600
# 키에 점수 기준일이 들어 있어 새 점수가 들어오면 키가 바뀐다. 만료는 주말·연휴에 금요일 해설을 이어 쓸 만큼만 둔다
EXPIRE = 8 * 86400
NO_SCORE_TTL = 3600
# frontend/src/copy.js의 GRADE_NAMES·EVENT_NAMES와 같은 이름이다(화면과 해설이 같은 말을 쓴다)
GRADE_NAMES = ("매우 낮음", "낮음", "보통", "높음", "매우 높음")
EVENT_NAMES = {"dilution": "희석성 공시", "shelf": "증권 일괄신고", "delisting_notice": "상장 유지 요건 통지",
               "bankruptcy": "파산·회생", "restatement": "재무제표 정정", "auditor_change": "감사인 변경",
               "late_filing": "보고서 제출 지연"}
BRANCHES = (("vol", "s_vol", "변동성"), ("drawdown", "s_drawdown", "하락"), ("liquidity", "s_liquidity", "유동성"),
            ("financial", "s_financial", "재무"))
# 2026-12-22 사용자 결정: 화면에 이미 있는 숫자를 다시 읽지 말고 그 숫자가 뜻하는 위험의 구조를 옆에서 짚어 주듯 쓴다
SYSTEM_PROMPT = (
    "너는 한 종목의 위험을 옆에서 짚어 주는 한국어 투자 위험 해설가다. 사용자가 주는 사실 목록만 근거로, "
    "이 종목의 위험이 주로 어디서 나오고 어떤 성격인지 해석한다. 점수와 비율은 화면에 이미 보이므로 숫자를 쓰지 않고 "
    "사실 목록의 말로 풀어 쓴다: 어느 갈래가 위험을 끌어올리는지, 같은 업종 안에서 어떤 편인지, 최근 공시·기사·추세가 무엇을 더하는지. "
    "기사량의 기간은 사실 목록 표기('n월 n일 n시까지 24시간')를 그대로 쓰고 '최근'으로 바꾸지 않는다. "
    "사실 목록에 없는 사실·이름·원인을 지어내지 않는다. 두세 문장, 문장마다 '- '로 시작하는 한 줄(90자 안쪽)에 쓰고 "
    "모든 문장을 '~습니다', '~입니다'로 끝낸다. "
    "매수·매도·보유 권유, 저평가·고평가 같은 판정, 목표가, 주가 전망·예측, 투자 조언을 쓰지 않는다. "
    "그 줄들 말고 제목·머리말은 쓰지 않는다."
)


def key(market: str, symbol: str, as_of: date) -> str:
    # 문장 방식이 바뀌면(METHOD) 예전 해설을 캐시에서 다시 쓰지 않는다
    return f"{METHOD}:{market}:{symbol}:{as_of.isoformat()}"


def cached(inst: Instrument, as_of: date) -> dict | None:
    return cache.get(key(inst.market, inst.symbol, as_of))


def build_facts(inst: Instrument, as_of: date, now: datetime) -> dict | None:
    """해설 재료. 그 기준일 점수가 없으면 None(신규 상장·자료 부족·일부 ETF). PER·PBR 백분위는 판정으로 읽혀 넣지 않는다."""
    # feed.views가 이 모듈을 부르므로 위에서 부르면 순환 임포트다
    from feed.views import disclosure_digest
    rs = RiskScore.objects.filter(instrument=inst, as_of=as_of).first()
    if rs is None or rs.total is None or rs.grade is None:
        return None
    vf = VolForecast.objects.filter(instrument=inst, as_of=as_of).first()
    fund_as_of = fundamentals_as_of(inst.market).get(inst.market)
    fund = Fundamentals.objects.filter(instrument=inst, as_of=fund_as_of).first() if fund_as_of else None
    # sector_stats는 값이 있는 종목이 MIN_PEERS(5)보다 적으면 중앙값을 None으로 준다
    stats = sector_stats(inst.market, as_of, fund_as_of).get(inst.sector) if inst.sector and not inst.is_etf else None
    events = [(EVENT_NAMES.get(e["event_type"], "기타 주의 공시"), e["count"])
              for e in disclosure_digest(inst, now)["events"]]
    until = es.anchor(now)
    try:
        # 배수는 01시 회차 창이라 하루 동안 같다(해설이 하루 고정이므로 매시 바뀌는 대표 제목은 넣지 않는다, 설계 결정 5)
        news = es.news_digest(inst.market, inst.symbol, until)
    except es.FeedUnavailable:
        news = {"ratio": None, "count_24h": None}
    # 명세서 3.2: 희석성 공시(s_event)는 갈래 평균이 아니라 총점에 더하는 페널티라 갈래와 따로 둔다
    return {"name": short_name((inst.name or "").strip(), inst.market) or inst.symbol, "grade": rs.grade,
            "branches": {k: getattr(rs, col) for k, col, _ in BRANCHES if getattr(rs, col) is not None},
            "penalty": rs.s_event,
            "suspended": rs.suspended, "sigma_ann": vf.sigma_ann if vf else None,
            "sector_median": stats["sigma_ann_median"] if stats else None,
            "ma200_gap": fund.ma200_gap if fund else None, "ma200_days": fund.ma200_days if fund else None,
            "events": events, "news_ratio": news["ratio"], "news_until": until}


def _branch_level(v: float) -> str:
    return "높음" if v >= 70 else "중간" if v >= 40 else "낮음"


def _versus(s: float, m: float) -> str:
    r = s / m if m else 1
    if r >= 1.3:
        return "같은 업종보다 훨씬 크게 출렁이는 편"
    if r > 1.05:
        return "같은 업종보다 조금 더 크게 출렁이는 편"
    if r >= 0.95:
        return "같은 업종과 비슷하게 출렁이는 편"
    return f"같은 업종보다 {'조금' if r > 0.75 else '훨씬'} 덜 출렁이는 편"


# 화면의 변동성 다섯 단계 경계(frontend/src/copy.js VOL_STEPS)와 같다
VOL_STEPS = (0.3, 0.4, 0.5, 0.65)


def _calm(sigma: float) -> str:
    # 다섯 단계를 세 갈래로 묶는다
    step = sum(sigma >= x for x in VOL_STEPS) + 1
    return "잔잔한 편" if step <= 2 else "보통" if step == 3 else "큰 편"


def _ma200(f: dict) -> str:
    g, d = abs(f["ma200_gap"]), f["ma200_days"]
    how = "크게" if g >= 0.2 else "조금" if g >= 0.05 else "살짝"
    side = "위" if f["ma200_gap"] >= 0 else "아래"
    span = "" if d is None else ", " + ("며칠째" if d < 10 else "몇 주째" if d < 60 else "몇 달째" if d < 250 else "한 해 넘게")
    return f"주가는 200일 이동평균보다 {how} {side}{span}"


def _news(ratio: float) -> str:
    return ("평소보다 크게 많음" if ratio >= 2 else "평소보다 다소 많음" if ratio > 1.2 else "평소 수준" if ratio >= 0.8
            else "평소보다 적음")


def _until(f: dict) -> str:
    # 해설은 점수 기준일(국내 18:30)마다 바뀌고 기사 창은 01시 회차라 먼저 넘어간다. '최근 24시간'이라 쓰면 하루 넘게 틀린다
    t = f["news_until"].astimezone(es.KST)
    return f"{t.month}월 {t.day}일 {t.hour:02d}시까지 24시간"


def facts_text(f: dict) -> str:
    """LLM에 줄 사실. 숫자를 주면 화면에 이미 있는 점수·비율을 그대로 읽어서(2026-12-22 실제 호출로 확인) 서버가 미리 말로 푼다.
    숫자 검사(summary.llm_lines)가 이 글에 없는 숫자가 든 줄을 빼므로 LLM 문장에도 숫자가 남지 않는다."""
    names = {k: n for k, _, n in BRANCHES}
    lines = [f"종목: {f['name']}", f"위험 등급: '{GRADE_NAMES[f['grade'] - 1]}'(다섯 단계, 높을수록 위험)"]
    if f["branches"]:
        # '유동성 낮음'만 쓰면 LLM이 '거래가 얇다'로 거꾸로 읽었다(2026-12-22 실제 호출). 갈래 점수는 위험의 크기라 '위험'을 붙인다
        lines.append("갈래별 위험: " + ", ".join(f"{names[k]} 위험 {_branch_level(v)}" for k, v in f["branches"].items()))
    if f["penalty"]:
        lines.append("최근 한 해 희석성 공시로 위험 점수에 페널티가 더해짐")
    if f["suspended"]:
        lines.append("점수 기준일에 거래가 없었다(거래정지 등)")
    if f["sigma_ann"] is not None:
        lines.append(f"가격 출렁임: {_calm(f['sigma_ann'])}" if f["sector_median"] is None
                     else f"예측 변동성: {_versus(f['sigma_ann'], f['sector_median'])}")
    if f["ma200_gap"] is not None:
        lines.append(_ma200(f))
    if f["events"]:
        lines.append("최근 한 달 주의 공시: " + ", ".join(n + (" 여러 건" if c > 1 else "") for n, c in f["events"]))
    if f["news_ratio"] is not None:
        lines.append(f"{_until(f)} 기사량: {_news(f['news_ratio'])}")
    return "\n".join(lines)


def _subject(word: str) -> str:
    # 공시 이름은 고정 목록이라 마지막 글자 받침으로 '이/가'를 고를 수 있다(종목 이름은 영문·괄호가 섞여 쓰지 않는다)
    last = word[-1]
    return "이" if "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 else "가"


def rule_lines(f: dict) -> list[str]:
    """LLM을 쓸 수 없을 때 같은 사실로 만든 고정 문장. 숫자를 다시 읽지 않고 위험의 성격만 짚는다.
    종목 이름 뒤 조사를 쓰지 않는 틀만 쓴다(받침에 따라 갈린다)."""
    names = {k: f"{n} 갈래" for k, _, n in BRANCHES}
    if f["branches"]:
        # 총점 = 갈래 평균 + 페널티(명세서 3.2)라 갈래 몫은 값을 갈래 수로 나눈 것이다
        share = {k: v / len(f["branches"]) for k, v in f["branches"].items()}
        share["penalty"] = f["penalty"] or 0
        names["penalty"] = "희석성 공시 페널티"
        lines = [f"위험 점수에서 가장 큰 몫을 차지하는 것은 {names[max(share, key=share.get)]}입니다."]
    else:
        lines = [f"위험 등급은 '{GRADE_NAMES[f['grade'] - 1]}'입니다."]
    # 사실 글과 같은 경계를 쓴다. 다르면 같은 종목이 Claude를 못 쓴 날만 다르게 설명된다
    if f["sigma_ann"] is not None:
        lines.append(f"가격 출렁임은 {_calm(f['sigma_ann'])}입니다." if f["sector_median"] is None
                     else f"{_versus(f['sigma_ann'], f['sector_median'])}입니다.")
    if f["events"]:
        joined = "·".join(n for n, _ in f["events"])
        lines.append(f"최근 한 달 사이 {joined}{_subject(joined)} 있었습니다.")
    elif f["news_ratio"] is not None and _news(f["news_ratio"]) != "평소 수준":
        lines.append(f"{_until(f)} 기사가 평소보다 {'많았습니다' if f['news_ratio'] > 1 else '적었습니다'}.")
    elif f["ma200_gap"] is not None:
        lines.append(f"주가는 200일 이동평균보다 {'위' if f['ma200_gap'] >= 0 else '아래'}에 있습니다.")
    return lines[:MAX_LINES]


def get_commentary(inst: Instrument, as_of: date, now: datetime) -> dict:
    k = key(inst.market, inst.symbol, as_of)
    hit = cache.get(k)
    if hit is not None:
        return hit
    base = {"lines": None, "source": None, "reason": None, "as_of": as_of.isoformat(), "generated_at": None,
            "model": settings.ANTHROPIC_MODEL or None, "method": METHOD}
    f = build_facts(inst, as_of, now)
    if f is None:
        result = {**base, "reason": "no_score"}
        cache.set(k, result, NO_SCORE_TTL)
        return result
    prompt = facts_text(f)

    def finish(text: str) -> dict | None:
        # 해설은 다음 점수 기준일까지 캐시돼 '최근 24시간'이 틀린 말이 된다. 프롬프트로 막아도 나와서(MR !113 리뷰) 그 줄을 뺀다
        lines = [x for x in summary.llm_lines(text, prompt, MAX_LINES) if "최근 24시간" not in x]
        return {"lines": lines, "source": "llm"} if lines else None

    def fallback(reason: str, b: dict) -> dict:
        return {**b, "lines": rule_lines(f), "source": "rule", "reason": reason}

    return summary._generate(k, now, base, lambda: (prompt, {}, None), SYSTEM_PROMPT, MAX_TOKENS, MAX_CHARS, EXPIRE,
                             finish=finish, fallback=fallback, fallback_ttl=RULE_TTL, share=summary.AI_SHARE)
