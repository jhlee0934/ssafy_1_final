import tempfile
from datetime import date
from pathlib import Path

import pandas as pd
from django.db import IntegrityError
from django.test import TestCase

from market.asof import pinned
from market.models import Cluster, ClusterMeta, Instrument, RecommendScore, RiskScore, VolForecast
from market.tree import cluster_as_of
from risk.data import latest_as_of
from simulation.inputs import load_day, read_manifest
from simulation.models import Simulation
from simulation.tests.helpers import write_inputs

DAY, KR, US, FRIDAY = date(2020, 3, 2), date(2020, 3, 2), date(2020, 2, 28), date(2020, 2, 28)
STOCKS = [("kr", "005930"), ("us", "NA")]


class LoadDayTests(TestCase):
    def setUp(self):
        for m, s in STOCKS:
            Instrument.objects.create(market=m, symbol=s, currency="KRW" if m == "kr" else "USD")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, stocks=STOCKS):
        return write_inputs(Path(self.tmp.name), DAY, {"kr": KR, "us": US}, FRIDAY, stocks)

    def test_read_manifest_dates(self):
        m = read_manifest(self.write())
        self.assertEqual(m["day"], DAY)
        self.assertEqual(m["as_of"], {"kr": KR, "us": US})

    def test_load_day_then_pinned_reads_it(self):
        folder = self.write()
        counts = load_day(folder)
        self.assertEqual(counts, {"vol_forecast": 2, "risk_score": 2, "recommend_score": 2, "cluster": 2,
                                  "cluster_candidate": 2, "cluster_meta": 4})
        with pinned(read_manifest(folder)["day"]):
            self.assertEqual(latest_as_of(), {"kr": KR, "us": US})
            self.assertEqual(cluster_as_of(), {"kr": FRIDAY, "us": FRIDAY})

    def test_ticker_na_and_blank_cells(self):
        # 미국 티커 NA가 결측으로 읽히면 종목을 잇지 못한다. 빈 칸(s_event, s_value)은 None이다
        load_day(self.write())
        us = RiskScore.objects.get(instrument__symbol="NA")
        self.assertIsNone(us.s_event)
        self.assertFalse(us.suspended)
        self.assertIsNone(RecommendScore.objects.get(instrument__symbol="NA").s_value)

    def test_same_day_service_rows_replaced(self):
        # 배치 표에 같은 날 실제 행이 있어도(예측은 지우지 않고 쌓인다) 그날 입력으로 바꿔 넣는다. 부르는 쪽이 롤백한다
        kr = Instrument.objects.get(symbol="005930")
        VolForecast.objects.create(instrument=kr, as_of=KR, sigma_ann=0.9, method="lgbm@1")
        Cluster.objects.create(instrument=kr, as_of=FRIDAY, cluster_id="g-99", method="cluster@2")
        counts = load_day(self.write())
        assert counts["vol_forecast"] == 2 and counts["cluster"] == 2
        assert VolForecast.objects.get(instrument=kr, as_of=KR).sigma_ann == 0.3

    def test_load_day_fills_cap_and_cluster_meta(self):
        counts = load_day(self.write())
        self.assertEqual(counts["cluster_meta"], 4)  # 종목 2개: 상위 2행 + 스타일 2행
        self.assertEqual(Cluster.objects.get(instrument__symbol="005930").cap_krw, 1e12)
        self.assertEqual(ClusterMeta.objects.get(as_of=FRIDAY, node_id="gp-1").parent_id, "gs-1")

    def test_same_day_service_meta_replaced(self):
        ClusterMeta.objects.create(as_of=FRIDAY, node_id="gp-1", kind="parent", parent_id="gs-9", name="옛", size_kr=1,
                                   size_us=0, top="")
        load_day(self.write())
        self.assertEqual(ClusterMeta.objects.get(as_of=FRIDAY, node_id="gp-1").parent_id, "gs-1")

    def test_old_folder_without_cap_and_meta_stops(self):
        # JMC-89 전 inputs.py로 만든 폴더는 시가총액이 없어 카드가 한 장도 안 나온다. 조용히 돌지 않고 멈춘다
        folder = self.write()
        cl = pd.read_csv(folder / "cluster.csv", dtype={"symbol": str}, keep_default_na=False, na_values=[""])
        cl.drop(columns="cap_krw").to_csv(folder / "cluster.csv", index=False)
        with self.assertRaisesRegex(ValueError, "--refresh-cluster"):
            load_day(folder)
        cl.to_csv(folder / "cluster.csv", index=False)
        (folder / "cluster_meta.csv").unlink()
        with self.assertRaisesRegex(ValueError, "--refresh-cluster"):
            load_day(folder)

    def test_unknown_symbol_skipped(self):
        counts = load_day(self.write([*STOCKS, ("us", "GONE")]))
        self.assertEqual(counts["vol_forecast"], 2)


class SimulationModelTests(TestCase):
    ROW = {"risk_profile": "neutral", "seed_krw": 10_000_000, "check_months": 2, "variant": "managed",
           "start": date(2020, 1, 2), "end": date(2026, 12, 8), "method": "sim@1", "checks": [], "series": [],
           "summary": {}}

    def test_unique_key(self):
        Simulation.objects.create(**self.ROW)
        with self.assertRaises(IntegrityError):
            Simulation.objects.create(**self.ROW)
