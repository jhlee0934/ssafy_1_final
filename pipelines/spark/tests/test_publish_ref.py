from datetime import date

from publish_ref import ref_messages


def test_ref_messages(spark):
    df = spark.createDataFrame(
        [("kr", "005930", date(2026, 12, 8), 0.25, "rv20@1"), ("kr", "000660", date(2026, 12, 8), 0.41, "har@1")],
        "market string, symbol string, as_of date, sigma_ann double, method string")
    assert ref_messages(df) == [
        {"market": "kr", "symbol": "000660", "sigma_ann": 0.41, "as_of": "2026-12-08"},
        {"market": "kr", "symbol": "005930", "sigma_ann": 0.25, "as_of": "2026-12-08"}]
