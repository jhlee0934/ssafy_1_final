"""포트폴리오 AI 진단: 저장한 포트폴리오의 평가 결과로 LLM이 세 줄 안쪽 진단을 쓰고, 조정안 문장은 서버가 고정 틀로 쓴다.
설계 docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md '포트폴리오 진단', 명세서 4.6."""
import hashlib
import json
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import ValidationError

from feed import summary
from market.names import group_labels, short_name
from market.queries import recommend_as_of
from market.sentiment import latest_sentiment
from market.tree import cluster_as_of
from risk.base import base_allocation
from risk.data import Unavailable, latest_as_of, previous_stock_weights
from risk.views import evaluate_holdings, propose_holdings

METHOD = "diagnosis@2"
MAX_LINES = 3
# 해석 문장은 줄마다 90자 안쪽을 부탁하지만 조금 넘겨도 버리지 않게 글자 한도에 여유를 둔다.
# 한글은 글자당 토큰이 많아 토큰 한도가 빠듯하면 답이 잘려(max_tokens) 통째로 버려진다
MAX_TOKENS = 700
MAX_CHARS = 450
# 규칙 문장(키 없음·쉼·실패·상한)은 짧게만 둔다. 상한이 풀리거나 Claude API가 살아나면 LLM 문장으로 바뀌어야 한다
RULE_TTL = 600
# 키에 보유·성향·기준일이 모두 들어 있어 무엇이 바뀌든 키가 바뀐다. 만료는 주말·연휴를 넘길 만큼만 둔다
EXPIRE = 8 * 86400
CASH_NAMES = {"KRW": "원화 현금", "USD": "달러 현금"}
GROUP_NAMES = {"stock": "주식", "bond": "채권", "cash": "현금"}
# 자산군 비율이 이보다 덜 움직이면 조정안의 방향으로 말하지 않는다(반올림 차이를 '높인다'로 읽지 않게)
GROUP_MOVE = 0.01
WARNING_FACTS = {"sigma_over_target": "예상 변동성이 투자성향 목표를 넘는다",
                 "asset_over_limit": "한 자산의 위험 비중이 한도를 넘는다",
                 "cluster_over_limit": "한 묶음의 위험 비중이 한도를 넘는다",
                 "allocation_off": "주식·채권·현금 비율이 기준에서 벗어나 있다"}
REMAINING_FACTS = {"sigma_over_target": "조정안 뒤에도 예상 변동성이 목표를 넘는다",
                   "asset_over_limit": "조정안 뒤에도 한 자산의 위험 비중이 한도를 넘는다",
                   "cluster_over_limit": "조정안 뒤에도 한 묶음의 위험 비중이 한도를 넘는다",
                   "allocation_off": "조정안 뒤에도 자산군 비율이 기준에서 벗어난다"}
# 2026-12-22 사용자 결정: 화면에 있는 숫자를 다시 읽지 말고 위험이 왜 그렇게 쌓였는지와 조정안의 큰 방향을 해석한다.
# 종목별 비중 변화는 트리맵이 보여 주므로 넘기지 않는다. 조정안은 주어로만 써서 사용자에게 권하는 말이 되지 않게 한다
SYSTEM_PROMPT = (
    "너는 한 사람의 포트폴리오 위험을 옆에서 브리핑해 주는 한국어 포트폴리오 위험 해설가다. "
    "사용자가 주는 사실 목록만 근거로 세 문장을 이 순서로 쓴다: 첫째, 전체 출렁임이 투자성향 기준에 비춰 어떤지. "
    "둘째, 위험이 어느 묶음·자산에 쏠려 있어 함께 흔들릴 수 있는지, 또는 주식·채권·현금 비율이 기준과 어떻게 다른지 중 더 두드러진 것. "
    "셋째, 조정안이 어떤 방향으로 짜여 있는지('조정안은 ~하는 방향으로 짜여 있습니다'처럼 조정안을 주어로). "
    "변동성·손실·비중 숫자는 화면에 이미 보이므로 숫자를 쓰지 않고 사실 목록의 말로 풀어 쓴다. "
    "사용자에게 무엇을 사고팔거나 늘리고 줄이라고 권하지 않는다. 사실 목록에 없는 사실·이름·업종·원인을 지어내지 않는다. "
    "문장마다 '- '로 시작하는 한 줄(90자 안쪽)에 쓰고 모든 문장을 '~습니다', '~입니다'로 끝낸다. "
    "매수·매도·보유 권유, 저평가·고평가 같은 판정, 목표가, 주가 전망·예측, 투자 조언을 쓰지 않는다. "
    "그 줄들 말고 제목·머리말은 쓰지 않는다."
)


