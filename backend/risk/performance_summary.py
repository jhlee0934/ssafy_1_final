"""AI 성과 요약: 성과 API와 같은 값으로 LLM이 핵심 한 줄과 풀이 두세 줄을 쓴다. 명세서 4.6.
잠금·쉼·하루 상한·규칙 문장 대체는 포트폴리오 진단(risk/diagnosis.py)과 같은 공용 틀(feed/summary.py)을 쓴다."""
import hashlib
import json
from datetime import date, datetime

from django.conf import settings
from django.core.cache import cache
from django.db.models import Max

from feed import summary
from market.models import PriceDaily
from market.sentiment import latest_sentiment
from risk.base import base_allocation
from risk.data import latest_as_of
from risk.diagnosis import EXPIRE, MAX_CHARS, MAX_TOKENS, RULE_TTL
from risk.performance_data import BENCHMARKS, KST

METHOD = "perf-summary@1"
# 핵심 한 줄 + 풀이 두세 줄
MIN_LINES, MAX_LINES = 3, 4
BENCH_NAMES = {"kodex200": "KODEX 200", "spy": "S&P 500"}
# 사실 글에 싣는 하락 구간 수. 깊은 것부터 고르고 날짜 순으로 적는다
MAX_PERIODS = 3
SYSTEM_PROMPT = (
    "너는 한 사람의 포트폴리오가 지난 기간 얼마나 흔들렸는지 옆에서 풀어 주는 한국어 위험 해설가다. "
    "사용자가 주는 사실 목록만 근거로 네 줄을 이 순서로 쓴다. 첫 줄: 낙폭과 출렁임을 아우르는 핵심 한 문장(45자 안쪽, 날짜 없이). "
    "둘째 줄: 하락 구간에서 비교 지수와 견줘 어땠는지. 셋째 줄: 출렁임이 투자성향 기준에 비춰 어땠는지. "
    "넷째 줄: 조정안을 몇 번, 어떤 하락 구간 안에서 반영했는지(반영이 없으면 이 줄은 기간 수익률로 바꾼다). "
    "앞줄에서 한 말을 되풀이하지 않는다. 비교 지수보다 못한 점이 사실 목록에 있으면 알맞은 줄에 붙여 쓴다. "
    "낙폭·변동성·수익률은 화면에 이미 보이므로 숫자로 쓰지 않는다. 연도와 달은 사실 목록에 있는 것만 쓴다. "
    "사실 목록에 없는 사실·이름·원인을 지어내지 않는다. 자산 비중이나 현금·채권의 역할은 목록에 없으니 말하지 않고, "
    "조정안 덕분에 낙폭이 줄었다고 단정하지 않는다. "
    "'잘 됐다', '감당할 만하다', '성공적이다' 같은 평가를 붙이지 않고 비교한 사실만 쓴다. "
    "줄마다 '- '로 시작하는 한 문장(80자 안쪽)이고 모든 문장을 '~습니다', '~입니다'로 끝낸다. "
    "매수·매도·보유 권유, 저평가·고평가 같은 판정, 목표가, 주가·수익 전망·예측, 투자 조언을 쓰지 않는다. "
    "그 줄들 말고 제목·머리말은 쓰지 않는다."
)


def is_whole(portfolio, start: date | None) -> bool:
    """from이 첫 스냅숏과 같거나 앞서면 성과 계산은 첫 스냅숏부터라 전체와 같은 구간이다.
    응답의 첫날로 견주지 않는다. 첫날은 비교 지수의 휴장일에 따라 달라진다."""
    first = portfolio.snapshots.order_by("taken_at", "id").values_list("taken_at", flat=True).first()
    return start is None or (first is not None and start <= first.astimezone(KST).date())


