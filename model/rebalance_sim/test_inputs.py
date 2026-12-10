from datetime import date

from inputs import check_days, on_or_before


def test_check_days_grid_and_weekend():
    days = check_days(date(2020, 1, 2), date(2020, 12, 31))
    # 5/2는 토요일이라 5/4 월요일로 민다
    assert days[:3] == [date(2020, 1, 2), date(2020, 3, 2), date(2020, 5, 4)]
    assert days[-1] == date(2020, 11, 2) and len(days) == 6


def test_check_days_month_end_does_not_shrink():
    # 8/31 + 6개월 = 2/28(일요일) → 3/1. 앞 결과에 이어 더하면 2/28 → 8/28로 줄어든다
    assert check_days(date(2020, 8, 31), date(2021, 9, 1), 6) == [date(2020, 8, 31), date(2021, 3, 1), date(2021, 8, 31)]


def test_check_days_rolled_past_end_is_dropped():
    # 2020-05-02(토)를 민 5/4가 끝(5/3)보다 늦으면 넣지 않는다
    assert check_days(date(2020, 1, 2), date(2020, 5, 3)) == [date(2020, 1, 2), date(2020, 3, 2)]


def test_on_or_before():
    ds = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)]
    assert on_or_before(ds, date(2020, 1, 5)) == date(2020, 1, 3)
    assert on_or_before(ds, date(2020, 1, 6)) == date(2020, 1, 6)
    assert on_or_before(ds, date(2020, 1, 1)) is None
