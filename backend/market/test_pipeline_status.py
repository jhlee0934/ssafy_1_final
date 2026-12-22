"""파이프라인 단계별 건수·최신 시각(명세서 4.3 pipeline/status, 2.7 단계별 대조). ES·WebHDFS는 목으로 바꾸고,
목도 실제 배치(명세서 2.3의 /lake 폴더 깊이, pipeline-log 집계 모양)를 따라 만들어 뜻이 틀린 값을 잡게 한다."""
import io
import re
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock, skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from elasticsearch import ConnectionError as ESConnectionError

from market import pipeline_status as ps
from market.models import Calendar, Disclosure, Instrument, RiskScore, VolForecast

NOW = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
D1, D2 = date(2026, 12, 18), date(2026, 12, 19)
DAGS_DIR = Path(settings.BASE_DIR).parent / "pipelines" / "dags"
INDEX_ES = DAGS_DIR.parent / "spark" / "index_es.py"


def stage(r: dict, name: str) -> dict:
    return next(s for s in r["stages"] if s["stage"] == name)


def items(st: dict) -> dict:
    return {(i["name"], i["market"]): i for i in st["items"]}


def es_down():
    dead = mock.Mock(**{"indices.exists.side_effect": ESConnectionError("down"),
                        "search.side_effect": ESConnectionError("down")})
    return mock.patch.object(ps, "_es", return_value=dead)


def hdfs_down():
    return mock.patch.object(ps, "_list", side_effect=urllib.error.URLError("down"))


def stores_empty():
    """저장소는 살아 있는데 색인·폴더가 없는 상태. 오류도 로그도 없다."""
    empty = mock.Mock(**{"indices.exists.return_value": False})
    return [mock.patch.object(ps, "_es", return_value=empty), mock.patch.object(ps, "_list", return_value=None)]


def ms(s: str) -> int:
    return int(datetime.fromisoformat(s).timestamp() * 1000)


class IsoTests(SimpleTestCase):
    def test_formats_match_across_stores(self):
        assert ps._iso(date(2026, 12, 18)) == "2026-12-18"
        # ES 문자열·DB 시각 모두 UTC 초 단위로 맞춘다
        assert ps._iso("2026-12-22T07:18:00.000Z") == "2026-12-22T07:18:00+00:00"
        assert ps._iso(datetime(2026, 12, 22, 16, 18, 0, 500, tzinfo=timezone.utc)) == "2026-12-22T16:18:00+00:00"
        assert ps._iso(None) is None


