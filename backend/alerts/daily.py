"""일별 알림(점검일·급한 변화·심리 구간 전환)의 판정. 설계 docs/superpowers/specs/2026-12-10-alerts-api-design.md 7절."""
import logging
from collections import Counter
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from alerts.consume import display_name
from alerts.deliver import deliver
from market.models import MarketSentiment, RiskScore
from market.recommend import current_scores
from market.sentiment import zone as zone_of
from portfolio.views import evaluate_rows, holding_row
from risk.allocation import MARKETS, asset_group, last_check_date, next_check_date
from risk.calc import TOL
from risk.candidates import risky_holdings
from risk.profiles import PROFILES

logger = logging.getLogger(__name__)

# 설계 2026-12-08 4.8: 점검일 사이에는 허용 폭(±5%p)의 두 배를 넘게 벗어났을 때만 알린다
URGENT_BAND = 0.10
SIDE = {"extreme_fear": "fear", "fear": "fear", "greed": "greed", "extreme_greed": "greed"}
EXTREME = ("extreme_fear", "extreme_greed")
# 쪽 전환이 이어져야 하는 거래일 수. 공포·탐욕 구간이 이어지는 기간의 중앙값이 4~7일이라 잠깐 넘나드는 흔들림을 거른다
HOLD_DAYS = 5
# 전환 판정에 읽는 행 수. 5일 묶음 앞의 '쪽 있는' 행을 찾을 만큼이면 된다(중립이 석 달 이어지면 전환으로 보지 않는다)
LOOKBACK = 60


def checkup_reasons(evaluation: dict, risky: dict) -> list[str]:
    """점검일에 '조정할 것'(설계 2026-12-08 4.8). σ_p가 목표를 넘은 것만으로는 조정할 것이 아니다."""
    kinds = {w["type"] for w in evaluation["warnings"]}
    hits = (("allocation", "allocation_off" in kinds), ("risky", bool(risky)),
            ("concentration", bool(kinds & {"asset_over_limit", "cluster_over_limit"})))
    return [name for name, hit in hits if hit]


def urgent_groups(evaluation: dict) -> list[dict]:
    alloc = evaluation["allocation"]
    current, applied = alloc["current"], alloc["applied"]
    if current is None:
        return []
    # 정확히 10%p는 안으로 본다(±5%p 허용 폭과 같은 규칙)
    return [{"group": g, "current": current[g], "applied": applied[g]}
            for g in applied if abs(current[g] - applied[g]) > URGENT_BAND + TOL]


def is_transition(zones: list[str]) -> bool:
    """한 시장의 구간(오래된 것부터)에서 가장 최근 날이 전환일인가: 극단 구간에 새로 들어섰거나, 반대쪽에서 넘어와 5거래일째."""
    if len(zones) < 2:
        return False
    today = zones[-1]
    if today in EXTREME and zones[-2] != today:
        return True
    side = SIDE.get(today)
    if side is None or len(zones) <= HOLD_DAYS:
        return False
    if any(SIDE.get(z) != side for z in zones[-HOLD_DAYS:]) or SIDE.get(zones[-HOLD_DAYS - 1]) == side:
        return False
    # 중립을 건너 같은 쪽으로 돌아온 것은 전환이 아니다. 묶음 앞에서 가장 가까운 '쪽 있는' 날이 반대쪽이어야 한다
    before = next((SIDE[z] for z in reversed(zones[:-HOLD_DAYS]) if z in SIDE), None)
    return before is not None and before != side


def market_transition(market: str) -> tuple[date, str, float] | None:
    """전환이 그 시장 최신 행의 날짜에 일어났으면 (날짜, 구간, score_5d)."""
    # 주 화면의 적용 비율이 오래된 시장을 빼므로(current_scores) 전환도 보지 않는다
    if market not in current_scores():
        return None
    rows = list(MarketSentiment.objects.filter(market=market, score_5d__isnull=False)
                .order_by("-date").values_list("date", "score_5d")[:LOOKBACK])[::-1]
    zones = [zone_of(score) for _, score in rows]
    if not is_transition(zones):
        return None
    day, score = rows[-1]
    return day, zones[-1], score


def holds_market(evaluation: dict, market: str) -> bool:
    return any(a.get("market") == market and asset_group(a) != "cash" for a in evaluation["assets"])


