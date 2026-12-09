import json
from datetime import date, datetime

import pytest
from streamlib import KST, Sender, iso_utc, previous_trading_day, tick_path, trading_window


def test_sender_key_and_utf8_json(producer):
    p = producer
    Sender(p).send("disclosure.new", {"market": "kr", "symbol": "005930", "title": "유상증자결정"})
    topic, key, value = p.sent[0]
    assert topic == "disclosure.new" and key == b"kr:005930"
    assert json.loads(value.decode("utf-8"))["title"] == "유상증자결정"


def test_iso_utc_from_kst():
    assert iso_utc(datetime(2026, 12, 9, 9, 33, 54, tzinfo=KST)) == "2026-12-09T00:33:54Z"


def test_tick_path():
    assert tick_path("kr", date(2026, 12, 9)).parts[-3:] == ("tick", "kr", "20261209.jsonl.gz")


def test_trading_window_weekday_and_holiday():
    o, c = trading_window("kr", date(2026, 12, 8))
    assert (iso_utc(o), iso_utc(c)) == ("2026-12-08T00:00:00Z", "2026-12-08T06:30:00Z")
    assert trading_window("kr", date(2026, 12, 6)) is None  # 일요일


def test_trading_window_after_calendar_end_raises():
    with pytest.raises(ValueError):
        trading_window("kr", date(2099, 1, 2))


def test_previous_trading_day_skips_weekend():
    assert previous_trading_day("kr", date(2026, 12, 7)) == date(2026, 12, 4)  # 월 → 금
