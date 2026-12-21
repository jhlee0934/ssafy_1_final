import pandas as pd

import kis_prices
from kis_prices import drop_unfinished, merge_update

K = dict(date_col="stck_bsop_date", close_col="stck_clpr")


def df(rows):
    return pd.DataFrame(rows, columns=["stck_bsop_date", "stck_clpr"], dtype=str)


def test_appends_only_new_dates():
    old = df([("20261115", "99"), ("20261116", "100"), ("20261117", "101")])
    new = df([("20261116", "100"), ("20261117", "101"), ("20261118", "102")])
    got = merge_update(old, new, **K)
    assert list(got["stck_bsop_date"]) == ["20261115", "20261116", "20261117", "20261118"]


def test_changed_close_in_overlap_means_refetch():
    old = df([("20261116", "100"), ("20261117", "101")])
    new = df([("20261116", "50"), ("20261117", "50.5"), ("20261118", "51")])
    assert merge_update(old, new, **K) is None


def test_provisional_last_row_is_overwritten_not_refetched():
    # 장 전에 받으면 KIS가 아직 열리지 않은 날의 자리표시 행(전날 종가, 거래량 0)을 준다
    old = df([("20261105", "733.0000"), ("20261106", "733.0000")])
    new = df([("20261105", "733.0000"), ("20261106", "735.2900"), ("20261109", "740.0000")])
    got = merge_update(old, new, **K)
    assert list(got["stck_clpr"]) == ["733.0000", "735.2900", "740.0000"]


def test_same_value_different_format_is_not_a_change():
    old = pd.DataFrame({"xymd": ["20261116", "20261117"], "clos": ["123.4500", "124.0000"]})
    new = pd.DataFrame({"xymd": ["20261116", "20261117", "20261118"], "clos": ["123.45", "124", "125"]})
    assert len(merge_update(old, new, date_col="xymd", close_col="clos")) == 3


def test_no_new_rows_returns_old_unchanged():
    old = df([("20261116", "100"), ("20261117", "101")])
    assert merge_update(old, df([("20261116", "100"), ("20261117", "101")]), **K) is old


def test_no_overlap_means_refetch():
    # 거래정지 등으로 마지막 날짜가 오래돼 받은 구간과 겹치지 않으면 수정주가 여부를 알 수 없다
    old = df([("20260529", "101"), ("20260601", "100")])
    assert merge_update(old, df([("20261117", "90")]), **K) is None


def test_empty_response_keeps_old():
    old = df([("20261117", "101")])
    assert merge_update(old, df([]), **K) is old


def test_stale_file_is_refetched_without_partial_request(tmp_path):
    # 마지막 날짜가 STALE_DAYS보다 오래되면 100영업일 한도를 넘는 요청을 보내지 않고 처음부터 받는다
    from datetime import date, timedelta

    from kis_prices import STALE_DAYS, _update_one

    path = tmp_path / "005930.csv"
    old_day = (date.today() - timedelta(days=STALE_DAYS + 10)).strftime("%Y%m%d")
    df([("20160104", "100"), (old_day, "101")]).to_csv(path, index=False)
    full = df([("20160104", "100"), (old_day, "101"), (date.today().strftime("%Y%m%d"), "110")])

    def recent(last):
        raise AssertionError("오래된 파일에 최근 구간을 요청하면 안 된다")

    stats = []
    got = _update_one(path, recent, lambda: full, ("stck_bsop_date", "stck_clpr"), "kr", stats)
    assert stats == ["refetched"] and got is full


def test_bar_before_close_is_dropped():
    # 장중(12-02 15:00 KST, 마감 15:30 전)에 받은 그날 봉은 저장하지 않는다. 마감 뒤에 받으면 남는다
    from datetime import datetime, timedelta, timezone
    got = df([("20261201", "100"), ("20261202", "101")])
    kst = timezone(timedelta(hours=9))
    during = drop_unfinished(got, "kr", "stck_bsop_date", now=datetime(2026, 12, 2, 15, 0, tzinfo=kst))
    after = drop_unfinished(got, "kr", "stck_bsop_date", now=datetime(2026, 12, 2, 15, 31, tzinfo=kst))
    assert list(during["stck_bsop_date"]) == ["20261201"]
    assert list(after["stck_bsop_date"]) == ["20261201", "20261202"]


def test_kr_universe_keeps_stock_name(tmp_path, monkeypatch):
    (tmp_path / "company_info.csv").write_text(
        "corp_code,corp_name,stock_name,stock_code,corp_cls,induty_code\n"
        "00164779,에스케이하이닉스(주),SK하이닉스,000660,Y,2612\n"
        "00000001,케이비제1호기업인수목적(주),KB제1호스팩,400001,K,66199\n"
        "00000002,비상장회사(주),비상장회사,,E,1\n", encoding="utf-8")
    monkeypatch.setattr(kis_prices, "raw_dir", lambda market, source: tmp_path)
    u = kis_prices.kr_universe()
    assert list(u.columns) == ["stock_code", "corp_code", "corp_name", "stock_name", "market", "induty_code"]
    assert u.to_dict("records") == [{"stock_code": "000660", "corp_code": "00164779", "corp_name": "에스케이하이닉스(주)",
                                     "stock_name": "SK하이닉스", "market": "KOSPI", "induty_code": "2612"}]
