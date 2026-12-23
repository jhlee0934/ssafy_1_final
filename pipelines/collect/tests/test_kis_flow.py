import pandas as pd

from datetime import date, datetime

from kis_flow import KST, first_day, merge, short_windows


def frame(dates, values):
    return pd.DataFrame({"date": dates, "value": values})


def test_merge_appends_and_new_wins_on_overlap():
    old = frame(["2026-12-01", "2026-12-02", "2026-12-03"], [1, 2, 3])
    new = frame(["2026-12-03", "2026-12-04"], [30, 4])
    out = merge(old, new)
    assert out["date"].tolist() == ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert out["value"].tolist() == [1, 2, 30, 4]


def test_merge_empty_old_takes_new():
    assert merge(frame([], []), frame(["2026-12-04"], [4]))["value"].tolist() == [4]


def test_short_windows_cover_range_in_100_day_chunks():
    w = short_windows("2016-12-01", "2017-12-31")
    assert w[0][0] == "20161201" and w[-1][1] == "20171231"
    assert all((pd.Timestamp(b) - pd.Timestamp(a)).days < 140 for a, b in w)
    # 창 사이에 빠지는 날이 없다
    assert all(pd.Timestamp(w[i + 1][0]) - pd.Timestamp(w[i][1]) == pd.Timedelta(days=1) for i in range(len(w) - 1))


def test_first_day_before_1540_uses_yesterday():
    assert first_day(datetime(2026, 12, 4, 15, 39, tzinfo=KST)) == date(2026, 12, 3)
    assert first_day(datetime(2026, 12, 4, 15, 40, tzinfo=KST)) == date(2026, 12, 4)
