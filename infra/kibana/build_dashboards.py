"""개발자 대시보드 넷(명세서 2.7)을 Kibana API로 만들고 dashboards.ndjson으로 내보낸다.

대시보드를 고칠 때 이 파일을 고쳐 다시 돌린다(화면에서 고친 것은 파일에 남지 않는다).
실행: python infra/kibana/build_dashboards.py  (kibana가 127.0.0.1:5601에 떠 있어야 한다)
내보낸 파일은 kibana-init이 뜰 때 불러온다. id를 고정해 두어 몇 번 돌려도 같은 객체를 덮어쓴다.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

KIBANA = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5601"
OUT = Path(__file__).with_name("dashboards.ndjson")
TIME = "ts"

# 처리 지연 = 싱크가 넣은 시각 − 이벤트 시각(초). 리플레이는 ts를 지금 시각으로 바꾸므로 시연에서도 뜻이 있다
LAG = ("if (doc['indexed_at'].size() > 0 && doc['ts'].size() > 0) { emit((doc['indexed_at'].value.toInstant()"
       ".toEpochMilli() - doc['ts'].value.toInstant().toEpochMilli()) / 1000.0); }")

DATA_VIEWS = {
    "pipeline-log": {},
    "alert-event": {"lag_seconds": {"type": "double", "script": {"source": LAG}}},
    "user-event": {},
}


def call(method: str, path: str, body=None) -> dict:
    req = urllib.request.Request(f"{KIBANA}{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"kbn-xsrf": "true", "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def dv_id(index: str) -> str:
    return f"jmc-dv-{index}"


def col_date() -> dict:
    return {"label": "시각", "customLabel": True, "dataType": "date", "operationType": "date_histogram", "sourceField": TIME,
            "isBucketed": True, "scale": "interval", "params": {"interval": "auto", "includeEmptyRows": True}}


def col_count(label: str = "건수") -> dict:
    return {"label": label, "customLabel": True, "dataType": "number", "operationType": "count", "isBucketed": False, "scale": "ratio",
            "sourceField": "___records___", "params": {"emptyAsNull": True}}


def col_terms(field: str, label: str, order_by: str, size: int = 10) -> dict:
    return {"label": label, "customLabel": True, "dataType": "string", "operationType": "terms", "sourceField": field, "isBucketed": True,
            "scale": "ordinal", "params": {"size": size, "orderBy": {"type": "column", "columnId": order_by},
                                           "orderDirection": "desc", "otherBucket": True, "missingBucket": False}}


def col_metric(op: str, field: str, label: str) -> dict:
    return {"label": label, "customLabel": True, "dataType": "number", "operationType": op, "sourceField": field, "isBucketed": False,
            "scale": "ratio", "params": {"emptyAsNull": True}}


def lens(oid: str, title: str, index: str, columns: dict, series: str, x: str, ys: list[str],
         split: str | None = None, query: str = "") -> dict:
    layer = {"layerId": "L1", "layerType": "data", "seriesType": series, "xAccessor": x, "accessors": ys}
    # Lens는 묶는 칸(x·분할)이 값 칸보다 앞에 와야 표를 만든다. 순서가 틀리면 "column name or index is invalid"
    order = [k for k, c in columns.items() if c["isBucketed"]] + [k for k, c in columns.items() if not c["isBucketed"]]
    if split:
        layer["splitAccessor"] = split
    return {"type": "lens", "id": oid, "attributes": {
        "title": title, "visualizationType": "lnsXY",
        "state": {"datasourceStates": {"formBased": {"layers": {"L1": {
            "columns": columns, "columnOrder": order, "incompleteColumns": {}}}}},
            "visualization": {"legend": {"isVisible": True, "position": "right"}, "valueLabels": "hide",
                              "preferredSeriesType": series, "layers": [layer]},
            "query": {"query": query, "language": "kuery"}, "filters": [], "internalReferences": [],
            "adHocDataViews": {}}},
        "references": [{"type": "index-pattern", "id": dv_id(index), "name": "indexpattern-datasource-layer-L1"}]}


def search(oid: str, title: str, index: str, query: str, columns: list[str]) -> dict:
    source = {"query": {"query": query, "language": "kuery"}, "filter": [],
              "indexRefName": "kibanaSavedObjectMeta.searchSourceJSON.index"}
    return {"type": "search", "id": oid, "attributes": {
        "title": title, "columns": columns, "sort": [[TIME, "desc"]],
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps(source)}},
        "references": [{"name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern",
                        "id": dv_id(index)}]}


def dashboard(oid: str, title: str, panels: list[dict]) -> dict:
    grid, refs = [], []
    for i, p in enumerate(panels):
        # 두 칸씩 나란히, 한 칸은 반 폭(48칸 격자의 24)
        grid.append({"type": p["type"], "panelIndex": str(i), "panelRefName": f"panel_{i}", "embeddableConfig": {},
                     "gridData": {"x": (i % 2) * 24, "y": (i // 2) * 15, "w": 24, "h": 15, "i": str(i)}})
        refs.append({"name": f"panel_{i}", "type": p["type"], "id": p["id"]})
    return {"type": "dashboard", "id": oid, "attributes": {
        "title": title, "panelsJSON": json.dumps(grid), "optionsJSON": json.dumps({"useMargins": True}),
        "timeRestore": True, "timeFrom": "now-7d", "timeTo": "now",
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps({"query": {"query": "", "language": "kuery"},
                                                                  "filter": []})}},
        "references": refs}


def objects() -> list[dict]:
    views = [{"type": "index-pattern", "id": dv_id(i), "attributes": {
        "title": i, "name": i, "timeFieldName": TIME, "runtimeFieldMap": json.dumps(rt)}} for i, rt in DATA_VIEWS.items()]

    # 수집 실패율: 재시도(up_for_retry)는 같은 실행이 아직 끝나지 않은 것이라 분모에서 뺀다
    fail_rate = lens("jmc-lens-fail-rate", "DAG별 태스크 결과 비율", "pipeline-log",
                     {"x": col_terms("dag", "DAG", "y", 20), "y": col_count(), "s": col_terms("status", "결과", "y")},
                     "bar_percentage_stacked", "x", ["y"], "s", "not status:up_for_retry")
    fail_trend = lens("jmc-lens-fail-trend", "실패한 태스크 수", "pipeline-log",
                      {"x": col_date(), "y": col_count("실패"), "s": col_terms("dag", "DAG", "y")},
                      "bar_stacked", "x", ["y"], "s", "status:failed")
    fail_list = search("jmc-search-fail-list", "최근 실패", "pipeline-log", "status:failed",
                       ["dag", "task", "market", "error", "seconds"])
    task_secs = lens("jmc-lens-task-seconds", "태스크 실행 시간(초, 최댓값)", "pipeline-log",
                     {"x": col_date(), "y": col_metric("max", "seconds", "최댓값"), "s": col_terms("dag", "DAG", "y")},
                     "line", "x", ["y"], "s", "status:success")

    lag = lens("jmc-lens-lag", "알림 처리 지연(초)", "alert-event",
               {"x": col_date(), "m": col_metric("median", "lag_seconds", "중앙값"),
                "p": col_metric("max", "lag_seconds", "최댓값")}, "line", "x", ["m", "p"])
    lag_by_type = lens("jmc-lens-lag-type", "유형별 처리 지연 중앙값(초)", "alert-event",
                       {"x": col_terms("type", "유형", "y"), "y": col_metric("median", "lag_seconds", "중앙값")},
                       "bar", "x", ["y"])

    # alert-event는 Flink 감지 건수다. 급변은 종목 단위라 받은 사람 수가 아니고 공시·점검일 알림도 없어 '발송'이라 부르지 않는다
    alerts_type = lens("jmc-lens-alert-type", "급변·손절선 감지 건수(유형별)", "alert-event",
                       {"x": col_date(), "y": col_count(), "s": col_terms("type", "유형", "y")}, "bar_stacked", "x", ["y"], "s")
    alerts_replay = lens("jmc-lens-alert-replay", "급변·손절선 감지 건수(실제·리플레이)", "alert-event",
                         {"x": col_date(), "y": col_count(), "s": col_terms("replay", "리플레이", "y")},
                         "bar_stacked", "x", ["y"], "s")

    act_event = lens("jmc-lens-activity", "사용자 활동(이벤트별)", "user-event",
                     {"x": col_date(), "y": col_count(), "s": col_terms("event", "이벤트", "y")}, "bar_stacked", "x", ["y"], "s")
    act_symbol = lens("jmc-lens-activity-symbol", "많이 연 종목 상위 10", "user-event",
                      {"x": col_terms("symbol", "종목", "y"), "y": col_count()}, "bar_horizontal", "x", ["y"])

    boards = [
        dashboard("jmc-dash-collect", "수집 실패율", [fail_rate, fail_trend, task_secs, fail_list]),
        dashboard("jmc-dash-lag", "처리 지연", [lag, lag_by_type]),
        dashboard("jmc-dash-alerts", "급변·손절선 감지 건수", [alerts_type, alerts_replay]),
        dashboard("jmc-dash-activity", "사용자 활동", [act_event, act_symbol]),
    ]
    return views + [fail_rate, fail_trend, fail_list, task_secs, lag, lag_by_type, alerts_type, alerts_replay,
                    act_event, act_symbol] + boards


def main() -> None:
    objs = objects()
    for o in objs:
        call("POST", f"/api/saved_objects/{o['type']}/{o['id']}?overwrite=true",
             {"attributes": o["attributes"], "references": o.get("references", [])})
    req = urllib.request.Request(f"{KIBANA}/api/saved_objects/_export", method="POST", headers={
        "kbn-xsrf": "true", "Content-Type": "application/json"}, data=json.dumps({
            "objects": [{"type": "dashboard", "id": o["id"]} for o in objs if o["type"] == "dashboard"],
            "includeReferencesDeep": True, "excludeExportDetails": True}).encode())
    with urllib.request.urlopen(req) as r:
        lines = sorted(r.read().decode("utf-8").splitlines())
    # 내보낸 순서가 회차마다 달라 diff가 흔들리지 않게 정렬하고, 매번 바뀌는 시각 필드는 뺀다
    clean = []
    for line in lines:
        o = json.loads(line)
        for k in ("updated_at", "created_at", "version", "updated_by", "created_by"):
            o.pop(k, None)
        clean.append(json.dumps(o, ensure_ascii=False, sort_keys=True))
    OUT.write_text("\n".join(clean) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(clean)}개 객체 -> {OUT}")


if __name__ == "__main__":
    main()
