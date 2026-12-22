"""배치 표를 읽어 calc.py에 넣을 자산 정보와 주간 수익률을 만든다(명세서 3.4).

자산 수와 상관없이 쿼리 수를 고정해 자산 30개 300ms(명세서 3.4)를 지킨다.
"""
from datetime import timedelta
from functools import reduce
from operator import or_

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from market.asof import pinned_day
from market.models import FxDaily, Instrument, PriceDaily, RiskScore, VolForecast
from risk.calc import fx_adjusted_sigma, realized_vol, weekly_log_returns

DAY = 60 * 60 * 24
# 156주 수익률에 157개 주간 종가가 필요하고, 휴장 주를 감안해 몇 주 더 읽는다
WINDOW = timedelta(weeks=160)
# 목표 변동성의 지수 상관은 1년 이상 겹친 주간 수익률로만 낸다(짧으면 한 국면의 상관이 목표를 흔든다)
INDEX_CORR_MIN_WEEKS = 52


class Unavailable(Exception):
    """배치 결과(예측·환율)가 아직 없어 계산할 수 없다."""


def latest_as_of() -> dict:
    day = pinned_day()
    if day is not None:
        # 시뮬레이션이 과거 날짜로 고정한 동안이다. 캐시에 넣으면 고정이 끝난 뒤 서비스가 과거 날짜를 읽는다
        rows = VolForecast.objects.filter(as_of__lte=day).values("instrument__market").annotate(as_of=Max("as_of"))
        return {r["instrument__market"]: r["as_of"] for r in rows}
    # 예측 표 전체를 훑는 집계라 배치 주기(하루)보다 충분히 짧게만 캐시한다
    as_of = cache.get("risk:as_of")
    if as_of is None:
        rows = VolForecast.objects.values("instrument__market").annotate(as_of=Max("as_of"))
        as_of = {r["instrument__market"]: r["as_of"] for r in rows}
        cache.set("risk:as_of", as_of, 600)
    return as_of