class DbStageTests(TestCase):
    def setUp(self):
        mk = lambda market, sym, active=True: Instrument.objects.create(  # noqa: E731
            market=market, symbol=sym, currency="KRW" if market == "kr" else "USD", active=active)
        self.a, self.b, self.c = mk("kr", "A"), mk("kr", "B"), mk("kr", "C")
        mk("kr", "OLD", active=False)
        self.u = mk("us", "U")
        # 국내: 앞날은 셋 다, 최신일(D2)은 A·B만 예측. 위험 점수는 A만이고 총점이 비었다
        for inst in (self.a, self.b, self.c):
            VolForecast.objects.create(instrument=inst, as_of=D1, sigma_ann=0.2, method="m")
        for inst in (self.a, self.b):
            VolForecast.objects.create(instrument=inst, as_of=D2, sigma_ann=0.2, method="m")
        RiskScore.objects.create(instrument=self.a, as_of=D2, total=None, method="m")
        VolForecast.objects.create(instrument=self.u, as_of=D1, sigma_ann=0.3, method="m")
        self.addCleanup(mock.patch.stopall)
        for p in stores_empty():
            p.start()

    def test_service_db_counts_and_latest(self):
        got = items(stage(ps.status(NOW), "service_db"))
        assert got[("batch_instrument", None)]["count"] == 5 and got[("batch_instrument", None)]["latest_at"] is None
        # 미국이 하루 멈춘 것이 국내 최신일에 가려지지 않는다
        assert got[("batch_vol_forecast", "kr")] == {"name": "batch_vol_forecast", "market": "kr", "count": 5,
                                                     "latest_at": "2026-12-19"}
        assert got[("batch_vol_forecast", "us")] == {"name": "batch_vol_forecast", "market": "us", "count": 1,
                                                     "latest_at": "2026-12-18"}
        assert ("batch_vol_forecast", None) not in got
        # 행이 없는 시장도 0건으로 남는다
        assert got[("batch_risk_score", "us")]["count"] == 0 and got[("batch_risk_score", "us")]["latest_at"] is None
        assert got[("batch_fx_daily", None)]["count"] == 0

    def test_calendar_has_no_latest_because_it_holds_future_days(self):
        Calendar.objects.create(market="kr", date=date(2027, 6, 30), open_utc=NOW, close_utc=NOW)
        got = items(stage(ps.status(NOW), "service_db"))
        assert (got[("batch_calendar", None)]["count"], got[("batch_calendar", None)]["latest_at"]) == (1, None)

    def test_disclosure_index_scope_counts_what_the_index_holds(self):
        rows = [(self.a, 1, ""), (self.u, 364, "8-K"), (self.u, 2, "424B5"),  # 색인에 든다
                (self.u, 366, "8-K"), (self.u, 0, "424B2"), (self.u, 0, "424B3"), (self.u, 0, "FWP")]  # 빠진다
        for i, (inst, days, form) in enumerate(rows):
            Disclosure.objects.create(instrument=inst, filed_at=NOW - timedelta(days=days), form=form, title="t", source_id=str(i))
        got = items(stage(ps.status(NOW), "service_db"))
        assert (got[("batch_disclosure", "kr")]["count"], got[("batch_disclosure", "us")]["count"]) == (1, 6)
        assert got[("batch_disclosure_index_scope", None)] == {
            "name": "batch_disclosure_index_scope", "market": None, "count": 3, "latest_at": "2026-12-21T09:00:00+00:00"}

    @skipUnless(INDEX_ES.is_file(), "pipelines/spark가 없는 이미지")
    def test_disclosure_index_scope_matches_index_es(self):
        src = INDEX_ES.read_text(encoding="utf-8")
        assert int(re.search(r"^DISCLOSURE_DAYS = (\d+)", src, re.M)[1]) == ps.DISCLOSURE_INDEX_DAYS
        forms = re.search(r"^NOISE_FORMS = \{(.+?)\}", src, re.M)[1]
        assert set(re.findall(r'"([^"]+)"', forms)) == set(ps.DISCLOSURE_INDEX_SKIP_FORMS)

    def test_results_count_latest_day_per_market(self):
        got = items(stage(ps.status(NOW), "results"))
        assert (got[("batch_vol_forecast", "kr")]["count"], got[("batch_vol_forecast", "kr")]["latest_at"]) == (2, "2026-12-19")
        # 시장마다 최신 기준일이 따로다
        assert (got[("batch_vol_forecast", "us")]["count"], got[("batch_vol_forecast", "us")]["latest_at"]) == (1, "2026-12-18")
        assert got[("batch_recommend_score", "kr")] == {"name": "batch_recommend_score", "market": "kr", "count": 0,
                                                        "latest_at": None}

    def test_gaps_only_active_instruments_on_latest_day(self):
        got = items(stage(ps.status(NOW), "gaps"))
        # 비활성 OLD는 세지 않는다. 최신일에 C가 빠졌다
        assert got[("vol_forecast_missing", "kr")]["count"] == 1
        assert got[("risk_score_missing", "kr")]["count"] == 2
        assert got[("risk_score_total_null", "kr")]["count"] == 1
        # 위험 점수가 한 번도 없는 시장은 기준일이 없어 모름(None)이다
        assert got[("risk_score_missing", "us")]["count"] is None
        assert got[("vol_forecast_missing", "us")]["count"] == 0

    def test_stores_empty_is_not_an_error(self):
        r = ps.status(NOW)
        assert all(s["error"] is None for s in r["stages"])
        assert items(stage(r, "search_index"))[("news", None)]["count"] is None

    def test_stores_down_only_their_stage_fails_and_is_logged(self):
        with es_down(), hdfs_down(), self.assertLogs("market.pipeline_status", "WARNING") as logs:
            r = ps.status(NOW)
        assert {s["stage"]: s["error"] for s in r["stages"]} == {
            "collect": "ConnectionError", "hdfs": "URLError", "service_db": None, "search_index": "ConnectionError",
            "results": None, "gaps": None}
        assert stage(r, "collect")["items"] == [] and stage(r, "service_db")["items"]
        # 연결 장애는 예상된 일이라 트레이스 없는 경고다
        assert [r.levelname for r in logs.records] == ["WARNING"] * 3 and not any(r.exc_info for r in logs.records)

    def test_http_error_other_than_404_is_logged_with_trace(self):
        bad = urllib.error.HTTPError("u", 400, "bad op", {}, None)
        with mock.patch.object(ps, "_list", side_effect=bad), self.assertLogs("market.pipeline_status", "ERROR") as logs:
            r = ps.status(NOW)
        assert stage(r, "hdfs")["error"] == "HTTPError" and logs.records[0].exc_info

    def test_code_bug_is_logged_with_trace(self):
        with mock.patch.object(ps, "service_db", side_effect=KeyError("x")), \
             self.assertLogs("market.pipeline_status", "ERROR") as logs:
            r = ps.status(NOW)
        assert stage(r, "service_db")["error"] == "KeyError" and logs.records[0].exc_info

    def test_latest_day_failure_fails_results_and_gaps(self):
        with mock.patch.object(ps, "latest_days", side_effect=RuntimeError("db")), self.assertLogs("market.pipeline_status"):
            r = ps.status(NOW)
        assert stage(r, "results")["error"] == stage(r, "gaps")["error"] == "RuntimeError"

    def test_command_prints_table(self):
        out = io.StringIO()
        with hdfs_down(), self.assertLogs("market.pipeline_status"):
            call_command("pipeline_status", stdout=out)
        text = out.getvalue()
        assert "[서비스 원본]" in text and "batch_vol_forecast" in text and "조회 실패: URLError" in text
        assert "vol_forecast_missing (kr)" in text

    def test_command_indents_task_rows(self):
        fake = {"generated_at": "t", "stages": [{"stage": "collect", "error": None, "items": [
            {"name": "daily_kr", "market": "kr", "count": 9, "latest_at": None, "failed_24h": 0},
            {"name": "daily_kr/silver", "market": "kr", "count": 1500, "latest_at": None, "kind": "rows"}]}]}
        out = io.StringIO()
        with mock.patch("market.management.commands.pipeline_status.status", return_value=fake):
            call_command("pipeline_status", stdout=out)
        assert "  └ silver rows" in out.getvalue() and "silver (kr)" not in out.getvalue()