def _name(row: dict) -> str:
    if "cash_currency" in row:
        return CASH_NAMES.get(row["cash_currency"], f"{row['cash_currency']} 현금")
    return short_name((row.get("name") or "").strip(), row.get("market")) or row["symbol"]


def cache_key(user, portfolio, holdings: list[dict]) -> str:
    """조정안 계산이 읽는 것을 모두 넣는다: 보유, 성향, 기준 비율, 예측·추천 점수·묶음 기준일, 심리 지수 날짜(적용 비율),
    직전 반영 기록(덜기 순서). 하나라도 빠지면 진단이 말하는 조정안의 방향이 같은 화면의 조정안 API와 어긋난다."""
    # 평가·조정안은 market.queries.score_as_of가 아니라 이 날짜들로 읽는다. 둘은 캐시가 따로라 배치 직후 잠깐 다르다
    as_of = latest_as_of()
    if not as_of:
        raise Unavailable
    last = portfolio.snapshots.filter(from_proposal=True).order_by("-taken_at").values_list("id", flat=True).first()
    stuff = {"holdings": sorted(json.dumps(h, sort_keys=True) for h in holdings), "profile": user.risk_profile,
             "base": base_allocation(user, user.risk_profile), "as_of": as_of, "recommend": recommend_as_of(),
             "cluster": cluster_as_of(),
             "sentiment": {m: s.date for m, s in latest_sentiment().items()}, "last": last or 0}
    digest = hashlib.sha1(json.dumps(stuff, sort_keys=True, default=str).encode()).hexdigest()[:16]
    # 문장 방식이 바뀌면(METHOD) 예전 진단을 캐시에서 다시 쓰지 않는다
    return f"{METHOD}:{portfolio.id}:{digest}"


def cached(user, portfolio, holdings: list[dict]) -> dict | None:
    return cache.get(cache_key(user, portfolio, holdings))


def facts(ev: dict, prop: dict) -> dict:
    over = {w["cluster_id"] for w in ev["warnings"] if w["type"] == "cluster_over_limit"}
    top = sorted(ev["assets"], key=lambda a: a["risk_share"], reverse=True)[:3]
    clusters = sorted(ev["clusters"], key=lambda c: c["risk_share"], reverse=True)[:3]
    labels = group_labels(ev["clusters"])
    return {"sigma_p": ev["sigma_p"], "target_sigma": ev["profile"]["target_sigma"],
            "alloc_now": ev["allocation"]["current"], "alloc_base": ev["allocation"]["applied"],
            "top": [(_name(a), a["risk_share"]) for a in top if a["risk_share"] > 0],
            "clusters": [(*labels[c["cluster_id"]], c["risk_share"], c["cluster_id"] in over)
                         for c in clusters if c["risk_share"] > 0],
            "warnings": list(dict.fromkeys(w["type"] for w in ev["warnings"])),
            "nothing_to_do": prop["nothing_to_do"], "moved": bool(prop["steps"]), "alloc_after": prop["allocation"]["after"],
            "sigma_before": prop["before"]["sigma_p"], "sigma_after": prop["after"]["sigma_p"],
            "loss_before": prop["before"]["monthly_loss_krw"], "loss_after": prop["after"]["monthly_loss_krw"],
            "risky": [_name(r) for r in prop["risky"]],
            "remaining": list(dict.fromkeys(w["type"] for w in prop["remaining"]))}


