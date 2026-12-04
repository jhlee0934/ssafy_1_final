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
from rest_framework.exceptions import ValidationError

from market.models import FxDaily, Instrument, PriceDaily, RiskScore, VolForecast
from risk.calc import fx_adjusted_sigma, realized_vol, weekly_log_returns

DAY = 60 * 60 * 24
# 156주 수익률에 157개 주간 종가가 필요하고, 휴장 주를 감안해 몇 주 더 읽는다
WINDOW = timedelta(weeks=160)


class Unavailable(Exception):
    """배치 결과(예측·환율)가 아직 없어 계산할 수 없다."""


def latest_as_of() -> dict:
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


def _fx(until):
    # 미국 종가가 as_of["us"] 기준이라 환율도 그날 이하로 맞춘다. 더 늦은 환율을 쓰면 하루 다른 날 값으로 환산된다(MR !45 리뷰)
    rows = FxDaily.objects.order_by("-date")
    last = (rows.filter(date__lte=until) if until else rows).first()
    if last is None:
        raise Unavailable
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
        value = float(np.percentile(list(sigmas), 75))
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

    by_market: dict = {}
    for i in instruments:
        by_market.setdefault(i.market, []).append(i)
    prices = {}
    for market, insts in by_market.items():
        # 1년 넘게 시세가 없는 종목은 옛 종가로 평가하지 않는다. 하한이 있어야 종목별 전체 이력을 훑지 않는다
        rows = (PriceDaily.objects.filter(instrument__in=insts, date__lte=as_of[market],
                                          date__gte=as_of[market] - timedelta(days=365))
                .order_by("instrument_id", "-date").distinct("instrument_id").values_list("instrument_id", "close"))
        prices.update(rows)
    for n, h in stock_rows:
        if found[(h["market"], h["symbol"])].id not in prices:
            errors[n] = {"symbol": ["시세가 없는 종목입니다."]}
    if any(errors):
        raise ValidationError({"holdings": errors})

    forecasts, scores = {}, {}
    if instruments:
        at_as_of = reduce(or_, (Q(instrument__market=m, as_of=as_of[m]) for m in by_market))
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
