"""파이프라인 단계별 건수·최신 시각(명세서 4.3 pipeline/status, 2.7 단계별 대조).

수집(pipeline-log) → HDFS 적재(/lake 층) → 서비스 원본(batch_* 표) → 검색 색인 → 추천 결과 순으로 세고,
최신 기준일에 가공이 빠진 종목 수를 더한다. 한 단계의 저장소가 꺼져도 그 단계만 error로 두고 나머지는 센다.
저장소는 살아 있는데 색인·폴더가 아직 없으면 error가 아니라 count·latest_at이 null인 항목이다.
"""
import json
import logging
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

from django.conf import settings
from django.db.models import Count, Max
from elasticsearch import ConnectionError as ESConnectionError
from elasticsearch import ConnectionTimeout, Elasticsearch

from market import models as m

log = logging.getLogger(__name__)

# 수집 단계에서 실패를 세는 창. Kibana '수집 실패율'은 추이를, 여기서는 지금 끊긴 DAG가 있는지만 본다
RECENT = timedelta(hours=24)
# 정해진 주기로 도는 DAG(pipelines/dags). 기록이 한 번도 없어도 목록에 남겨 '안 돈 DAG'가 보이게 한다.
# bootstrap은 손으로 한 번 돌리는 초기 적재라 뺀다. 테스트가 pipelines/dags의 dag_id와 맞는지 본다
SCHEDULED_DAGS = ("daily_kr", "daily_us", "hourly_news", "monthly_cluster", "monthly_etf", "monthly_train",
                  "quarterly_fin", "tick_archive")
HDFS_TIMEOUT = 3
# 층마다 새 파티션 폴더(dt=·as_of=)가 생기거나 통째로 덮어쓰이는 폴더의 깊이(명세서 2.3 배치). 폴더 수정 시각은 바로 아래
# 항목이 생기거나 지워질 때만 바뀌어, 층 폴더 자체의 시각은 처음 만든 때에 머문다. 그래서 이 깊이까지 내려가 최댓값을 쓴다
#   raw/{market}/{source}/dt=…  tick/market=…/dt=…  silver/{table}/market=…  model/{market}/{method}/…
#   gold/{table}/as_of=…/market=…: 두 시장이 같은 as_of를 쓰면 뒤 시장은 as_of= 폴더 시각만 바꿔 두 단계를 본다
#   (as_of가 없는 features·market_sentiment·model_eval은 gold/{table}/market=…이라 두 단계가 market= 폴더다)
HDFS_DEPTH = {"raw": 2, "tick": 1, "silver": 1, "gold": 2, "model": 2}
# 저장소가 꺼졌거나 닿지 않는 예상된 장애. 트레이스 없이 경고 한 줄만 남긴다(URLError·시간 초과는 OSError다).
# 404가 아닌 HTTPError도 OSError지만 잘못 만든 요청(400) 같은 코드 버그일 수 있어 트레이스로 남긴다
STORE_DOWN = (OSError, ESConnectionError, ConnectionTimeout)
# (표, '언제까지 들어왔나'를 보는 기준 필드, 시장 필드). 시장 필드가 있으면 시장마다 한 항목이다: 합친 최댓값은 한 시장만
# 멈춰도 다른 시장 날짜에 가려진다. batch_instrument는 기준일이 없고 batch_calendar는 앞으로의 거래일까지 들어 있어
# 최댓값이 늘 달력의 끝이라 건수만 센다. 환율과 군집 트리(시장을 넘는다)는 시장이 없다
SERVICE_TABLES = [
    (m.Instrument, None, None), (m.PriceDaily, "date", "instrument__market"), (m.FxDaily, "date", None),
    (m.Calendar, None, None), (m.Fundamentals, "as_of", "instrument__market"),
    (m.Disclosure, "filed_at", "instrument__market"), (m.MarketSentiment, "date", "market"),
    (m.VolForecast, "as_of", "instrument__market"), (m.RiskScore, "as_of", "instrument__market"),
    (m.RecommendScore, "as_of", "instrument__market"), (m.Cluster, "as_of", "instrument__market"),
    (m.ClusterMeta, "as_of", None), (m.ClusterCandidate, "as_of", "instrument__market"),
]
# disclosure 색인이 담는 범위(명세서 2.7). pipelines/spark/index_es.py와 같은 값이어야 한다: 백엔드 이미지에 pipelines가 없어
# 불러오지 못하고 여기 다시 적는다. 테스트가 둘이 맞는지 본다
DISCLOSURE_INDEX_DAYS = 365
DISCLOSURE_INDEX_SKIP_FORMS = ("424B2", "424B3", "FWP")
SEARCH_INDEXES = [("instrument", None), ("news", "published_at"), ("disclosure", "filed_at")]
RESULT_TABLES = [m.VolForecast, m.RiskScore, m.RecommendScore]
MARKETS = ("kr", "us")