def _level(sigma: float, target: float) -> str:
    r = sigma / target
    return ("투자성향 기준을 넘음" if r > 1.05 else "투자성향 기준을 살짝 넘음" if r > 1 else
            "투자성향 기준에 거의 닿음" if r >= 0.95 else "투자성향 기준보다 여유 있음")


def _share(x: float) -> str:
    return ("거의 전부" if x >= 0.8 else "절반 넘게" if x >= 0.5 else "상당 부분" if x >= 0.3 else
            "눈에 띄는 몫" if x >= 0.15 else "일부")


def _gap(d: float) -> str:
    if abs(d) < 0.03:
        return "비슷"
    return ("많이 " if abs(d) >= 0.1 else "조금 ") + ("높음" if d > 0 else "낮음")


def _change(before: float, after: float) -> str:
    if not before:
        # 원화 현금만 담으면 조정 전 변동성·손실이 0이라 비율로 잴 수 없다
        return "늘어남" if after > 0 else "비슷"
    c = (after - before) / before
    return "크게 줄어듦" if c <= -0.3 else "조금 줄어듦" if c <= -0.05 else "비슷" if c < 0.05 else "늘어남"


def _cluster(c: tuple) -> str:
    name, members, share, over = c
    notes = ["묶음 한도 넘음"] * over + [f"대표 종목 {members}"] * bool(members)
    return f"{name} {_share(share)}" + (f"({', '.join(notes)})" if notes else "")


def facts_text(f: dict) -> str:
    """LLM에 줄 사실. 숫자를 주면 화면에 이미 있는 변동성·비중을 그대로 읽어서(2026-12-22 실제 호출로 확인) 서버가 미리 말로 푼다.
    숫자 검사(summary.llm_lines)가 이 글에 없는 숫자가 든 줄을 빼므로 LLM 문장에도 숫자가 남지 않는다(이름 속 숫자는 남는다)."""
    lines = [f"전체 출렁임: {_level(f['sigma_p'], f['target_sigma'])}",
             "자산군(기준과 비교): " + ", ".join(f"{GROUP_NAMES[g]} {_gap(f['alloc_now'][g] - f['alloc_base'][g])}"
                                          for g in GROUP_NAMES)]
    if f["top"]:
        lines.append("위험 쏠림(자산): " + ", ".join(f"{n} {_share(x)}" for n, x in f["top"]))
    if f["clusters"]:
        lines.append("위험 쏠림(묶음): " + ", ".join(_cluster(c) for c in f["clusters"]))
    lines += [WARNING_FACTS[t] for t in f["warnings"] if t in WARNING_FACTS]
    if f["nothing_to_do"]:
        lines.append("조정안: 바꿀 것 없음")
    elif not f["moved"]:
        # 바꿀 것이 없어도 위험 종목·남는 초과가 있으면 nothing_to_do가 거짓이다(risk/views.py). 수량은 그대로다
        lines.append("조정안: 수량 변화 없음(남는 초과·위험 종목만 짚음)")
        if f["risky"]:
            lines.append("조정안이 위험 종목으로 짚은 종목: " + ", ".join(f["risky"]))
        lines += [REMAINING_FACTS[t] for t in f["remaining"] if t in REMAINING_FACTS]
    else:
        moved = [f"{GROUP_NAMES[g]} {'높임' if d > 0 else '낮춤'}" for g in GROUP_NAMES
                 if abs(d := f["alloc_after"][g] - f["alloc_now"][g]) >= GROUP_MOVE]
        lines += [f"조정안 뒤 자산군: {', '.join(moved) or '비율 그대로'}",
                  f"조정안 뒤 예상 출렁임: {_change(f['sigma_before'], f['sigma_after'])}",
                  f"조정안 뒤 월간 예상 손실: {_change(f['loss_before'], f['loss_after'])}"]
        if f["risky"]:
            lines.append("조정안이 위험 종목으로 짚은 종목: " + ", ".join(f["risky"]))
        lines += [REMAINING_FACTS[t] for t in f["remaining"] if t in REMAINING_FACTS]
    return "\n".join(lines)


