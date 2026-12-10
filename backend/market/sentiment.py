"""시장 심리(공포·탐욕) 지수 응답(명세서 3.10, 4.3). 지수 API와 추천 갈래 비중이 같은 값을 읽는다."""
from bisect import bisect_right

from market.asof import pinned_day
from market.models import MarketSentiment

INDICATORS = ["momentum", "strength", "breadth", "volatility", "junk", "safe_haven"]
# CNN과 같은 다섯 구간. 경계값은 위 구간에 넣는다(25는 공포). 한글 이름은 프론트 copy.js가 붙인다
BOUNDS = [25, 45, 55, 75]
ZONES = ["extreme_fear", "fear", "neutral", "greed", "extreme_greed"]


def zone(score_5d: float | None) -> str | None:
    # 하루 값이 아니라 5일 평균으로 정한다: 화면의 구간과 갈래 비중(설계 6.5)이 같은 값을 보게
    return None if score_5d is None else ZONES[bisect_right(BOUNDS, score_5d)]


def latest_sentiment() -> dict[str, MarketSentiment]:
    """시장 → 가장 최근 날짜의 행. 두 시장의 최신일은 흔히 하루씩 다르다."""
    # PostgreSQL DISTINCT ON: 시장마다 정렬 첫 행(가장 최근 날짜)만 한 쿼리로 읽는다
    rows = MarketSentiment.objects.order_by("market", "-date")
    if (day := pinned_day()) is not None:
        # 시뮬레이션이 과거 날짜로 고정한 동안은 그날 이하 지수만 읽는다
        rows = rows.filter(date__lte=day)
    return {ms.market: ms for ms in rows.distinct("market")}


def payload(ms: MarketSentiment) -> dict:
    return {
        "date": ms.date.isoformat(),
        "score": ms.score,
        "score_5d": ms.score_5d,
        "zone": zone(ms.score_5d),
        "indicators": [{"key": k, "score": getattr(ms, f"s_{k}")} for k in INDICATORS],
        "method": ms.method,
    }