def sentiment_payload(evaluation: dict, market: str, zone: str, score: float) -> dict:
    alloc = evaluation["allocation"]
    stock_from, stock_to = alloc["base"]["stock"], alloc["applied"]["stock"]
    moved = stock_to - stock_from
    # 구간·점수는 이 시장 값이고 비율은 두 시장을 보유 몫으로 섞은 값이다. 방향이 구간과 반대면(다른 시장이 반대쪽)
    # 비율·금액을 빼서 프론트가 "○○ 구간에 들어섰습니다"만 쓰게 한다(설계 7절 '섞인 포트폴리오')
    if (SIDE[zone] == "fear" and moved < 0) or (SIDE[zone] == "greed" and moved > 0):
        stock_to, moved = stock_from, 0.0
    return {"market": market, "zone": zone, "score": score, "stock_from": stock_from, "stock_to": stock_to,
            "cash_krw": round(moved * evaluation["total_krw"])}


def suspended_since(instrument_id: int) -> date | None:
    """지금 이어지는 정지(체결 없음)의 첫 기준일. 최신 기준일에 정지가 아니면 None."""
    first = None
    for as_of, suspended in RiskScore.objects.filter(instrument_id=instrument_id).order_by("-as_of").values_list("as_of", "suspended"):
        if not suspended:
            break
        first = as_of
    return first


def _check_portfolio(user, portfolio, today: date, check: date | None, transitions: dict) -> Counter:
    sent = Counter()
    holdings = list(portfolio.holdings.select_related("instrument"))
    if not holdings:
        return sent
    # 주 화면(GET /portfolio)과 같은 함수로 평가해 알림의 숫자가 화면과 같게 한다
    evaluation = evaluate_rows([holding_row(h) for h in holdings], user)
    if evaluation is None:
        logger.warning("daily_alerts: portfolio %s cannot be evaluated, skipped", portfolio.id)
        sent["skipped"] += 1
        return sent
    stocks = {h.instrument_id: h.instrument for h in holdings if h.instrument_id}
    risky = risky_holdings(list(stocks), PROFILES[user.risk_profile])
    # '같은 이유로 한 번'의 범위가 되는 점검 주기의 시작. 첫 주기에는 점검 기준일이다
    period = check or user.check_base_date

    def send(kind: str, alert_id: str, payload: dict, instrument=None) -> None:
        payload = {**payload, "portfolio_id": portfolio.id, "portfolio_name": portfolio.name}
        sent[kind] += deliver(user.id, kind, alert_id, payload, instrument) is not None

    if check == today:
        if reasons := checkup_reasons(evaluation, risky):
            following = next_check_date(user.check_base_date, user.check_months, today + timedelta(days=1))
            send("checkup", f"checkup:{portfolio.id}:{check}", {"reasons": reasons, "next_check": following.isoformat()})
    else:
        # 점검일 당일의 비율 이탈은 checkup이 알린다
        for g in urgent_groups(evaluation):
            send("urgent", f"urgent:allocation:{portfolio.id}:{g['group']}:{period}", {"reason": "allocation", **g})
    for instrument_id, info in risky.items():
        # 위험 종목 판정(예측 기준일의 행)과 정지 시작일(그 종목의 최신 행)이 다른 기준일을 읽으면 시작일이 없을 수 있다.
        # 그때 보내면 alert_id가 ':None'으로 굳어 이후 정지를 모두 가리므로 보내지 않는다
        if "suspended" in info["reasons"] and (since := suspended_since(instrument_id)) is not None:
            inst = stocks[instrument_id]
            # 정지 한 번에 한 번만 알린다(설계 2026-12-08 4.8). 주기가 바뀌어도 시작일이 같으면 다시 가지 않는다
            send("urgent", f"urgent:suspended:{portfolio.id}:{inst.market}:{inst.symbol}:{since}",
                 {"reason": "suspended", "market": inst.market, "symbol": inst.symbol, "name": display_name(inst)},
                 inst)
    for market, (day, zone, score) in transitions.items():
        if holds_market(evaluation, market):
            send("sentiment", f"sentiment:{portfolio.id}:{market}:{zone}:{day}", sentiment_payload(evaluation, market, zone, score))
    return sent


def run(today: date | None = None) -> Counter:
    """모든 사용자의 모든 포트폴리오를 점검해 알림을 보낸다. 같은 날 다시 돌려도 alert_id가 같아 새로 가지 않는다."""
    today = today or timezone.localdate()
    transitions = {m: t for m in MARKETS if (t := market_transition(m)) is not None}
    sent = Counter()
    for user in get_user_model().objects.filter(portfolios__holdings__isnull=False).distinct():
        check = last_check_date(user.check_base_date, user.check_months, today)
        for portfolio in user.portfolios.all():
            try:
                sent += _check_portfolio(user, portfolio, today, check, transitions)
            except Exception:
                # 한 포트폴리오의 실패가 나머지 사용자의 알림을 막지 않게 한다
                logger.exception("daily_alerts: portfolio %s failed", portfolio.id)
                sent["skipped"] += 1
    return sent
