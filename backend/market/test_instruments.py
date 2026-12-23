"""GET /api/instruments 목록·상세·일봉·공시. 로그인 없이 부른다."""
from datetime import date, datetime, timedelta, timezone

from django.core.cache import cache
from django.test import TestCase, override_settings

from market import queries
from market.fixtures import AS_OF, make_recommend, make_stock
from market.models import Cluster, ClusterMeta, Disclosure, Fundamentals, FxDaily, RiskScore, VolForecast
from risk.calc import price_range

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
ROW_KEYS = {"market", "symbol", "name", "currency", "sector", "is_etf", "total", "grade", "s_vol", "s_drawdown",
            "s_liquidity", "s_financial", "s_event", "flags", "recommend", "value_krw"}


@override_settings(CACHES=LOCMEM)
class InstrumentListTests(TestCase):
    URL = "/api/instruments"

    def setUp(self):
        cache.clear()

    def results(self, **params):
        r = self.client.get(self.URL, params)
        assert r.status_code == 200, r.content
        return r.json()["results"]

    def test_shape(self):
        make_stock("kr", "005930", new_listing=True, suspended=True)
        body = self.client.get(self.URL).json()
        assert set(body) == {"count", "next", "previous", "results", "as_of", "method"}
        assert body["as_of"] == {"kr": "2026-12-01"} and body["method"] == "pct4+dil@2"
        row = body["results"][0]
        assert set(row) == ROW_KEYS
        assert row["flags"] == ["new_listing", "suspended"] and row["currency"] == "KRW"
        assert row["recommend"] is None

    def test_rows_carry_recommend(self):
        make_recommend(make_stock("kr", "005930"), total=72.5, situations="ma_aligned")
        row = self.results()[0]
        assert row["recommend"]["total"] == 72.5 and row["recommend"]["situations"] == ["ma_aligned"]
        assert [b["key"] for b in row["recommend"]["branches"]] == ["trend", "momentum", "earnings", "value"]

    def test_latest_as_of_and_active_only(self):
        inst = make_stock("kr", "005930", total=40.0)
        RiskScore.objects.create(instrument=inst, as_of=AS_OF.replace(day=1, month=11), total=90.0, method="pct4+dil@2")
        make_stock("kr", "000660", active=False)
        rows = self.results()
        assert [(r["symbol"], r["total"]) for r in rows] == [("005930", 40.0)]

    def test_sort_score_nulls_last_both_orders(self):
        make_stock("kr", "000001", total=30.0)
        make_stock("kr", "000002", total=70.0)
        make_stock("kr", "000003", total=None, grade=None, insufficient=True)
        assert [r["total"] for r in self.results()] == [70.0, 30.0, None]
        assert [r["total"] for r in self.results(order="asc")] == [30.0, 70.0, None]

    def test_sort_value_converts_usd(self):
        FxDaily.objects.create(date=AS_OF, usdkrw=1400.0)
        make_stock("kr", "005930", value=2e9)
        make_stock("us", "AAPL", value=1e6 * 2)  # 2백만 달러 = 28억 원
        make_stock("us", "ZZZ", value=None)
        assert [r["symbol"] for r in self.results(sort="value")] == ["AAPL", "005930", "ZZZ"]
        assert [r["symbol"] for r in self.results(sort="value", order="asc")] == ["005930", "AAPL", "ZZZ"]

    def test_rows_carry_value_krw(self):
        FxDaily.objects.create(date=AS_OF, usdkrw=1400.0)
        make_stock("kr", "005930", value=2e9)
        make_stock("us", "AAPL", value=2e6)
        got = {r["symbol"]: r["value_krw"] for r in self.results()}
        assert got == {"005930": 2000000000, "AAPL": 2800000000}

    def test_value_krw_null_for_us_without_fx(self):
        make_stock("us", "AAPL", value=2e6)
        assert self.results()[0]["value_krw"] is None

    def test_sort_value_ignores_fx_after_us_as_of(self):
        # 상세 화면처럼 미국 점수 기준일 이하 환율로 바꾼다. 뒤에 쌓인 1원짜리 환율이면 AAPL이 뒤로 갔을 것이다
        FxDaily.objects.create(date=AS_OF, usdkrw=1400.0)
        FxDaily.objects.create(date=AS_OF + timedelta(days=2), usdkrw=1.0)
        make_stock("kr", "005930", value=2e9)
        make_stock("us", "AAPL", value=1e6 * 2)
        assert [r["symbol"] for r in self.results(sort="value")] == ["AAPL", "005930"]

    def test_sort_value_without_fx_puts_us_last(self):
        # 환율이 아직 없으면 미국 거래대금을 원화로 바꿀 수 없어 값 없음으로 뒤에 선다
        make_stock("kr", "005930", value=1.0)
        make_stock("us", "AAPL", value=1e9)
        assert [r["symbol"] for r in self.results(sort="value")] == ["005930", "AAPL"]
        assert [r["symbol"] for r in self.results(sort="value", order="asc")] == ["005930", "AAPL"]

    def test_method_when_filter_matches_nothing(self):
        # 명세서 1장: 계산 결과 응답에는 항상 method. 필터에 맞는 행이 없어도 그 as_of의 방법을 준다
        make_stock("kr", "005930", grade=3)
        body = self.client.get(self.URL, {"grade": 5}).json()
        assert body["results"] == [] and body["method"] == "pct4+dil@2"

    def test_filters(self):
        make_stock("kr", "005930", grade=3)
        make_stock("us", "JPM", sector="금융", grade=4)
        make_stock("us", "AAPL", grade=2)
        assert [r["symbol"] for r in self.results(market="us", order="asc")] == ["AAPL", "JPM"]
        assert [r["symbol"] for r in self.results(sector="금융")] == ["JPM"]
        assert [r["symbol"] for r in self.results(grade=4)] == ["JPM"]

    def test_zone_filter_matches_search_zones(self):
        # 명세서 3.7 입력 구역: 주식(ETF 아님), 채권(ETF이고 bond), ETF(나머지 ETF, asset_class가 비어도 ETF)
        make_stock("kr", "005930")
        make_stock("kr", "069500", is_etf=True)
        for symbol, cls in [("148070", "bond"), ("GLD", None)]:
            inst = make_stock("kr" if symbol[0].isdigit() else "us", symbol, is_etf=True)
            inst.asset_class = cls
            inst.save(update_fields=["asset_class"])
        assert [r["symbol"] for r in self.results(zone="stock")] == ["005930"]
        assert [r["symbol"] for r in self.results(zone="bond")] == ["148070"]
        assert sorted(r["symbol"] for r in self.results(zone="etf")) == ["069500", "GLD"]

    def test_watch_filter_is_per_user_and_needs_login(self):
        from django.contrib.auth import get_user_model
        from market.models import Watchlist

        a, b = make_stock("kr", "005930"), make_stock("kr", "000660")
        users = [get_user_model().objects.create_user(email=f"{n}@example.com", password="pw-test-1234") for n in ("u1", "u2")]
        Watchlist.objects.create(user=users[0], instrument=a)
        Watchlist.objects.create(user=users[1], instrument=b)
        assert self.client.get(self.URL, {"watch": "1"}).status_code == 403
        self.client.force_login(users[0])
        assert [r["symbol"] for r in self.results(watch="1")] == ["005930"]
        # 꺼 두면 로그인해도 전체다
        assert len(self.results()) == 2

    def test_bad_params_are_400(self):
        make_stock("kr", "005930")
        for key, value in [("sort", "views"), ("order", "up"), ("grade", "6"), ("market", "jp"), ("zone", "cash")]:
            r = self.client.get(self.URL, {key: value})
            assert r.status_code == 400 and key in r.json()["fields"], (key, r.content)

    def test_new_market_list_after_cache(self):
        # 상세처럼 목록도, 캐시가 찬 뒤 처음 적재된 시장을 market으로 거르면 503이 아니라 그 시장 행을 준다
        make_stock("kr", "005930")
        assert self.client.get(self.URL).status_code == 200
        make_stock("us", "AAPL")
        assert [r["symbol"] for r in self.results(market="us")] == ["AAPL"]

    def test_missing_market_is_not_reaggregated_every_request(self):
        # 아직 적재되지 않은 시장을 찾을 때마다 표 전체를 집계하지 않는다(잠깐 '없음'을 기억한다)
        inst = make_stock("kr", "005930")
        Fundamentals.objects.create(instrument=inst, as_of=AS_OF)
        assert "us" not in queries.fundamentals_as_of("us")
        with self.assertNumQueries(0):
            assert "us" not in queries.fundamentals_as_of("us")

    def test_no_scores_is_503(self):
        r = self.client.get(self.URL)
        assert r.status_code == 503 and r.json()["detail"] == "배치 결과가 아직 없습니다."


