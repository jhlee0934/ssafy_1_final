from datetime import date

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.exceptions import ValidationError

from market.models import FxDaily, PriceDaily
from risk.calc import realized_vol
from risk.data import Unavailable, load_assets
from risk.tests.fixtures import AS_OF, make_fx, make_instrument

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


def stock(market, symbol, quantity=1):
    return {"market": market, "symbol": symbol, "quantity": quantity}


@override_settings(CACHES=LOCMEM)
class LoadAssetsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_stale_as_of_without_forecasts_is_unavailable(self):
        # 기준일 캐시가 예측 표와 어긋난 때(테스트가 서비스 캐시를 더럽혔던 사고)에도 IndexError 대신 Unavailable이다
        make_instrument("kr", "005930")
        cache.set("risk:as_of", {"kr": date(2020, 5, 4)}, 60)
        PriceDaily.objects.create(instrument_id=PriceDaily.objects.first().instrument_id, date=date(2020, 5, 4), close=1.0)
        with self.assertRaises(Unavailable):
            load_assets([stock("kr", "005930")])

    def test_two_markets_keep_their_own_as_of(self):
        # 경계 사례 1: 국내 기준일이 미국보다 하루 앞선다
        make_instrument("kr", "005930")
        make_instrument("us", "AAPL", as_of=AS_OF.replace(day=16))
        make_fx()
        _, meta = load_assets([stock("kr", "005930"), stock("us", "AAPL")])
        assert meta["as_of"] == {"kr": "2026-11-17", "us": "2026-11-16"}

    def test_missing_forecast_uses_market_p75_and_fallback(self):
        # 경계 사례 2
        for i, s in enumerate([0.1, 0.2, 0.3, 0.4, 0.5]):
            make_instrument("kr", f"00000{i}", sigma=s, seed=i)
        make_instrument("kr", "999999", forecast=False)
        assets, _ = load_assets([stock("kr", "999999")])
        assert assets[0]["fallback"] is True and np.isclose(assets[0]["sigma"], 0.4)
        assert assets[0]["score"] is None

    def test_us_value_uses_latest_usdkrw_and_fx_adjusted_sigma(self):
        inst = make_instrument("us", "AAPL")
        make_fx()
        assets, meta = load_assets([stock("us", "AAPL", 3)])
        close = PriceDaily.objects.filter(instrument=inst).latest("date").close
        assert np.isclose(assets[0]["value_krw"], close * 3 * 1400)
        assert assets[0]["price"] == close and assets[0]["currency"] == "USD"
        assert assets[0]["sigma"] > 0 and not np.isclose(assets[0]["sigma"], 0.3)
        assert meta["returns"].iloc[:, 0].notna().sum() == 156

    def test_usd_cash_sigma_is_60d_fx_vol(self):
        make_fx()
        assets, _ = load_assets([{"cash_currency": "USD", "quantity": 100}])
        fx = pd.Series({r.date: r.usdkrw for r in FxDaily.objects.order_by("date")})
        fx.index = pd.to_datetime(fx.index)
        assert np.isclose(assets[0]["sigma"], realized_vol(fx))
        assert np.isclose(assets[0]["value_krw"], 140_000)

    def test_krw_cash_has_zero_sigma_and_nan_returns(self):
        assets, meta = load_assets([{"cash_currency": "KRW", "quantity": 1_000_000}])
        assert assets[0]["sigma"] == 0 and assets[0]["value_krw"] == 1_000_000
        assert assets[0]["asset_class"] == "cash" and assets[0]["currency"] == "KRW"
        assert meta["returns"].shape[1] == 1 and meta["returns"].iloc[:, 0].isna().all()

    def test_unknown_symbol_error_points_to_row(self):
        with self.assertRaises(ValidationError) as e:
            load_assets([{"cash_currency": "KRW", "quantity": 1}, stock("kr", "000000")])
        assert e.exception.detail == {"holdings": [{}, {"symbol": ["없는 종목입니다."]}]}

    def test_market_without_forecasts_only_matters_when_held(self):
        make_instrument("us", "AAPL")
        make_instrument("kr", "005930", forecast=False)
        make_fx()
        _, meta = load_assets([stock("us", "AAPL")])
        assert meta["as_of"] == {"us": "2026-11-17"}
        with self.assertRaises(Unavailable):
            load_assets([stock("kr", "005930")])

    def test_no_fx_row_with_usd_asset_is_unavailable(self):
        make_instrument("us", "AAPL")
        with self.assertRaises(Unavailable):
            load_assets([stock("us", "AAPL")])
        with self.assertRaises(Unavailable):
            load_assets([{"cash_currency": "USD", "quantity": 1}])

    def test_weekly_returns_are_cached(self):
        make_instrument("kr", "005930")

        def price_queries():
            with CaptureQueriesContext(connection) as ctx:
                load_assets([stock("kr", "005930")])
            return sum("batch_price_daily" in q["sql"] for q in ctx.captured_queries)

        # 첫 호출은 최신 종가와 주간 수익률용 일봉을 읽고, 두 번째는 최신 종가만 읽는다
        assert price_queries() == 2
        assert price_queries() == 1

    def test_price_older_than_a_year_is_no_price(self):
        # 시장 기준일은 2026-11-17인데 이 종목의 마지막 종가는 2025-06-02(1년 넘게 전)
        make_instrument("kr", "005930")
        make_instrument("kr", "111111", as_of=date(2025, 6, 2), forecast=False)
        with self.assertRaises(ValidationError) as e:
            load_assets([stock("kr", "111111")])
        assert e.exception.detail == {"holdings": [{"symbol": ["시세가 없는 종목입니다."]}]}
