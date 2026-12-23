"""추천 점수 응답 모양(명세서 3.9, 4.3). 종목 상세·목록·큐레이션이 같은 모양을 써야 화면이 한 가지로 읽는다."""
import logging
from functools import reduce
from operator import or_

from django.core.cache import cache
from django.db.models import Q

from market.models import RecommendScore
from market.queries import recommend_as_of
from market.sentiment import latest_sentiment

# 갈래는 목록으로 내려 갈래가 늘어도 응답 모양이 그대로이고 여기에만 넣으면 된다
BRANCHES = [("trend", "s_trend"), ("momentum", "s_momentum"), ("earnings", "s_earnings"), ("value", "s_value")]
# 명세서 3.9: 가치 갈래는 국내만이다(미국은 백테스트 기준을 넘지 못했다). 미국 응답에는 그 갈래를 싣지 않는다
VALUE_MARKETS = {"kr"}
EQUAL = {"trend": 1.0, "momentum": 1.0, "earnings": 1.0}
# 명세서 3.9: 실적·가치 갈래가 빈 종목은 총점에서만 중앙값으로 둔다(배치 recommend_score.MISSING_EARNINGS와 같은 값)
MISSING_EARNINGS = 50.0
# 지수 곁가지가 계속 실패하면 몇 주 전 F로 줄 세우게 된다. 추천 기준일보다 이만큼 넘게 늦은 지수는 버리고 균등으로 돈다
# (긴 연휴에도 두 배치가 같은 거래일 축이라 함께 멈춰 벌어지지 않는다)
SENTIMENT_STALE_DAYS = 10

logger = logging.getLogger(__name__)


def branch_weights(f: float | None) -> dict[str, float]:
    """설계 6.5: F = 0 · 50 · 100의 세 기준점 사이를 직선으로 잇는다. 지수가 없으면 균등."""
    if f is None:
        return dict(EQUAL)
    if f < 50:
        t = (50 - f) / 50
        return {"trend": 1.0, "momentum": 1 - 0.5 * t, "earnings": 1 + t}
    t = (f - 50) / 50
    return {"trend": 1 - 0.5 * t, "momentum": 1.0, "earnings": 1 + t}


def current_scores() -> dict[str, float]:
    """시장 → 지금 쓸 심리 지수(5일 평균). 추천 갈래 비중과 조정안의 적용 비율(설계 2026-12-08 4.2)이 같은 값을 읽는다.
    지수가 없거나, 5일이 안 차 비었거나, 오래된 시장은 빠진다."""
    rec = recommend_as_of()
    out = {}
    for m, ms in latest_sentiment().items():
        if m in rec and (rec[m] - ms.date).days > SENTIMENT_STALE_DAYS:
            # 화면은 균등으로 조용히 돌아가므로 지수 곁가지가 멈춘 것을 로그로 알린다. 요청마다 쌓이지 않게 날짜마다 한 번
            if cache.add(f"sentiment:stale:{m}:{ms.date}", True, 86400):
                logger.warning("market sentiment %s stale: %s vs recommend %s, equal weights", m, ms.date, rec[m])
            continue
        if ms.score_5d is not None:
            out[m] = ms.score_5d
    return out


def current_weights() -> dict[str, dict[str, float]]:
    """시장 → 갈래 비중. 요청마다 한 번 읽어 payload에 넘긴다(행마다 읽지 않게). 빠진 시장은 payload가 균등으로 돈다."""
    return {m: branch_weights(f) for m, f in current_scores().items()}


def _row_weights(rs: RecommendScore, weights: dict[str, float]) -> dict[str, float]:
    # 명세서 3.9: 가치 비중은 늘 1이다(설계 6.5 비중표는 가치 갈래 없이 검증했다). 실적이 비면 그 자리의 50에
    # 심리 지수 비중을 곱하지 않고 1로 둔다. 곱하면 실적을 모르는 종목이 F에 따라 중앙값 쪽으로 끌린다
    return {**weights, "value": 1.0, **({"earnings": 1.0} if rs.s_earnings is None else {})}


def _total(rs: RecommendScore, branches: list[tuple[str, str]], weights: dict[str, float]) -> float | None:
    # 균등이면 배치 총점을 그대로 쓴다. 다시 계산해도 같지만 배치가 정한 값이 기준이다
    if rs.total is None or all(weights[k] == 1.0 for k, _ in branches):
        return rs.total
    scores = {k: MISSING_EARNINGS if getattr(rs, col) is None else getattr(rs, col) for k, col in branches}
    return sum(weights[k] * scores[k] for k in scores) / sum(weights[k] for k in scores)


def payload(rs: RecommendScore, weights: dict[str, float] | None = None) -> dict:
    """weights는 current_weights()[시장]. 없으면(지수가 없는 시장) 균등이다."""
    w = _row_weights(rs, weights or EQUAL)
    branches = BRANCHES if rs.instrument.market in VALUE_MARKETS else BRANCHES[:3]
    return {
        "total": _total(rs, branches, w),
        "branches": [{"key": key, "score": getattr(rs, col), "weight": w[key]} for key, col in branches],
        "situations": rs.situations.split(",") if rs.situations else [],
        "ema": rs.ema,
        "as_of": rs.as_of.isoformat(),
        "method": rs.method,
    }


def latest(instrument_ids: list[int]) -> dict[int, RecommendScore]:
    """시장마다 최신 추천 as_of의 행. 추천 배치는 위험 점수와 따로 돌아 as_of가 다를 수 있다."""
    as_of = recommend_as_of()
    if not as_of or not instrument_ids:
        return {}
    at_latest = reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in as_of.items()))
    # payload가 시장으로 갈래 수를 정한다. 행마다 종목을 다시 읽지 않게 함께 읽는다
    rows = RecommendScore.objects.filter(at_latest, instrument_id__in=instrument_ids).select_related("instrument")
    return {rs.instrument_id: rs for rs in rows}


def trend_down(instrument_ids: list[int]) -> dict[int, bool]:
    """설계 6.6: 평균 가격선 아래로 막 내려선(ma_breakdown) 종목 → 그날 EMA로 판단했는지. 문장이 ema로 갈린다(명세서 3.9)."""
    return {i: rs.ema for i, rs in latest(instrument_ids).items()
            if rs.situations and "ma_breakdown" in rs.situations.split(",")}