def dag_bucket(dag, last, recent_ok, failed, tasks=()):
    return {"key": dag,
            "ok": {"last": {"value_as_string": last} if last else {"value": None}},
            "recent_ok": {"doc_count": recent_ok}, "recent_failed": {"doc_count": failed},
            "rows": {"task": {"buckets": [{"key": t, "last": {"hits": {"hits": [{"_source": {"rows": n, "ts": ts}}]}}}
                                         for t, n, ts in tasks]}}}


class CollectTests(SimpleTestCase):
    def es(self, buckets, exists=True):
        return mock.Mock(**{"indices.exists.return_value": exists,
                            "search.return_value": {"aggregations": {"dag": {"buckets": buckets}}}})

    def test_dags_and_task_rows(self):
        es = self.es([
            dag_bucket("hourly_news", "2026-12-22T08:05:00.000Z", 12, 0,
                       [("news_naver", 840, "2026-12-22T08:03:10.000Z")]),
            dag_bucket("daily_kr", "2026-12-21T09:30:00.000Z", 9, 2,
                       [("silver", 15000000, "2026-12-21T09:10:00.000Z"), ("predict", 2480, "2026-12-21T09:25:00.000Z")])])
        got = {i["name"]: i for i in ps.collect(es, NOW)}
        assert got["daily_kr"] == {"name": "daily_kr", "market": "kr", "count": 9,
                                   "latest_at": "2026-12-21T09:30:00+00:00", "failed_24h": 2}
        # rows는 태스크마다 뜻이 달라 더하지 않고 태스크별 마지막 성공 값으로 둔다
        assert got["daily_kr/silver"]["count"] == 15000000 and got["daily_kr/predict"]["count"] == 2480
        assert got["daily_kr/predict"]["market"] == "kr" and got["daily_kr/predict"]["kind"] == "rows"
        assert "failed_24h" not in got["daily_kr/predict"] and got["hourly_news"]["market"] is None
        assert got["hourly_news/news_naver"]["latest_at"] == "2026-12-22T08:03:10+00:00"
        # 기록이 한 번도 없는 정기 DAG도 null로 남아 '안 돈 DAG'가 보인다
        assert got["monthly_train"] == {"name": "monthly_train", "market": None, "count": None, "latest_at": None,
                                        "failed_24h": None}
        # 기록이 없어도 시장은 DAG 이름에서 정한다
        assert got["daily_us"]["market"] == "us" and got["daily_us"]["count"] is None
        aggs = es.search.call_args.kwargs["aggs"]["dag"]["aggs"]
        # 재시도는 실패로 세지 않는다
        assert aggs["recent_failed"]["filter"]["bool"]["filter"][0] == {"term": {"status": "failed"}}

    def test_missing_index_is_not_an_error(self):
        es = self.es([], exists=False)
        got = ps.collect(es, NOW)
        assert [i["name"] for i in got] == list(ps.SCHEDULED_DAGS) and all(i["count"] is None for i in got)
        es.search.assert_not_called()

    @skipUnless(DAGS_DIR.is_dir(), "pipelines/dags가 없는 이미지")
    def test_scheduled_dags_match_airflow(self):
        ids = {m for f in DAGS_DIR.glob("*.py") for m in re.findall(r'dag_id="([a-z_]+)"', f.read_text(encoding="utf-8"))}
        assert set(ps.SCHEDULED_DAGS) == ids - {"bootstrap"}