def _iso(v) -> str | None:
    """latest_at 형식을 맞춘다: 기준일은 YYYY-MM-DD, 시각은 UTC 초 단위 ISO 8601."""
    if v is None:
        return None
    if isinstance(v, str):
        # ES max 집계의 value_as_string(예: 2026-12-22T07:18:00.000Z)
        v = datetime.fromisoformat(v)
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat(timespec="seconds")
    return v.isoformat()


def _item(name: str, count: int | None, latest, market: str | None = None, **extra) -> dict:
    return {"name": name, "market": market, "count": count, "latest_at": _iso(latest), **extra}


def _stage(stage: str, fn) -> dict:
    try:
        return {"stage": stage, "items": fn(), "error": None}
    except Exception as e:  # noqa: BLE001
        # 저장소마다 예외 종류가 달라(ES·URLError·DB) 모두 받는다. 응답에는 종류만 준다(메시지에 접속 주소가 섞일 수 있다).
        # 코드 버그도 여기로 오므로 그때는 트레이스를 남긴다
        if isinstance(e, STORE_DOWN) and not isinstance(e, urllib.error.HTTPError):
            log.warning("파이프라인 단계 조회 실패: %s %r", stage, e)
        else:
            log.exception("파이프라인 단계 조회 실패: %s", stage)
        return {"stage": stage, "items": [], "error": type(e).__name__}


def _es() -> Elasticsearch:
    return Elasticsearch(settings.ELASTICSEARCH_URL, request_timeout=3, max_retries=0, retry_on_timeout=False)


def _range_since(since: str, status: str) -> dict:
    return {"bool": {"filter": [{"term": {"status": status}}, {"range": {"ts": {"gte": since}}}]}}


def _dag_market(dag: str) -> str | None:
    # pipeline-log의 market과 같은 규칙(pipelines/dags/pipeline_log.py): 이름이 _kr·_us로 끝날 때만
    tail = dag.rsplit("_", 1)[-1]
    return tail if tail in MARKETS else None