def _direction(f: dict) -> str:
    moved = {g: f["alloc_after"][g] - f["alloc_now"][g] for g in GROUP_NAMES}
    down = "·".join(GROUP_NAMES[g] for g, d in moved.items() if d <= -GROUP_MOVE)
    up = "·".join(GROUP_NAMES[g] for g, d in moved.items() if d >= GROUP_MOVE)
    if down and up:
        return f"조정안은 {down} 비중을 낮추고 {up} 비중을 높이는 방향입니다."
    if down or up:
        return f"조정안은 {down or up} 비중을 {'낮추는' if down else '높이는'} 방향입니다."
    return "조정안은 자산군 비율은 그대로 두고 종목 사이에 위험을 나누는 방향입니다."


def rule_lines(f: dict) -> list[str]:
    """LLM을 쓸 수 없을 때 같은 사실로 만든 고정 문장. 숫자를 다시 읽지 않고 구조와 조정안의 방향만 짚는다.
    이름 뒤에 조사를 붙이지 않고 '~입니다'로 끝내는 틀만 쓴다(받침에 따라 갈린다)."""
    lines = ["전체 출렁임이 투자성향 기준을 넘습니다." if f["sigma_p"] > f["target_sigma"]
             else "전체 출렁임은 투자성향 기준 안에 있습니다."]
    if f["clusters"]:
        lines.append(f"위험이 가장 많이 몰린 묶음은 {f['clusters'][0][0]}입니다.")
    elif f["top"]:
        lines.append(f"위험이 가장 많이 몰린 자산은 {f['top'][0][0]}입니다.")
    lines.append("조정안에는 지금 바꿀 것이 없습니다." if f["nothing_to_do"] else
                 "조정안은 수량을 바꾸지 않고 주의할 점만 짚습니다." if not f["moved"] else _direction(f))
    return lines[:MAX_LINES]


def get_diagnosis(user, portfolio, holdings: list[dict], now: datetime) -> dict:
    """Unavailable(배치 결과 없음)은 부르는 쪽이 503으로 바꾼다."""
    base = {"lines": None, "source": None, "reason": None, "as_of": None,
            "portfolio": portfolio.id if portfolio else None, "generated_at": None,
            "model": settings.ANTHROPIC_MODEL or None, "method": METHOD}
    if portfolio is None or not holdings:
        return {**base, "reason": "empty"}
    k = cache_key(user, portfolio, holdings)
    hit = cache.get(k)
    if hit is not None:
        return hit
    profile = user.risk_profile
    alloc = base_allocation(user, profile)
    try:
        ev = evaluate_holdings(holdings, profile, alloc)
        # 조정안 API 기본(fill_mode auto, 카드는 서버가 고름)과 같게 불러야 진단이 말하는 방향이 화면의 조정안과 같다
        prop = propose_holdings(holdings, profile, alloc, previous_stock_weights(portfolio), None, "auto")
    except ValidationError:
        # 저장해 둔 종목의 시세가 끊긴 경우다. 편집 표가 행 오류를 이미 보여 준다
        return {**base, "reason": "invalid_holdings"}
    base = {**base, "as_of": ev["as_of"]}
    f = facts(ev, prop)
    prompt = facts_text(f)

    def finish(text: str) -> dict | None:
        lines = summary.llm_lines(text, prompt, MAX_LINES)
        return {"lines": lines, "source": "llm"} if lines else None

    def fallback(reason: str, b: dict) -> dict:
        return {**b, "lines": rule_lines(f), "source": "rule", "reason": reason}

    return summary._generate(k, now, base, lambda: (prompt, {}, None), SYSTEM_PROMPT, MAX_TOKENS, MAX_CHARS, EXPIRE,
                             finish=finish, fallback=fallback, fallback_ttl=RULE_TTL, share=summary.AI_SHARE)