def _series(rows) -> pd.Series:
    s = pd.Series({d: v for d, v in rows}, dtype=float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _last_fx(until) -> FxDaily:
    # 미국 종가가 as_of["us"] 기준이라 환율도 그날 이하로 맞춘다. 더 늦은 환율을 쓰면 하루 다른 날 값으로 환산된다(MR !45 리뷰)
    rows = FxDaily.objects.order_by("-date")
    last = (rows.filter(date__lte=until) if until else rows).first()
    if last is None:
        raise Unavailable
    return last


def _fx(until):
    last = _last_fx(until)
    key = f"wret:fx:usdkrw:{last.date}"
    cached = cache.get(key)
    if cached is None:
        # 수익률·변동성도 같은 날까지만 읽는다. 끝을 열어 두면 같은 캐시 키에 계산 시점마다 다른 값이 들어간다
        closes = _series(FxDaily.objects.filter(date__gte=last.date - WINDOW, date__lte=last.date)
                         .values_list("date", "usdkrw"))
        # 명세서 3.4: 달러 현금의 변동성은 원/달러 60일 실현 변동성
        cached = (weekly_log_returns(closes), realized_vol(closes))
        cache.set(key, cached, DAY)
    returns, vol = cached
    return last.usdkrw, returns, vol


def _p75(market, as_of) -> float:
    key = f"vol75:{market}:{as_of}"
    value = cache.get(key)
    if value is None:
        sigmas = VolForecast.objects.filter(instrument__market=market, as_of=as_of).values_list("sigma_ann", flat=True)
        sigmas = list(sigmas)
        if not sigmas:
            # 기준일 캐시가 예측 표와 어긋난 때다(배치 재적재 직후 등). 빈 목록의 백분위는 IndexError라 500이 된다
            raise Unavailable
        value = float(np.percentile(sigmas, 75))
        cache.set(key, value, DAY)
    return value


def _weekly_returns(instruments: list, as_of: dict) -> dict:
    keys = {i.id: f"wret:{i.market}:{i.symbol}:{as_of[i.market]}" for i in instruments}
    found = cache.get_many(keys.values())
    out = {iid: found[k] for iid, k in keys.items() if k in found}
    missing = [i for i in instruments if i.id not in out]
    if missing:
        start = min(as_of[i.market] for i in missing) - WINDOW
        rows = PriceDaily.objects.filter(instrument__in=missing, date__gte=start).values_list("instrument_id", "date", "close")
        # 종목마다 파이썬으로 거르면 30개 첫 호출이 300ms를 넘어서, 날짜 × 종목 표로 한 번에 펼친다
        frame = pd.DataFrame.from_records(list(rows), columns=["iid", "date", "close"])
        closes = frame.pivot(index="date", columns="iid", values="close")
        closes.index = pd.to_datetime(closes.index)
        new = {}
        for i in missing:
            end = pd.Timestamp(as_of[i.market])
            col = closes[i.id].loc[end - WINDOW:end].dropna() if i.id in closes else pd.Series(dtype=float)
            out[i.id] = weekly_log_returns(col) if len(col) else pd.Series(dtype=float)
            new[keys[i.id]] = out[i.id]
        cache.set_many(new, DAY)
    return out


def latest_closes(instruments: list, as_of: dict) -> dict[int, float]:
    """종목 → 시장별 기준일 이하 마지막 종가. 1년 넘게 시세가 없는 종목은 빠진다."""
    by_market: dict = {}
    for i in instruments:
        by_market.setdefault(i.market, []).append(i.id)
    prices = {}
    for market, ids in by_market.items():
        # 1년 넘게 시세가 없는 종목은 옛 종가로 평가하지 않는다. 하한이 있어야 종목별 전체 이력을 훑지 않는다
        rows = (PriceDaily.objects.filter(instrument__in=ids, date__lte=as_of[market],
                                          date__gte=as_of[market] - timedelta(days=365))
                .order_by("instrument_id", "-date").distinct("instrument_id").values_list("instrument_id", "close"))
        prices.update(rows)
    return prices


def quote_krw(instruments: list) -> tuple[dict, float | None, dict[int, tuple[float, int]]]:
    """(시장별 기준일, 원/달러, 종목 → (종가, 원화 환산가)). 수익률·상관 없이 가격만 읽어 빠르다(명세서 4.3 quotes).
    기준일·환율·종가 규칙이 load_assets와 같아야 장바구니 금액이 evaluate의 평가액과 맞는다.
    기준일이나 환율이 없는 시장의 종목은 빼고 준다."""
    as_of = latest_as_of()
    insts = [i for i in instruments if i.market in as_of]
    usdkrw = None
    if any(i.market == "us" for i in insts):
        try:
            usdkrw = _last_fx(as_of["us"]).usdkrw
        except Unavailable:
            insts = [i for i in insts if i.market != "us"]
    closes = latest_closes(insts, as_of)
    prices = {i.id: (closes[i.id], round(closes[i.id] * (usdkrw if i.market == "us" else 1)))
              for i in insts if i.id in closes}
    return as_of, usdkrw, prices


def load_assets(holdings: list[dict]) -> tuple[list[dict], dict]:
    stock_rows = [(n, h) for n, h in enumerate(holdings) if "cash_currency" not in h]
    errors = [{} for _ in holdings]

    found = {}
    if stock_rows:
        q = reduce(or_, (Q(market=h["market"], symbol=h["symbol"]) for _, h in stock_rows))
        found = {(i.market, i.symbol): i for i in Instrument.objects.filter(q)}
    for n, h in stock_rows:
        if (h["market"], h["symbol"]) not in found:
            errors[n] = {"symbol": ["없는 종목입니다."]}
    if any(errors):
        raise ValidationError({"holdings": errors})

    instruments = [found[(h["market"], h["symbol"])] for _, h in stock_rows]
    as_of = latest_as_of()
    if any(i.market not in as_of for i in instruments):
        raise Unavailable

    prices = latest_closes(instruments, as_of)
    for n, h in stock_rows:
        if found[(h["market"], h["symbol"])].id not in prices:
            errors[n] = {"symbol": ["시세가 없는 종목입니다."]}
    if any(errors):
        raise ValidationError({"holdings": errors})

    forecasts, scores = {}, {}
    if instruments:
        at_as_of = reduce(or_, (Q(instrument__market=m, as_of=as_of[m]) for m in {i.market for i in instruments}))
        forecasts = {r[0]: r[1:] for r in VolForecast.objects.filter(at_as_of, instrument__in=instruments)
                     .values_list("instrument_id", "sigma_ann", "method")}
        scores = dict(RiskScore.objects.filter(at_as_of, instrument__in=instruments).values_list("instrument_id", "total"))
    weekly = _weekly_returns(instruments, as_of)
    needs_fx = any(i.market == "us" for i in instruments) or any(h.get("cash_currency") == "USD" for h in holdings)
    usdkrw, fx_returns, fx_vol = _fx(as_of.get("us")) if needs_fx else (None, None, None)

    assets, returns = [], []
    for h in holdings:
        if "cash_currency" in h:
            usd = h["cash_currency"] == "USD"
            assets.append({
                "cash_currency": h["cash_currency"], "currency": h["cash_currency"], "asset_class": "cash",
                "risk_bucket": "safe", "is_etf": False, "sector": None, "quantity": h["quantity"],
                "value_krw": h["quantity"] * (usdkrw if usd else 1),
                # 명세서 3.4: 원화 현금은 변동성 0, 달러 현금은 원/달러 변동성
                "sigma": fx_vol if usd else 0.0, "fallback": False, "forecast_method": None,
            })
            returns.append(fx_returns if usd else pd.Series(dtype=float))
            continue
        i = found[(h["market"], h["symbol"])]
        forecast = forecasts.get(i.id)
        sigma = forecast[0] if forecast else _p75(i.market, as_of[i.market])
        local = weekly[i.id]
        price = prices[i.id]
        if i.market == "us":
            # 명세서 3.4: 미국 자산의 원화 수익률 = 달러 수익률 + 원/달러 수익률
            krw = (local + fx_returns).dropna()
            sigma = fx_adjusted_sigma(sigma, local, krw)
            value = price * h["quantity"] * usdkrw
        else:
            krw, value = local, price * h["quantity"]
        assets.append({
            "instrument_id": i.id, "market": i.market, "symbol": i.symbol, "name": i.name, "currency": i.currency,
            "asset_class": i.asset_class, "risk_bucket": i.risk_bucket, "is_etf": i.is_etf, "sector": i.sector,
            "price": price, "quantity": h["quantity"], "value_krw": value, "sigma": sigma,
            "fallback": forecast is None, "score": scores.get(i.id),
            "forecast_method": forecast[1] if forecast else None,
        })
        returns.append(krw)

    frame = pd.concat(returns, axis=1, keys=range(len(returns))) if returns else pd.DataFrame()
    return assets, {"as_of": {m: d.isoformat() for m, d in as_of.items()}, "returns": frame}


def index_sigmas(shares: dict[str, float]) -> tuple[dict[str, float], float]:
    """(시장 → 지수 ETF 예측 σ, 두 지수의 주간 원화 수익률 상관)(설계 2026-12-08 4.3). 보유 자산과 같은 읽기라
    미국은 원화 기준이고 예측이 없으면 75백분위다. 몫이 0인 시장은 읽지 않는다: 국내만 가진 사용자에게 환율을 요구하지 않게."""
    from risk.profiles import INDEX_ETF
    markets = [m for m in ("kr", "us") if shares.get(m, 0) > 0]
    try:
        assets, meta = load_assets([{"market": m, "symbol": INDEX_ETF[m], "quantity": 1} for m in markets])
    except ValidationError as e:
        # 지수 ETF는 배치가 함께 적재하는 자료다. 빠졌으면 사용자 입력 오류가 아니라 배치 결과가 없는 것이다
        raise Unavailable from e
    rho = 1.0
    if len(assets) == 2:
        r = meta["returns"]
        c = r[0].corr(r[1], min_periods=INDEX_CORR_MIN_WEEKS)
        # 겹친 주가 모자라면 상관 1(두 시장 항의 단순 합)로 둔다. 목표가 가장 높아 경고를 덜 내는 쪽이라 예전 규칙과 같다
        if not np.isnan(c):
            rho = float(c)
    return {a["market"]: a["sigma"] for a in assets}, rho


def previous_stock_weights(portfolio) -> dict[tuple[str, str], float] | None:
    """마지막 from_proposal 스냅숏의 주식 자산군 안 비중(설계 4.4 1번). 그 스냅숏 날짜 이하 마지막 종가·환율로 평가한다.
    비로그인·스냅숏 없음·평가할 주식이 없으면 None이라 조정안은 위험 기여 순으로 던다."""
    from risk.allocation import asset_group
    snap = portfolio and portfolio.snapshots.filter(from_proposal=True).order_by("-taken_at").first()
    if not snap:
        return None
    day = timezone.localdate(snap.taken_at)
    rows = [r for r in snap.items if "symbol" in r]
    if not rows:
        return None
    found = Instrument.objects.filter(reduce(or_, (Q(market=r["market"], symbol=r["symbol"]) for r in rows)))
    insts = {(i.market, i.symbol): i for i in found if asset_group({"asset_class": i.asset_class}) == "stock"}
    closes = dict(PriceDaily.objects.filter(instrument__in=insts.values(), date__lte=day)
                  .order_by("instrument_id", "-date").distinct("instrument_id").values_list("instrument_id", "close"))
    fx = FxDaily.objects.filter(date__lte=day).order_by("-date").values_list("usdkrw", flat=True).first()
    values = {}
    for r in rows:
        i = insts.get((r["market"], r["symbol"]))
        # 그날 종가(미국은 환율도)가 없는 종목은 비중을 셀 수 없어 되돌리기 대상에서 뺀다
        if i is None or i.id not in closes or (i.market == "us" and fx is None):
            continue
        values[(i.market, i.symbol)] = closes[i.id] * r["quantity"] * (fx if i.market == "us" else 1.0)
    total = sum(values.values())
    if total <= 0:
        return None
    return {k: v / total for k, v in values.items()}


def us_calm_ratio() -> float | None:
    """SPY 평소 σ ÷ 현재 σ(2026-12-08 스터디). 현재는 마지막 20거래일 실현 σ, 평소는 그 직전 252거래일 동안의 20일 σ
    중앙값이다. 미국 기준일이나 이력이 모자라면 None이라 미국 기울기를 누르지 않는다."""
    from risk.profiles import CALM_LOOKBACK, CALM_WINDOW, INDEX_ETF
    day = latest_as_of().get("us")
    if day is None:
        return None
    key = f"calm:us:{day}"
    cached = cache.get(key)
    if cached is None:
        closes = list(PriceDaily.objects.filter(instrument__market="us", instrument__symbol=INDEX_ETF["us"],
                                                date__lte=day, close__gt=0)
                      .order_by("-date").values_list("close", flat=True)[:CALM_LOOKBACK + CALM_WINDOW + 1])
        cached = ("none",)
        if len(closes) == CALM_LOOKBACK + CALM_WINDOW + 1:
            vol = np.log(pd.Series(closes[::-1], dtype=float)).diff().rolling(CALM_WINDOW).std().dropna()
            current, normal = float(vol.iloc[-1]), float(vol.iloc[-CALM_LOOKBACK - 1:-1].median())
            cached = ("ok", normal / current) if current > 0 else cached
        cache.set(key, cached, DAY)
    return cached[1] if cached[0] == "ok" else None
