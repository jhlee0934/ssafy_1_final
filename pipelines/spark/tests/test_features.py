import math
from datetime import date, timedelta

import pytest

import features

# 종가가 매일 1%씩 오르면 r = ln 1.01로 일정해 rv는 창 길이와 관계없이 sqrt(252) × ln 1.01이다
R = math.log(1.01)
RV = math.sqrt(252) * R
D0 = date(2026, 1, 1)


def d(k: int) -> date:
    return D0 + timedelta(days=k)


def _prices(spark, ks, zero=()):
    rows = [("kr", "000001", d(k), 100 * 1.01**k, 0 if k in zero else 100) for k in ks]
    return spark.createDataFrame(rows, "market string, symbol string, date date, close double, volume long")


def _calendar(spark, n):
    # 원천 캘린더 CSV는 모든 열이 문자열로 읽힌다
    return spark.createDataFrame([("kr", d(k).isoformat()) for k in range(n)], "market string, date string")


def _run(spark, ks, n_cal=100, zero=()):
    p = _prices(spark, ks, zero)
    out = features.build(p, _calendar(spark, n_cal), features.market_as_of(p))
    return {r.date: r for r in out.collect()}


def test_constant_return_gives_closed_form_rv(spark):
    r = _run(spark, range(100))[d(60)]
    for v in (r.rv5, r.rv20, r.rv60, r.y):
        assert abs(v - RV) < 1e-9
    assert r.y_valid is True


def test_first_rows_have_no_r_and_short_window_rv_empty(spark):
    rows = _run(spark, range(100))
    assert rows[d(0)].r is None
    assert rows[d(3)].rv5 is None
    assert abs(rows[d(4)].rv5 - RV) < 1e-9


def test_missing_row_and_resume_day_are_null(spark):
    rows = _run(spark, [k for k in range(100) if k != 50])
    assert d(50) not in rows or rows[d(50)].r is None
    assert rows[d(51)].r is None
    # 재개일의 큰 갭이 들어가지 않아 rv20은 유효 수익률 19개로 계산되고 값이 그대로다
    assert abs(rows[d(70)].rv20 - RV) < 1e-9


def test_zero_volume_day_is_suspended(spark):
    rows = _run(spark, range(100), zero={50})
    assert rows[d(50)].r is None
    assert rows[d(51)].r is None


def test_y_valid_false_when_more_than_5_missing(spark):
    # 재개일도 결측이 되므로 행 k개를 빼면 결측은 k+1일이다
    six = _run(spark, [k for k in range(100) if not 61 <= k <= 65])
    assert six[d(60)].y_valid is False
    # 믿을 수 없는 정답은 값도 남기지 않는다(y만 읽는 쪽이 오해하지 않게)
    assert six[d(60)].y is None
    five = _run(spark, [k for k in range(100) if not 61 <= k <= 64])
    assert five[d(60)].y_valid is True


def test_less_than_60_trading_days_has_no_rows(spark):
    assert _run(spark, range(59)) == {}


def test_y_empty_in_last_20_days(spark):
    rows = _run(spark, range(100))
    for k in range(80, 100):
        assert rows[d(k)].y is None
        assert rows[d(k)].y_valid is False


def test_grid_stops_at_last_traded_date(spark):
    rows = _run(spark, range(100), n_cal=120)
    assert max(rows) == d(99)
    assert abs(rows[d(79)].y - RV) < 1e-9


def test_placeholder_row_is_not_the_grid_end(spark):
    # 미국 일봉을 한국 낮에 받으면 거래량 0인 오늘 자리표시 행이 마지막에 붙는다
    rows = _run(spark, range(101), n_cal=120, zero={100})
    assert max(rows) == d(99)


def test_calendar_ending_before_as_of_fails(spark):
    # 캘린더를 늘리지 않으면 새 거래일이 조용히 빠지므로 실패시킨다
    p = _prices(spark, range(101))
    with pytest.raises(ValueError, match="캘린더"):
        features.build(p, _calendar(spark, 100), features.market_as_of(p))


def test_market_as_of_skips_zero_volume(spark):
    p = spark.createDataFrame(
        [("us", "AAPL", date(2026, 11, 27), 1.0, 100), ("us", "AAPL", date(2026, 11, 28), 1.0, 0)],
        "market string, symbol string, date date, close double, volume long",
    )
    assert features.market_as_of(p) == "2026-11-27"