def cache_key(user, portfolio, start: date | None, benchmark: str) -> str:
    """성과 응답이 읽는 것을 모두 넣는다: 저장본(수정 시각·마지막 스냅숏), 조회 조건, 두 시장의 종가일, 목표 변동성의 재료
    (성향·기준 비율·예측일·심리 지수 날짜). 하나라도 빠지면 요약이 같은 화면의 차트와 어긋난다."""
    last = portfolio.snapshots.order_by("-taken_at", "-id").values_list("id", "taken_at").first()
    if is_whole(portfolio, start):
        # 키가 다르면 같은 사실로 기간마다 Claude를 다시 부른다
        start = None
    stuff = {"updated": portfolio.updated_at, "last": last, "from": start, "benchmark": benchmark,
             # 고른 지수와 상관없이 둘 다 본다. 한쪽 시장만 열린 날에도 보유 종목 종가가 늘어 차트의 마지막 날이 바뀐다
             "close": {key: PriceDaily.objects.filter(instrument__market=m, instrument__symbol=s)
                       .aggregate(d=Max("date"))["d"] for key, (m, s) in BENCHMARKS.items()},
             "profile": user.risk_profile, "base": base_allocation(user, user.risk_profile), "as_of": latest_as_of(),
             "sentiment": {m: s.date for m, s in latest_sentiment().items()}}
    digest = hashlib.sha1(json.dumps(stuff, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return f"{METHOD}:{portfolio.id}:{digest}"


def cached(user, portfolio, start: date | None, benchmark: str) -> dict | None:
    return cache.get(cache_key(user, portfolio, start, benchmark))


def facts(perf: dict, profile_name: str) -> dict:
    """성과 응답(명세서 4.3) → 문장 재료."""
    s = perf["series"]
    periods = sorted(sorted(perf["drawdowns"], key=lambda p: p["depth"])[:MAX_PERIODS], key=lambda p: p["start"])
    # 첫 스냅숏은 조정이 아니라 시작 보유다. 화면의 조정 점과 같게 센다
    applied = [x["date"] for x in perf["snapshots"][1:] if x["from_proposal"]]
    return {
        "from": perf["from"], "as_of": perf["as_of"], "bench": BENCH_NAMES[perf["benchmark"]], "profile": profile_name,
        "port": perf["summary"]["portfolio"], "index": perf["summary"]["benchmark"], "target": perf["target_sigma"],
        "periods": [{**p, "bench_depth": min(r["benchmark_drawdown"] for r in s if p["start"] <= r["date"] <= p["end"]),
                     "open": p["end"] == perf["as_of"]} for p in periods],
        "now": s[-1]["drawdown"], "applied": applied,
    }


def _month(day: str) -> str:
    return f"{day[:4]}년 {int(day[5:7])}월"


def _depth(mine: float, bench: float) -> str:
    """낙폭·변동성 크기 비교. 부호 없이 크기로 견준다."""
    mine, bench = abs(mine), abs(bench)
    if abs(mine - bench) < 0.005 or (bench and 0.9 <= mine / bench <= 1.1):
        return "비슷함"
    if mine > bench:
        return "더 큼"
    return "절반도 안 됨" if mine < bench / 2 else "더 작음"


def _level(vol: float, target: float) -> str:
    r = vol / target
    return ("기준을 넘음" if r > 1 else "기준에 거의 닿음" if r >= 0.95 else "기준보다 여유 있음")


def _return(mine: float, bench: float) -> str:
    sign = "이익" if mine >= 0.005 else "손실" if mine <= -0.005 else "거의 제자리"
    gap = mine - bench
    return f"{sign}, 비교 지수보다 {'비슷함' if abs(gap) < 0.01 else '높음' if gap > 0 else '낮음'}"


def facts_text(f: dict) -> str:
    """LLM에 줄 사실. 숫자를 주면 그대로 읽어서(명세서 4.6 진단과 같은 까닭) 달과 조정 횟수만 숫자로 남긴다.
    숫자 검사(summary.llm_lines)가 이 글에 없는 숫자가 든 줄을 뺀다."""
    lines = [f"조회 기간: {_month(f['from'])}부터 {_month(f['as_of'])}까지", f"비교 지수: {f['bench']}",
             f"가장 깊었던 낙폭(비교 지수와 견줌): {_depth(f['port']['max_drawdown'], f['index']['max_drawdown'])}"]
    if f["port"]["volatility"] is not None and f["index"]["volatility"] is not None:
        lines.append(f"출렁임(비교 지수와 견줌): {_depth(f['port']['volatility'], f['index']['volatility'])}")
    if f["port"]["volatility"] is not None and f["target"]:
        lines.append(f"출렁임(지금 시장으로 정한 {f['profile']} 목표 기준과 견줌): {_level(f['port']['volatility'], f['target'])}")
    lines.append(f"기간 수익률: {_return(f['port']['return'], f['index']['return'])}")
    for p in f["periods"]:
        during = [_month(d) for d in f["applied"] if p["start"] <= d <= p["end"]]
        lines.append(f"하락 구간 {_month(p['start'])}~{_month(p['end'])}: 낙폭이 비교 지수와 견줘 "
                     f"{_depth(p['depth'], p['bench_depth'])}, {'아직 이어지는 중' if p['open'] else '고점 가까이 돌아옴'}"
                     + (f", 구간 안에 반영한 조정안 {', '.join(dict.fromkeys(during))}" if during else ""))
    if not f["periods"]:
        lines.append("크게 하락한 구간: 없음")
    lines.append(f"조정안 반영: {len(f['applied'])}번" if f["applied"] else "조정안 반영: 없음")
    return "\n".join(lines)


# 사실 글의 비교 말 → 문장에 넣는 꼴
_ADJ = {"절반도 안 됨": "절반도 안 되는", "더 작음": "더 작은", "비슷함": "비슷한", "더 큼": "더 큰"}


def rule_lines(f: dict) -> list[str]:
    """LLM을 쓸 수 없을 때 같은 사실로 만든 고정 문장. 첫 줄이 핵심이다."""
    depth = _depth(f["port"]["max_drawdown"], f["index"]["max_drawdown"])
    lines = [f"가장 깊었던 낙폭은 비교 지수와 견줘 {_ADJ[depth]} 수준입니다."]
    if f["periods"]:
        p = min(f["periods"], key=lambda x: x["depth"])
        lines.append(f"가장 크게 내려간 구간은 {_month(p['start'])}에 시작했고, "
                     + ("아직 이어지고 있습니다." if p["open"] else f"{_month(p['end'])}에 고점 가까이 돌아왔습니다."))
    else:
        lines.append("이 기간에는 고점에서 크게 내려간 구간이 없습니다.")
    if f["port"]["volatility"] is not None and f["target"]:
        lines.append(f"실현 변동성은 지금 시장으로 정한 {f['profile']} 목표 기준"
                     + ("을 넘습니다." if f["port"]["volatility"] > f["target"] else " 안에 있습니다."))
    lines.append(f"이 기간에 조정안을 {len(f['applied'])}번 반영했습니다." if f["applied"]
                 else "이 기간에 반영한 조정안은 없습니다.")
    return lines


def _split(lines: list[str]) -> dict:
    return {"lead": lines[0], "lines": lines[1:]}


def get_summary(user, portfolio, start: date | None, benchmark: str, load, now: datetime) -> dict:
    """load()는 성과 응답을 준다. 캐시에 없을 때만 부른다."""
    base = {"lead": None, "lines": None, "source": None, "reason": None, "from": None, "as_of": None,
            "whole": None, "benchmark": benchmark, "portfolio": portfolio.id if portfolio else None, "generated_at": None,
            "model": settings.ANTHROPIC_MODEL or None, "method": METHOD}
    if portfolio is None:
        return {**base, "reason": "empty"}
    k = cache_key(user, portfolio, start, benchmark)
    hit = cache.get(k)
    if hit is not None:
        return hit
    perf = load()
    if len(perf["series"]) < 2:
        return {**base, "reason": "short_history" if perf["series"] else "empty"}
    base = {**base, "from": perf["from"], "as_of": perf["as_of"], "whole": is_whole(portfolio, start)}
    f = facts(perf, user.get_risk_profile_display())
    prompt = facts_text(f)

    def finish(text: str) -> dict | None:
        # '조정안 덕분에'는 사실에 없는 인과라 프롬프트로 막은 뒤 한 번 더 거른다
        lines = [x for x in summary.llm_lines(text, prompt, MAX_LINES) if "덕분" not in x]
        first = next((x for x in text.splitlines() if x.strip()), "").strip().removeprefix("-").strip()
        # 핵심 줄이 걸러지면 풀이 줄이 그 자리에 올라온다. 이때나 풀이 두 줄을 채우지 못하면 규칙 문장이 낫다
        return {**_split(lines), "source": "llm"} if len(lines) >= MIN_LINES and lines[0] == first else None

    def fallback(reason: str, b: dict) -> dict:
        return {**b, **_split(rule_lines(f)), "source": "rule", "reason": reason}

    return summary._generate(k, now, base, lambda: (prompt, {}, None), SYSTEM_PROMPT, MAX_TOKENS, MAX_CHARS, EXPIRE,
                             finish=finish, fallback=fallback, fallback_ttl=RULE_TTL, share=summary.AI_SHARE)