@override_settings(CACHES=LOCMEM)
class InstrumentDetailTests(TestCase):
    def setUp(self):
        cache.clear()

    def get(self, market, symbol):
        return self.client.get(f"/api/instruments/{market}/{symbol}")

    def test_detail_us_has_fx(self):
        make_stock("us", "AAPL")
        FxDaily.objects.create(date=date(2026, 11, 28), usdkrw=1400.0)
        FxDaily.objects.create(date=date(2026, 12, 2), usdkrw=1450.0)
        assert self.get("us", "AAPL").json()["fx"] == {"usdkrw": 1400.0, "date": "2026-11-28"}

    def test_detail_recommend(self):
        make_recommend(make_stock("kr", "005930"), total=72.5, s_earnings=None, situations="ma_breakout", ema=True)
        rec = self.get("kr", "005930").json()["recommend"]
        assert rec["total"] == 72.5 and rec["ema"] is True and rec["situations"] == ["ma_breakout"]
        assert rec["branches"][2] == {"key": "earnings", "score": None, "weight": 1.0} and rec["as_of"] == "2026-12-01"

    def test_detail_kr_fx_null(self):
        make_stock("kr", "005930")
        FxDaily.objects.create(date=date(2026, 11, 28), usdkrw=1400.0)
        assert self.get("kr", "005930").json()["fx"] is None

    def test_detail_us_without_fx_is_null(self):
        make_stock("us", "AAPL")
        assert self.get("us", "AAPL").json()["fx"] is None

    def test_shape_and_price_range(self):
        inst = make_stock("kr", "005930", closes=[90.0, 100.0], s_event=7.4)
        VolForecast.objects.create(instrument=inst, as_of=AS_OF, sigma_ann=0.3, method="har@1")
        r = self.get("kr", "005930")
        assert r.status_code == 200, r.content
        body = r.json()
        assert set(body) == {"instrument", "score", "forecast", "fundamentals", "fx", "as_of", "method", "recommend",
                             "sector_stats", "cluster", "cluster_reason"}
        assert body["cluster"] is None and body["cluster_reason"] == "no_clusters"
        assert body["recommend"] is None
        assert body["as_of"] == "2026-12-01" and body["method"] == "pct4+dil@2"
        assert body["instrument"]["symbol"] == "005930" and body["instrument"]["currency"] == "KRW"
        assert body["score"]["total"] == 50.0 and body["score"]["s_event"] == 7.4 and body["score"]["flags"] == []
        f = body["forecast"]
        assert f["price"] == 100.0 and f["sigma_ann"] == 0.3 and f["method"] == "har@1" and f["as_of"] == "2026-12-01"
        assert f["range_method"] == "sym_normal"
        for got, want in zip(f["price_range"], price_range(100.0, 0.3)):
            self.assertAlmostEqual(got, want)

    def test_new_market_after_cache_is_served(self):
        # 한 시장만 적재된 상태에서 캐시가 찬 뒤 두 번째 시장이 처음 적재되면 그 시장 상세가 캐시 만료까지 503이면 안 된다
        make_stock("kr", "005930")
        assert self.get("kr", "005930").status_code == 200
        make_stock("us", "AAPL")
        r = self.get("us", "AAPL")
        assert r.status_code == 200, r.content

    def test_symbol_is_case_insensitive(self):
        make_stock("us", "BRK.B")
        r = self.get("us", "brk.b")
        assert r.status_code == 200 and r.json()["instrument"]["symbol"] == "BRK.B"

    def test_missing_forecast_keeps_price(self):
        make_stock("kr", "005930")
        f = self.get("kr", "005930").json()["forecast"]
        assert f["sigma_ann"] is None and f["method"] is None and f["price_range"] is None
        assert f["price"] == 100.0

    def test_last_trade_skips_zero_volume(self):
        inst = make_stock("kr", "005930", closes=[100.0, 101.0, 102.0], suspended=True)
        days = list(inst.pricedaily_set.order_by("date").values_list("date", flat=True))
        inst.pricedaily_set.filter(date__in=days[1:]).update(volume=0)
        assert self.get("kr", "005930").json()["forecast"]["last_trade"] == days[0].isoformat()

    def test_last_trade_null_without_trades(self):
        inst = make_stock("kr", "005930", closes=[100.0, 101.0])
        first = inst.pricedaily_set.order_by("date").first()
        inst.pricedaily_set.exclude(pk=first.pk).update(volume=0)
        inst.pricedaily_set.filter(pk=first.pk).update(volume=None)
        assert self.get("kr", "005930").json()["forecast"]["last_trade"] is None

    def test_no_recent_price(self):
        inst = make_stock("kr", "005930", score=False)
        inst.pricedaily_set.update(date=AS_OF - timedelta(days=400))
        RiskScore.objects.create(instrument=inst, as_of=AS_OF, total=50.0, method="pct4+dil@2")
        VolForecast.objects.create(instrument=inst, as_of=AS_OF, sigma_ann=0.3, method="har@1")
        f = self.get("kr", "005930").json()["forecast"]
        assert f["price"] is None and f["price_range"] is None and f["sigma_ann"] == 0.3

    def test_fundamentals_row_or_null(self):
        inst = make_stock("kr", "005930")
        make_stock("kr", "000660")
        Fundamentals.objects.create(instrument=inst, as_of=AS_OF, per=12.5, ma200_days=30)
        fund = self.get("kr", "005930").json()["fundamentals"]
        assert fund["per"] == 12.5 and fund["ma200_days"] == 30 and fund["as_of"] == "2026-12-01"
        assert fund["pbr"] is None
        assert self.get("kr", "000660").json()["fundamentals"] is None

    def _sector(self, n, *, sector="반도체", market="kr", yoy=None, sigma=None):
        """같은 업종 종목 n개. yoy·sigma는 i번째 종목 값을 주는 함수다.

        yoy가 None이면 재무 행은 만들고 값만 비운다(전년 영업이익 ≤ 0이면 배치가 그렇게 넣는다). sigma가 None이면 예측 행이 없다.
        """
        insts = []
        for i in range(n):
            inst = make_stock(market, f"{sector[:1]}{i:05d}", sector=sector)
            if yoy:
                Fundamentals.objects.create(instrument=inst, as_of=AS_OF, op_income_yoy=yoy(i))
            if sigma and sigma(i) is not None:
                VolForecast.objects.create(instrument=inst, as_of=AS_OF, sigma_ann=sigma(i), method="har@1")
            insts.append(inst)
        return insts

    def test_sector_stats_medians(self):
        # 값이 빈 행(적자 전환 등)은 중앙값에서 빠지고, 다른 업종·ETF·상장폐지 종목은 섞이지 않는다
        insts = self._sector(6, yoy=lambda i: [0.1, 0.2, 0.3, 0.4, 0.5, None][i], sigma=lambda i: 0.2 + 0.1 * i)
        self._sector(5, sector="금융", yoy=lambda i: 9.0, sigma=lambda i: 9.0)
        etf = make_stock("kr", "091160", is_etf=True)
        VolForecast.objects.create(instrument=etf, as_of=AS_OF, sigma_ann=9.0, method="har@1")
        gone = make_stock("kr", "999999", active=False)
        VolForecast.objects.create(instrument=gone, as_of=AS_OF, sigma_ann=9.0, method="har@1")
        # 점수가 없는 종목(거래일 부족 등)은 목록에 없으므로 같은 업종 수에도 넣지 않는다
        unscored = make_stock("kr", "888888", score=False)
        VolForecast.objects.create(instrument=unscored, as_of=AS_OF, sigma_ann=9.0, method="har@1")
        stats = self.get("kr", insts[0].symbol).json()["sector_stats"]
        assert stats["sector"] == "반도체" and stats["peers"] == 6 and stats["as_of"] == "2026-12-01"
        self.assertAlmostEqual(stats["op_income_yoy_median"], 0.3)
        self.assertAlmostEqual(stats["sigma_ann_median"], 0.45)
        # 중앙값에 실제로 들어간 값 개수: 영업이익 증가율은 빈 행 하나가 빠진다
        assert stats["op_income_yoy_n"] == 5 and stats["sigma_ann_n"] == 6

    def test_sector_stats_too_few_values_are_null(self):
        # 명세서 3.2·fundamentals.py와 같은 기준: 값이 있는 동종 종목이 5개 미만이면 비교하지 않는다
        insts = self._sector(5, yoy=lambda i: 0.1 if i < 4 else None, sigma=lambda i: 0.3)
        stats = self.get("kr", insts[0].symbol).json()["sector_stats"]
        assert stats["op_income_yoy_median"] is None and stats["op_income_yoy_n"] == 4
        self.assertAlmostEqual(stats["sigma_ann_median"], 0.3)

    def test_sector_stats_null_for_etf_and_no_sector(self):
        make_stock("kr", "091160", is_etf=True)
        make_stock("us", "ZZZZ", sector=None)
        assert self.get("kr", "091160").json()["sector_stats"] is None
        assert self.get("us", "ZZZZ").json()["sector_stats"] is None

    def test_sector_stats_cached_per_as_of(self):
        insts = self._sector(5, sigma=lambda i: 0.3)
        self.get("kr", insts[0].symbol)
        with self.assertNumQueries(0):
            queries.sector_stats("kr", AS_OF, None)

    def test_cluster_is_map_child_node(self):
        # 지도가 쓰는 두 시장 공통 군집 기준일의 하위 묶음과 점을 놓을 값을 준다. 대표 종목(top) 밖 소속도 묶음이 있다
        day = date(2026, 11, 27)
        s, w, n, u = (make_stock("kr", "005930"), make_stock("kr", "000990"), make_stock("kr", "035720"),
                      make_stock("us", "MU"))
        for inst, cid, role in [(s, "g-3", "hub"), (w, "g-3", "weak"), (n, "kr-sector-IT", "core"), (u, "g-3", "core")]:
            Cluster.objects.create(instrument=inst, as_of=day, cluster_id=cid, method="cluster@2", role=role,
                                   fit=0.5, cap_krw=1e12)
        ClusterMeta.objects.create(as_of=day, node_id="g-3", kind="industry", parent_id="gp-1", name="반도체 · 삼성전자",
                                   top="kr:005930,us:MU", size_kr=2, size_us=1)
        ClusterMeta.objects.create(as_of=day, node_id="kr-sector-IT", kind="sector", name="IT", size_kr=1, size_us=0)
        hub = self.get("kr", "005930").json()
        assert hub["cluster"] == {"id": "g-3", "name": "반도체 · 삼성전자", "parent_id": "gp-1", "role": "hub",
                                  "fit": 0.5, "cap": 1e12, "in_map": True}
        assert hub["cluster_reason"] is None
        weak = self.get("kr", "000990").json()["cluster"]
        assert weak["id"] == "g-3" and weak["role"] == "weak" and weak["in_map"] is False
        # 업종 묶음(군집에 못 든 주식)은 지도에서 고를 수 없어 null이고 까닭이 sector다
        body = self.get("kr", "035720").json()
        assert body["cluster"] is None and body["cluster_reason"] == "sector"

    def test_cluster_reason_outside_for_etf_and_no_sector(self):
        # 군집 행이 없는 종목은 포트폴리오 대체 묶음(명세서 3.5의 6번)과 같은 규칙으로 가른다
        day = date(2026, 11, 27)
        for m, sym in [("kr", "005930"), ("us", "MU")]:
            Cluster.objects.create(instrument=make_stock(m, sym), as_of=day, cluster_id="g-3", method="cluster@2")
        make_stock("kr", "069500", is_etf=True)
        make_stock("us", "TYG", sector=None)
        make_stock("kr", "000660")
        assert self.get("kr", "069500").json()["cluster_reason"] == "outside"
        assert self.get("us", "TYG").json()["cluster_reason"] == "outside"
        assert self.get("kr", "000660").json()["cluster_reason"] == "sector"

    def test_unknown_inactive_bad_market_are_404(self):
        make_stock("kr", "000660", active=False)
        make_stock("kr", "005930")
        for market, symbol in [("kr", "999999"), ("kr", "000660"), ("jp", "005930")]:
            r = self.get(market, symbol)
            assert r.status_code == 404 and r.json()["detail"] == "없는 종목입니다.", (market, symbol)