def collect(es: Elasticsearch, now: datetime) -> list[dict]:
    """DAG 항목(24시간 성공 실행 수, 마지막 성공, 24시간 실패 수)과 그 아래 rows를 남기는 태스크 항목(마지막 성공의 rows)."""
    if not es.indices.exists(index="pipeline-log"):
        return [_item(d, None, None, _dag_market(d), failed_24h=None) for d in SCHEDULED_DAGS]
    since = (now - RECENT).isoformat()
    res = es.search(index="pipeline-log", size=0, aggs={"dag": {"terms": {"field": "dag", "size": 100}, "aggs": {
        "ok": {"filter": {"term": {"status": "success"}}, "aggs": {"last": {"max": {"field": "ts"}}}},
        "recent_ok": {"filter": _range_since(since, "success")},
        # 재시도(up_for_retry)는 실패로 세지 않는다(Kibana 수집 실패율과 같은 기준, 명세서 2.7)
        "recent_failed": {"filter": _range_since(since, "failed")},
        # rows는 태스크마다 뜻이 다르다(수집 파일 행, silver 표 전체 행, 예측 건수). 더하지 않고 태스크마다 마지막 성공 값만 준다
        "rows": {"filter": {"bool": {"filter": [{"term": {"status": "success"}}, {"exists": {"field": "rows"}}]}},
                 "aggs": {"task": {"terms": {"field": "task", "size": 100}, "aggs": {
                     "last": {"top_hits": {"size": 1, "sort": [{"ts": "desc"}], "_source": ["rows", "ts"]}}}}}},
    }}})
    seen, out = set(), []
    for b in res["aggregations"]["dag"]["buckets"]:
        dag = b["key"]
        seen.add(dag)
        mk = _dag_market(dag)
        out.append(_item(dag, b["recent_ok"]["doc_count"], b["ok"]["last"].get("value_as_string"), mk,
                         failed_24h=b["recent_failed"]["doc_count"]))
        for t in b["rows"]["task"]["buckets"]:
            src = t["last"]["hits"]["hits"][0]["_source"]
            out.append(_item(f"{dag}/{t['key']}", src["rows"], src["ts"], mk, kind="rows"))
    out += [_item(d, None, None, _dag_market(d), failed_24h=None) for d in SCHEDULED_DAGS if d not in seen]
    return sorted(out, key=lambda x: x["name"])


