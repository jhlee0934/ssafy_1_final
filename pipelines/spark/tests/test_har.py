import math
import random
from datetime import date, timedelta

import pytest

import predict
import train

FEAT = "market string, symbol string, date date, rv5 double, rv20 double, rv60 double, y double, y_valid boolean"
DAY = "market string, symbol string, rv5 double, rv20 double, rv60 double"
D0 = date(2026, 1, 1)


def d(k: int) -> date:
    return D0 + timedelta(days=k)


def _instrument(spark, rows):
    return spark.createDataFrame(rows, "market string, symbol string, leveraged boolean")


def test_fit_har_recovers_known_coefficients(spark):
    rnd = random.Random(0)
    rows = []
    for k in range(50):
        rv5, rv20, rv60 = (math.exp(rnd.uniform(-2.5, -0.5)) for _ in range(3))
        y = math.exp(0.1 + 0.2 * math.log(rv5) + 0.3 * math.log(rv20) + 0.4 * math.log(rv60))
        rows.append(("kr", "A", d(k), rv5, rv20, rv60, y, True))
    b = train.fit_har(spark.createDataFrame(rows, FEAT))
    for got, want in zip(b, [0.1, 0.2, 0.3, 0.4]):
        assert abs(got - want) < 1e-6


def test_qlike_zero_when_perfect(spark):
    same = spark.createDataFrame([(0.3, 0.3), (0.2, 0.2)], "y double, yhat double")
    assert abs(train.qlike(same, "y", "yhat")) < 1e-12
    one = spark.createDataFrame([(0.2, 0.1)], "y double, yhat double")
    assert abs(train.qlike(one, "y", "yhat") - (4 - math.log(4) - 1)) < 1e-12
    assert abs(train.rmse(one, "y", "yhat") - 0.1) < 1e-12


def _feat_rows(symbol, n, **over):
    return [("kr", symbol, d(k), over.get("rv5", 0.3), 0.3, 0.3, over.get("y", 0.3), over.get("y_valid", True)) for k in range(n)]


def test_training_rows_drop_last_20_trading_days_and_leveraged(spark):
    rows = _feat_rows("A", 100) + _feat_rows("LEV", 100) + _feat_rows("BAD", 100, y_valid=False)
    feat = spark.createDataFrame(rows, FEAT)
    inst = _instrument(spark, [("kr", "A", False), ("kr", "LEV", True), ("kr", "BAD", False)])
    out = train.training_rows(feat, inst, d(89).isoformat()).collect()
    assert max(r.date for r in out) == d(69)
    assert {r.symbol for r in out} == {"A"}


def test_training_rows_drop_zero_rv(spark):
    # 종가가 며칠 같으면 rv가 0이 되고 log(0)은 null이라 XᵀX가 깨진다
    feat = spark.createDataFrame(_feat_rows("A", 100) + _feat_rows("Z", 100, rv5=0.0), FEAT)
    inst = _instrument(spark, [("kr", "A", False), ("kr", "Z", False)])
    out = train.training_rows(feat, inst, d(99).isoformat()).collect()
    assert {r.symbol for r in out} == {"A"}


def test_training_rows_keeps_symbol_missing_from_instrument(spark):
    # 유니버스에서 빠진 종목이라도 레버리지로 표시된 게 아니면 학습에 쓴다
    feat = spark.createDataFrame(_feat_rows("A", 100), FEAT)
    out = train.training_rows(feat, _instrument(spark, []), d(99).isoformat()).collect()
    assert len(out) == 80


def _synthetic_years(spark):
    rnd = random.Random(1)
    rows, day = [], date(2016, 1, 4)
    while day <= date(2020, 12, 31):
        if day.weekday() < 5:
            for s in ("A", "B"):
                rv5, rv20, rv60 = (math.exp(rnd.uniform(-2.5, -0.5)) for _ in range(3))
                y = math.exp(0.1 + 0.2 * math.log(rv5) + 0.3 * math.log(rv20) + 0.4 * math.log(rv60) + rnd.gauss(0, 0.1))
                rows.append(("kr", s, day, rv5, rv20, rv60, y, True))
        day += timedelta(days=1)
    return spark.createDataFrame(rows, FEAT)