class InstrumentSeriesTests(TestCase):
    def prices(self, symbol="005930", **params):
        return self.client.get(f"/api/instruments/kr/{symbol}/prices", params)

    def test_ma200(self):
        make_stock("kr", "005930", closes=list(range(1, 251)))
        rows = self.prices().json()
        assert len(rows) == 250 and set(rows[0]) == {"date", "close", "ma200"}
        assert rows[-1]["date"] == "2026-12-01" and rows[-1]["close"] == 250.0
        self.assertAlmostEqual(rows[-1]["ma200"], 150.5)
        assert rows[198]["ma200"] is None
        self.assertAlmostEqual(rows[199]["ma200"], 100.5)

    def test_from_filters_after_window(self):
        make_stock("kr", "005930", closes=list(range(1, 251)))
        rows = self.prices(**{"from": "2026-12-01"}).json()
        assert len(rows) == 1
        self.assertAlmostEqual(rows[0]["ma200"], 150.5)

    def test_from_default_is_one_year(self):
        make_stock("kr", "005930", closes=[100.0] * 600)
        rows = self.prices().json()
        assert rows[0]["date"] >= (AS_OF - timedelta(days=365)).isoformat()
        assert rows[-1]["date"] == "2026-12-01"

    def test_bad_from_is_400(self):
        make_stock("kr", "005930")
        r = self.prices(**{"from": "2026-13-01"})
        assert r.status_code == 400 and "from" in r.json()["fields"]

    def test_disclosures_latest_20(self):
        inst = make_stock("kr", "005930")
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        Disclosure.objects.bulk_create(
            Disclosure(instrument=inst, filed_at=base + timedelta(days=n), form="A001", title=f"공시{n}",
                       event_type="dilution" if n == 24 else None, source_id=f"2026{n:010d}", url=f"https://x/{n}")
            for n in range(25)
        )
        rows = self.client.get("/api/instruments/kr/005930/disclosures").json()
        assert len(rows) == 20 and set(rows[0]) == {"filed_at", "form", "title", "event_type", "url"}
        assert rows[0]["title"] == "공시24" and rows[0]["event_type"] == "dilution"
        assert rows[-1]["title"] == "공시5"

    def test_series_404(self):
        # api.not_found(경로 없음)도 404라 detail로 종목 없음인지 가린다
        for r in [self.prices("999999"), self.client.get("/api/instruments/kr/999999/disclosures")]:
            assert r.status_code == 404 and r.json()["detail"] == "없는 종목입니다."
