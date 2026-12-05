"""추천 점수 응답 모양(명세서 3.9, 4.3). 종목 상세·목록·큐레이션이 같은 모양을 써야 화면이 한 가지로 읽는다."""
from functools import reduce
from operator import or_

from django.db.models import Q

from market.models import RecommendScore
from market.queries import recommend_as_of

# 갈래는 목록으로 내려 JMC-56(가치·수급)처럼 갈래가 늘어도 응답 모양이 그대로이고 여기에만 넣으면 된다
BRANCHES = [("trend", "s_trend"), ("momentum", "s_momentum"), ("earnings", "s_earnings")]


def payload(rs: RecommendScore) -> dict:
    return {
        "total": rs.total,
        "branches": [{"key": key, "score": getattr(rs, col)} for key, col in BRANCHES],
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
    return {rs.instrument_id: rs for rs in RecommendScore.objects.filter(at_latest, instrument_id__in=instrument_ids)}


def trend_down(instrument_ids: list[int]) -> dict[int, bool]:
    """설계 6.6: 평균 가격선 아래로 막 내려선(ma_breakdown) 종목 → 그날 EMA로 판단했는지. 문장이 ema로 갈린다(명세서 3.9)."""
    return {i: rs.ema for i, rs in latest(instrument_ids).items()
            if rs.situations and "ma_breakdown" in rs.situations.split(",")}