def test_walk_forward_gap_and_years(spark):
    rows = _synthetic_years(spark)
    res = train.walk_forward(rows)
    assert sorted((r["test_year"], r["method"]) for r in res) == [
        (2019, "har@1"), (2019, "rv20@1"), (2020, "har@1"), (2020, "rv20@1")
    ]
    days = sorted({r.date for r in rows.select("date").distinct().collect()})
    first_2019 = min(x for x in days if x.year == 2019)
    r19 = next(r for r in res if r["test_year"] == 2019 and r["method"] == "har@1")
    assert days.index(first_2019) - days.index(date.fromisoformat(r19["train_end"])) >= 20
    # 두 방법을 같은 시험 행으로 잰다
    assert {r["n"] for r in res if r["test_year"] == 2019} == {r19["n"]}
    # 데이터가 HAR 식을 따르므로 har@1이 rv20@1보다 낫다
    r19_rv = next(r for r in res if r["test_year"] == 2019 and r["method"] == "rv20@1")
    assert r19["qlike"] < r19_rv["qlike"]


def test_predict_uses_har_then_rv20_then_drops(spark):
    day = spark.createDataFrame(
        [
            ("kr", "ALL", 0.2, 0.3, 0.4),
            ("kr", "NO60", 0.2, 0.3, None),
            ("kr", "NO20", 0.2, None, 0.4),
            ("kr", "ZERO5", 0.0, 0.25, 0.4),
            ("kr", "ZERO20", 0.2, 0.0, None),
        ],
        DAY,
    )
    out = {r.symbol: r for r in predict.predict(day, [0.0, 0.0, 1.0, 0.0], "2026-11-30").collect()}
    assert out["ALL"].method == "har@1" and abs(out["ALL"].sigma_ann - 0.3) < 1e-12
    assert out["NO60"].method == "rv20@1" and out["NO60"].sigma_ann == 0.3
    assert out["ZERO5"].method == "rv20@1" and out["ZERO5"].sigma_ann == 0.25
    assert "NO20" not in out and "ZERO20" not in out


def test_predict_without_model_is_all_rv20(spark):
    day = spark.createDataFrame([("kr", "A", 0.2, 0.3, 0.4), ("kr", "B", 0.1, 0.2, 0.3)], DAY)
    assert {r.method for r in predict.predict(day, None, "2026-11-30").collect()} == {"rv20@1"}


def test_predict_output_columns_are_the_contract(spark):
    # 설계 5.2: B(risk_score)와의 약속이다
    out = predict.predict(spark.createDataFrame([("kr", "A", 0.2, 0.3, 0.4)], DAY), [0, 0, 1, 0], "2026-11-30")
    assert out.columns == ["market", "symbol", "as_of", "sigma_ann", "method"]
    assert dict(out.dtypes)["as_of"] == "date"
    assert out.first().as_of == date(2026, 11, 30)


def test_fit_har_empty_sample_fails(spark):
    # 표본이 비면 NaN 계수가 current.json에 쓰여 예측이 전부 걸러진다. 조용히 넘어가지 않게 실패시킨다
    with pytest.raises(ValueError, match="표본"):
        train.fit_har(spark.createDataFrame([], FEAT))


def test_qlike_median_ignores_few_huge_rows(spark):
    # 예측이 0에 가까운 행 하나가 평균 QLIKE를 지배해도 중앙값은 흔들리지 않는다
    rows = [(0.3, 0.3)] * 9 + [(0.2, 1e-6)]
    df = spark.createDataFrame(rows, "y double, yhat double")
    assert train.qlike(df, "y", "yhat") > 1e9
    assert abs(train.qlike_median(df, "y", "yhat")) < 1e-12


def test_walk_forward_reports_median_qlike(spark):
    res = train.walk_forward(_synthetic_years(spark))
    # 손실은 0 이상이고 오른쪽으로 꼬리가 길어 중앙값이 평균보다 작다
    assert all(0 <= r["qlike_med"] < r["qlike"] for r in res)


def test_predict_empty_day_fails(spark):
    # features를 다시 돌리지 않아 기준일 행이 없으면 빈 예측이 최신 파티션으로 잡힌다
    with pytest.raises(ValueError, match="features"):
        predict.predict(spark.createDataFrame([], DAY), [0, 0, 1, 0], "2026-11-30")
