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


def test_dm_test_matches_hand_computation():
    # 시차 1 Newey-West: 평균 0.25, γ0 = 0.5625, γ1 = −0.296875, LRV = 0.5625 + 2·(1/2)·(−0.296875) = 0.265625
    stat, p = train.dm_test([1.0, -1.0, 0.5, 0.5], lag=1)
    mean = 0.25
    assert abs(stat - mean / math.sqrt(0.265625 / 4)) < 1e-12
    assert abs(p - 0.5 * math.erfc(-stat / math.sqrt(2))) < 1e-12


def test_dm_test_one_sided_favours_negative_diff():
    # d = HAR 손실 − rv20 손실. 음수가 고르게 많으면 HAR이 낫고 p가 작다
    rnd = random.Random(2)
    better = [-0.1 + rnd.gauss(0, 0.05) for _ in range(300)]
    assert train.dm_test(better)[1] < 0.01
    assert train.dm_test([-x for x in better])[1] > 0.99


def test_dm_test_degenerate_is_not_significant():
    # 차이가 상수(분산 0)거나 표본이 하나면 검정할 수 없다. 채택하지 않도록 p = 1
    assert train.dm_test([-0.1] * 50) == (0.0, 1.0)
    assert train.dm_test([-0.1]) == (0.0, 1.0)


def _evals(har, rv, n=(100, 300)):
    return [{"method": m, "test_year": 2019 + i, "n": n[i], "qlike": q[i]}
            for m, q in (("har@1", har), ("rv20@1", rv)) for i in range(2)]


def test_select_pools_qlike_by_rows_and_needs_both_conditions():
    diffs = [-0.1 + 0.01 * (k % 3) for k in range(200)]
    ok = train.select(_evals((0.2, 0.4), (0.3, 0.5)), diffs)
    # 연도 평균을 행 수로 가중해 모은다: (0.2·100 + 0.4·300) / 400
    assert abs(ok["qlike_har"] - 0.35) < 1e-12 and abs(ok["qlike_rv20"] - 0.45) < 1e-12
    assert ok["adopted"] is True and ok["p"] < 0.05
    # QLIKE 평균이 기준선보다 나쁘면 DM이 유의해도 채택하지 않는다(명세서 3.1)
    assert train.select(_evals((0.2, 0.6), (0.3, 0.5)), diffs)["adopted"] is False
    # 평균은 낫지만 DM이 유의하지 않으면 채택하지 않는다
    noisy = [(-1) ** k * 0.5 for k in range(200)]
    assert train.select(_evals((0.2, 0.4), (0.3, 0.5)), noisy)["adopted"] is False


def test_walk_forward_keeps_daily_loss_diff(spark):
    res = train.walk_forward(_synthetic_years(spark))
    har = [r for r in res if r["method"] == "har@1"]
    # 날짜별 횡단면 평균 손실 차(HAR − rv20). 시험 연도의 거래일마다 하나
    assert all(len(r["diffs"]) > 200 for r in har)
    assert sum(sum(r["diffs"]) for r in har) < 0


def _with_near_zero(spark, **rv):
    # 시험 연도(2019·2020)의 평일에 거래가 거의 없는 종목 Z의 행을 넣는다
    days = [date(2019, 6, 3), date(2019, 6, 4), date(2019, 6, 5), date(2020, 6, 2), date(2020, 6, 3), date(2020, 6, 4)]
    v = {"rv5": 0.3, "rv20": 0.3, "rv60": 0.3, **rv}
    bad = [("kr", "Z", day, v["rv5"], v["rv20"], v["rv60"], 0.3, True) for day in days]
    return _synthetic_years(spark).unionByName(spark.createDataFrame(bad, FEAT))


def _verdict(res):
    return train.select(res, [x for r in res for x in r.get("diffs", [])])


# 바닥값이 없을 때 채택되는가: rv20이면 기준선 손실이 1e10 수준이라 DM이 묶여 떨어진다. rv5면 HAR 예측이 계수(b₁<1)로
# 눌려 손실이 몇 천 수준이라 이 데이터에서는 아직 채택된다. 그래도 같은 꼬리라 평가에서 뺀다
@pytest.mark.parametrize("rv,adopted_without_floor", [({"rv20": 1e-6}, False), ({"rv5": 1e-6}, True)])
def test_walk_forward_ignores_near_zero_rv_rows(spark, monkeypatch, rv, adopted_without_floor):
    # RV≈1e-6 행 하나가 그날 손실 차를 지배해 DM 검정의 분산을 키운다(MR !120 리뷰). rv20이면 기준선이,
    # rv5면 HAR 예측이 0에 가까워진다. 두 방법 모두 같은 행을 평가에서 뺀다
    rows = _with_near_zero(spark, **rv)
    res = train.walk_forward(rows)
    assert [r["n"] for r in res] == [r["n"] for r in train.walk_forward(_synthetic_years(spark))]
    assert _verdict(res)["adopted"] is True
    monkeypatch.setattr(train, "EVAL_RV_FLOOR", 0.0)
    assert _verdict(train.walk_forward(rows))["adopted"] is adopted_without_floor


def test_dm_test_one_outlier_day_breaks_significance():
    # 바닥값이 없으면 하루 이상치만으로 p가 0.05를 넘는다(위 테스트가 그 행을 빼는 이유)
    rnd = random.Random(3)
    better = [-0.1 + rnd.gauss(0, 0.05) for _ in range(1900)]
    assert train.dm_test(better)[1] < 1e-6
    assert train.dm_test(better[:-1] + [5e5])[1] > 0.05