class HdfsTests(SimpleTestCase):
    """명세서 2.3 배치를 따른 가짜 /lake. 층 폴더 시각은 오래됐고, 새 파티션은 더 깊은 폴더의 시각만 바꾼다."""
    TREE = {
        "/lake": [("raw", "2026-01-01T00:00:00+00:00"), ("silver", "2026-01-01T00:00:00+00:00"),
                  ("gold", "2026-01-01T00:00:00+00:00")],
        "/lake/raw": [("kr", "2026-01-02T00:00:00+00:00"), ("us", "2026-01-02T00:00:00+00:00")],
        "/lake/raw/kr": [("kis_daily", "2026-12-21T02:18:00+00:00"), ("dart", "2026-12-20T00:00:00+00:00")],
        "/lake/raw/us": [("sec", "2026-12-21T05:00:00+00:00")],
        "/lake/silver": [("price_daily", "2026-12-21T02:19:00+00:00")],
        "/lake/gold": [("risk_score", "2026-12-19T00:00:00+00:00")],
        # 국내가 as_of=12-18을 먼저 만들고 미국이 같은 as_of에 market=us를 더하면 as_of 폴더 시각만 바뀐다
        "/lake/gold/risk_score": [("as_of=2026-12-18", "2026-12-19T03:00:00+00:00")],
    }

    def fake_list(self, path):
        if path not in self.TREE:
            return None
        return [{"pathSuffix": n, "type": "DIRECTORY", "modificationTime": ms(t)} for n, t in self.TREE[path]]

    def test_latest_partition_time_not_layer_folder_time(self):
        with mock.patch.object(ps, "_list", side_effect=self.fake_list), \
             mock.patch.object(ps, "_summary", return_value={"fileCount": 120, "length": 4096}):
            got = {i["name"]: i for i in ps.hdfs()}
        # 층 폴더(raw: 1월 1일)가 아니라 dt= 파티션이 생기는 {market}/{source} 폴더의 최신 시각
        assert got["raw"] == {"name": "raw", "market": None, "count": 120, "latest_at": "2026-12-21T05:00:00+00:00",
                              "bytes": 4096}
        assert got["silver"]["latest_at"] == "2026-12-21T02:19:00+00:00"
        assert got["gold"]["latest_at"] == "2026-12-19T03:00:00+00:00"
        assert got["model"] == {"name": "model", "market": None, "count": None, "latest_at": None, "bytes": None}

    def test_empty_layer_has_count_but_no_time(self):
        tree = {"/lake": [("silver", "2026-01-01T00:00:00+00:00")], "/lake/silver": []}
        lst = lambda path: [{"pathSuffix": n, "type": "DIRECTORY", "modificationTime": ms(t)}  # noqa: E731
                            for n, t in tree[path]] if path in tree else None
        with mock.patch.object(ps, "_list", side_effect=lst), \
             mock.patch.object(ps, "_summary", return_value={"fileCount": 0, "length": 0}):
            got = {i["name"]: i for i in ps.hdfs()}
        assert (got["silver"]["count"], got["silver"]["latest_at"]) == (0, None)

    def test_layer_removed_between_calls_is_missing(self):
        with mock.patch.object(ps, "_list", side_effect=self.fake_list), mock.patch.object(ps, "_summary", return_value=None):
            got = ps.hdfs()
        assert all(i["count"] is None for i in got)

    def test_missing_lake_is_not_an_error(self):
        with mock.patch.object(ps, "_list", return_value=None):
            got = ps.hdfs()
        assert all(i["count"] is None for i in got) and [i["name"] for i in got] == list(ps.HDFS_DEPTH)

    def test_list_404_is_none_other_http_errors_raise(self):
        err = lambda code: urllib.error.HTTPError("u", code, "x", {}, None)  # noqa: E731
        with mock.patch("urllib.request.urlopen", side_effect=err(404)):
            assert ps._list("/lake") is None
        with mock.patch("urllib.request.urlopen", side_effect=err(500)), self.assertRaises(urllib.error.HTTPError):
            ps._list("/lake")
        with mock.patch("urllib.request.urlopen", side_effect=err(404)):
            assert ps._summary("/lake/raw") is None


