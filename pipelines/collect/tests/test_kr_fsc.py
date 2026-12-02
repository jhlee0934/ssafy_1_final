from datetime import date

import pandas as pd
import pytest

from kr_fsc import fetch_day, is_complete


def write_month(path, days):
    pd.DataFrame({"basDt": days, "srtnCd": ["005930"] * len(days)}).to_csv(path, index=False, compression="gzip")


def test_month_missing_last_trading_day_is_refetched(tmp_path):
    # 11/28에 받으면 공개 전인 11/28·11/30이 빠진 채 저장된다
    path = tmp_path / "202611.csv.gz"
    write_month(path, ["20261126", "20261127"])
    assert not is_complete(path, ["20261126", "20261127", "20261130"])


def test_month_with_last_trading_day_is_complete(tmp_path):
    path = tmp_path / "202611.csv.gz"
    write_month(path, ["20261127", "20261130"])
    assert is_complete(path, ["20261127", "20261130"])


def test_missing_file_is_not_complete(tmp_path):
    assert not is_complete(tmp_path / "none.csv.gz", ["20261130"])


class FakeSession:
    """요청한 numOfRows보다 적게 잘라 주는 서버."""

    def __init__(self, total, per_page):
        self.total, self.per_page = total, per_page

    def get(self, url, params, timeout):
        start = (params["pageNo"] - 1) * self.per_page
        n = max(0, min(self.per_page, self.total - start))
        body = {"totalCount": self.total, "items": {"item": [{"basDt": "20261127"}] * n} if n else ""}
        return type("R", (), {"json": lambda _: {"response": {"header": {"resultCode": "00"}, "body": body}}})()


def test_pages_until_total_even_when_server_caps_rows():
    assert len(fetch_day(FakeSession(total=2800, per_page=1000), "k", "20261127")) == 2800


def test_holiday_returns_empty():
    assert fetch_day(FakeSession(total=0, per_page=1000), "k", "20261128") == []


def test_short_response_raises():
    class Short(FakeSession):
        def get(self, url, params, timeout):
            r = super().get(url, params, timeout)
            if params["pageNo"] > 1:  # 둘째 쪽부터 빈 응답
                return type("R", (), {"json": lambda _: {"response": {"header": {"resultCode": "00"},
                                                                     "body": {"totalCount": 2800, "items": ""}}}})()
            return r
    with pytest.raises(RuntimeError):
        fetch_day(Short(total=2800, per_page=1000), "k", "20261127")


def test_trading_days_fails_past_calendar_end(tmp_path, monkeypatch):
    import kr_fsc

    cal = tmp_path / "calendar_kr.csv"
    # 범위 끝(6-30)이 휴장일이라 마지막 행은 6-29다. 6-30까지는 정상이고 그 뒤에 실패한다
    cal.write_text("market,date\nkr,2027-06-28\nkr,2027-06-29\n", encoding="utf-8")
    monkeypatch.setattr(kr_fsc, "CALENDAR", cal)
    monkeypatch.setattr(kr_fsc, "CALENDAR_END", date(2027, 6, 30))
    assert kr_fsc.trading_days("202706", today=date(2027, 6, 30)) == {"202706": ["20270628", "20270629"]}
    with pytest.raises(RuntimeError, match="make_calendar"):
        kr_fsc.trading_days("202706", today=date(2027, 7, 1))
    # END만 늘리고 CSV를 다시 만들지 않으면 실패한다
    monkeypatch.setattr(kr_fsc, "CALENDAR_END", date(2027, 7, 31))
    with pytest.raises(RuntimeError, match="다시 돌려야"):
        kr_fsc.trading_days("202706", today=date(2027, 6, 30))
