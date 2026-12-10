"""market 뷰가 함께 쓰는 배치 표 읽기."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from django.core.cache import cache
from django.db.models import Count, Max
from django.http import Http404

from market.asof import pinned_day
from market.models import Fundamentals, Instrument, PriceDaily, RecommendScore, RiskScore, VolForecast

# PER·PBR 업종 위치(pipelines/spark/fundamentals.py MIN_PEERS)와 같은 기준: 값이 있는 동종 종목이 이보다 적으면 비교하지 않는다
MIN_PEERS = 5


class Unavailable(Exception):
    """배치 결과(점수)가 아직 없어 응답할 수 없다."""


def _latest_as_of(model, key: str, market: str | None = None) -> dict:
    day = pinned_day()
    if day is not None:
        # 시뮬레이션이 과거 날짜로 고정한 동안이다. 캐시에 넣으면 고정이 끝난 뒤 서비스가 과거 날짜를 읽는다
        rows = model.objects.filter(as_of__lte=day).values("instrument__market").annotate(as_of=Max("as_of"))
        return {r["instrument__market"]: r["as_of"] for r in rows}
    as_of = cache.get(key)
    # 캐시가 찬 뒤 처음 적재된 시장은 캐시에 없다. 그 시장을 찾을 때만 다시 집계해 만료(10분)까지 503이 나지 않게 한다.
    # 다시 집계해도 없던 시장은 1분 동안 기억해, 적재 전에 그 시장 화면을 열 때마다 표 전체를 훑지 않는다
    missing = market is not None and (as_of is None or market not in as_of)
    if as_of is None or (missing and not cache.get(f"{key}:missing:{market}")):
        rows = model.objects.values("instrument__market").annotate(as_of=Max("as_of"))
        as_of = {r["instrument__market"]: r["as_of"] for r in rows}
        # 표 전체를 훑는 집계라 캐시하되, 배치 주기(하루)보다 충분히 짧게 둔다. 빈 결과는 첫 적재가 바로 보이게 캐시하지 않는다
        if as_of:
            cache.set(key, as_of, 600)
        if market is not None and market not in as_of:
            cache.set(f"{key}:missing:{market}", True, 60)
    return as_of


def score_as_of(market: str | None = None) -> dict:
    """시장 → 최신 점수 as_of(명세서 1장: 서비스는 시장별 최신 as_of를 읽는다). market을 주면 그 시장이 꼭 들어 있게 읽는다."""
    as_of = _latest_as_of(RiskScore, "market:score_as_of", market)
    if not as_of:
        raise Unavailable
    return as_of


def fundamentals_as_of(market: str | None = None) -> dict:
    return _latest_as_of(Fundamentals, "market:fundamentals_as_of", market)


def recommend_as_of(market: str | None = None) -> dict:
    """시장 → 최신 추천 점수 as_of. 추천이 아직 없어도 다른 응답은 나가야 하므로 비면 빈 dict다."""
    return _latest_as_of(RecommendScore, "market:recommend_as_of", market)


def _medians(rows) -> dict:
    """업종 → (중앙값, 값 개수). 화면이 표본 크기를 밝힐 수 있게 중앙값을 안 내는 업종도 개수는 준다."""
    by_sector = defaultdict(list)
    for sector, v in rows:
        by_sector[sector].append(v)
    return {s: (median(vs) if len(vs) >= MIN_PEERS else None, len(vs)) for s, vs in by_sector.items()}


def sector_stats(market: str, score_as_of: date, fund_as_of: date | None) -> dict:
    """업종 → {peers, op_income_yoy_median·_n, sigma_ann_median·_n}(명세서 5.4 업황·실적 카드의 업종 지표).

    대상은 그 as_of에 점수가 있는 현재 상장 주식(ETF 제외)으로, 종목 목록(GET /instruments)과 같다.
    시장 전체를 한 번에 모아 as_of별로 캐시하므로 배치가 새로 들어오면 키가 바뀐다.
    """
    key = f"market:sector_stats:{market}:{score_as_of}:{fund_as_of}"
    got = cache.get(key)
    if got is not None:
        return got
    stocks = Instrument.objects.filter(market=market, active=True, is_etf=False, sector__isnull=False,
                                       riskscore__as_of=score_as_of)
    peers = dict(stocks.values("sector").annotate(n=Count("id")).values_list("sector", "n"))
    yoy = _medians(Fundamentals.objects.filter(instrument__in=stocks, as_of=fund_as_of, op_income_yoy__isnull=False)
                   .values_list("instrument__sector", "op_income_yoy")) if fund_as_of else {}
    sigma = _medians(VolForecast.objects.filter(instrument__in=stocks, as_of=score_as_of)
                     .values_list("instrument__sector", "sigma_ann"))
    got = {}
    for s, n in peers.items():
        y, y_n = yoy.get(s, (None, 0))
        g, g_n = sigma.get(s, (None, 0))
        got[s] = {"peers": n, "op_income_yoy_median": y, "op_income_yoy_n": y_n,
                  "sigma_ann_median": g, "sigma_ann_n": g_n}
    # as_of가 바뀌면 키가 바뀐다. 같은 as_of로 다시 적재하거나 업종을 고친 경우는 최대 하루(배치 주기) 옛 값이 나간다
    cache.set(key, got, 86400)
    return got


def get_instrument(market: str, symbol: str) -> Instrument:
    # 미국 티커는 대문자로 저장한다(BRK.B). 유니버스에서 빠진 종목은 현재 점수가 없어 없는 종목으로 본다
    inst = Instrument.objects.filter(market=market, symbol=symbol.upper(), active=True).first()
    if inst is None:
        raise Http404("없는 종목입니다.")
    return inst


def latest_close(inst: Instrument, as_of: date) -> float | None:
    # evaluate(risk/data.py)와 같은 기준: 1년 넘게 시세가 없는 종목은 옛 종가를 현재가로 쓰지 않는다
    row = (PriceDaily.objects.filter(instrument=inst, date__lte=as_of, date__gte=as_of - timedelta(days=365))
           .order_by("-date").values_list("close", flat=True).first())
    return row


def last_trade_date(inst: Instrument, as_of: date) -> date | None:
    # 거래정지 중에도 KIS 일봉은 거래량 0인 기준가 행을 매일 주므로 마지막 행 날짜를 쓰지 않는다.
    # latest_close와 달리 1년 하한을 두지 않는다: 오래 정지된 종목도 마지막 체결일은 보여 준다
    return (PriceDaily.objects.filter(instrument=inst, date__lte=as_of, volume__gt=0)
            .order_by("-date").values_list("date", flat=True).first())