def _list(path: str) -> list[dict] | None:
    """WebHDFS LISTSTATUS. 경로가 없으면 None(저장소 장애와 구분한다)."""
    url = f"{settings.WEBHDFS_URL.rstrip('/')}/webhdfs/v1{path}?op=LISTSTATUS"
    try:
        with urllib.request.urlopen(url, timeout=HDFS_TIMEOUT) as r:  # noqa: S310 (주소는 설정값)
            return json.load(r)["FileStatuses"]["FileStatus"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _summary(path: str) -> dict | None:
    """WebHDFS GETCONTENTSUMMARY. 목록을 읽은 뒤 그 사이 지워졌으면 None."""
    url = f"{settings.WEBHDFS_URL.rstrip('/')}/webhdfs/v1{path}?op=GETCONTENTSUMMARY"
    try:
        with urllib.request.urlopen(url, timeout=HDFS_TIMEOUT) as r:  # noqa: S310
            return json.load(r)["ContentSummary"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _newest_dir(path: str, depth: int) -> int | None:
    """path 아래 depth 단계 폴더들의 수정 시각(ms) 중 최댓값."""
    dirs = [s for s in (_list(path) or []) if s["type"] == "DIRECTORY"]
    if depth == 1:
        return max((s["modificationTime"] for s in dirs), default=None)
    found = [_newest_dir(f"{path}/{s['pathSuffix']}", depth - 1) for s in dirs]
    return max((t for t in found if t is not None), default=None)


def hdfs() -> list[dict]:
    """/lake 층마다 파일 수·바이트와 가장 최근에 파티션이 생긴(덮어쓰인) 시각."""
    present = {s["pathSuffix"] for s in (_list("/lake") or [])}
    out = []
    for layer, depth in HDFS_DEPTH.items():
        cs = _summary(f"/lake/{layer}") if layer in present else None
        if cs is None:
            out.append(_item(layer, None, None, bytes=None))
            continue
        ms = _newest_dir(f"/lake/{layer}", depth)
        ts = datetime.fromtimestamp(ms // 1000, tz=timezone.utc) if ms is not None else None
        out.append(_item(layer, cs["fileCount"], ts, bytes=cs["length"]))
    return out


def service_db(now: datetime) -> list[dict]:
    out = []
    for model, field, market in SERVICE_TABLES:
        name = model._meta.db_table
        aggs = {"n": Count("pk"), **({"last": Max(field)} if field else {})}
        if market:
            by = {row[market]: row for row in model.objects.values(market).annotate(**aggs)}
            # 행이 하나도 없는 시장도 0건으로 남겨 빠진 것이 보이게 한다
            out += [_item(name, by.get(mk, {}).get("n", 0), by.get(mk, {}).get("last"), mk) for mk in MARKETS]
        else:
            agg = model.objects.aggregate(**aggs)
            out.append(_item(name, agg["n"], agg.get("last")))
        if model is m.Disclosure:
            # 전체 행은 색인의 약 10배라 대조가 안 된다. 색인과 같은 조건으로 센 값을 disclosure 색인처럼 시장을 합쳐 하나 더 준다
            agg = (model.objects.filter(filed_at__gte=now - timedelta(days=DISCLOSURE_INDEX_DAYS))
                   .exclude(form__in=DISCLOSURE_INDEX_SKIP_FORMS).aggregate(**aggs))
            out.append(_item("batch_disclosure_index_scope", agg["n"], agg["last"]))
    return out


def search_index(es: Elasticsearch) -> list[dict]:
    out = []
    for index, field in SEARCH_INDEXES:
        if not es.indices.exists(index=index):
            out.append(_item(index, None, None))
            continue
        body = {"size": 0, "track_total_hits": True}
        if field:
            body["aggs"] = {"last": {"max": {"field": field}}}
        res = es.search(index=index, **body)
        last = res.get("aggregations", {}).get("last", {}).get("value_as_string")
        out.append(_item(index, res["hits"]["total"]["value"], last))
    return out


def latest_days() -> dict[tuple[str, str], date | None]:
    """(표, 시장) → 최신 기준일. 국내·미국은 마지막 거래일이 달라 시장마다 따로 구한다."""
    return {(model._meta.db_table, mk): model.objects.filter(instrument__market=mk).aggregate(d=Max("as_of"))["d"]
            for model in RESULT_TABLES for mk in MARKETS}


def results(days: dict) -> list[dict]:
    """예측·위험 점수·추천 점수의 시장별 최신 기준일과 그날 건수."""
    out = []
    for model in RESULT_TABLES:
        for mk in MARKETS:
            d = days[(model._meta.db_table, mk)]
            n = model.objects.filter(instrument__market=mk, as_of=d).count() if d else 0
            out.append(_item(model._meta.db_table, n, d, mk))
    return out


def gaps(days: dict) -> list[dict]:
    """최신 기준일에 활성 종목인데 변동성 예측·위험 점수가 없거나 총점이 빈 수. 0이 아니어도 고장은 아니다:
    상장 직후처럼 이력이 모자라 RV 피처가 비는 종목은 예측하지 않는다(명세서 3.1)."""
    out = []
    for mk in MARKETS:
        active = m.Instrument.objects.filter(market=mk, active=True)
        for model, name in ((m.VolForecast, "vol_forecast_missing"), (m.RiskScore, "risk_score_missing")):
            d = days[(model._meta.db_table, mk)]
            have = model.objects.filter(instrument__market=mk, as_of=d).values("instrument_id")
            out.append(_item(name, active.exclude(pk__in=have).count() if d else None, d, mk))
        d = days[(m.RiskScore._meta.db_table, mk)]
        n = m.RiskScore.objects.filter(instrument__market=mk, as_of=d, total__isnull=True).count() if d else None
        out.append(_item("risk_score_total_null", n, d, mk))
    return out


def status(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    es = _es()
    try:
        stages = [_stage("collect", lambda: collect(es, now)), _stage("hdfs", hdfs), _stage("service_db", lambda: service_db(now)),
                  _stage("search_index", lambda: search_index(es))]
    finally:
        es.close()
    # 최신 기준일은 results·gaps가 함께 쓴다. 한 번만 구하고, 실패하면 두 단계가 그 error를 함께 받는다
    try:
        days = latest_days()
    except Exception as e:  # noqa: BLE001
        log.exception("파이프라인 최신 기준일 조회 실패")
        stages += [{"stage": name, "items": [], "error": type(e).__name__} for name in ("results", "gaps")]
    else:
        stages += [_stage("results", lambda: results(days)), _stage("gaps", lambda: gaps(days))]
    return {"generated_at": now.isoformat(timespec="seconds"), "stages": stages}