class SearchIndexTests(SimpleTestCase):
    def test_counts_and_latest(self):
        es = mock.Mock()
        es.indices.exists.side_effect = lambda index: index != "disclosure"
        es.search.side_effect = lambda index, **body: {
            "hits": {"total": {"value": {"instrument": 9000, "news": 51234}[index]}},
            **({"aggregations": {"last": {"value_as_string": "2026-12-22T08:00:00.000Z"}}} if "aggs" in body else {})}
        got = {i["name"]: i for i in ps.search_index(es)}
        assert (got["instrument"]["count"], got["instrument"]["latest_at"]) == (9000, None)
        assert (got["news"]["count"], got["news"]["latest_at"]) == (51234, "2026-12-22T08:00:00+00:00")
        assert got["disclosure"]["count"] is None
        # 1만 건을 넘는 색인도 정확히 센다
        assert es.search.call_args.kwargs["track_total_hits"] is True


class ApiTests(TestCase):
    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        es_down().start()
        hdfs_down().start()

    def test_admin_only(self):
        assert self.client.get("/api/pipeline/status").status_code == 403
        user = get_user_model().objects.create_user("u@example.com", "pw-1234")
        self.client.force_login(user)
        assert self.client.get("/api/pipeline/status").status_code == 403

    def test_admin_gets_200_even_when_stores_down(self):
        admin = get_user_model().objects.create_superuser("a@example.com", "pw-1234")
        self.client.force_login(admin)
        with self.assertLogs("market.pipeline_status", "WARNING"):
            r = self.client.get("/api/pipeline/status")
        assert r.status_code == 200
        assert [s["stage"] for s in r.json()["stages"]] == ["collect", "hdfs", "service_db", "search_index", "results", "gaps"]
