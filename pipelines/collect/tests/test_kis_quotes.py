from datetime import datetime, timezone

import pytest

import kis_quotes


def _utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_session_day_is_last_closed_session():
    # 한국 12/01 10:20에 찍은 미국 현재가는 미국 11/30 종가다(파일 이름의 12/01이 아니다)
    assert kis_quotes.session_day("us", _utc("2026-12-01T01:20:00")) == "2026-11-30"
    # 국내 12/01 장 마감(06:30Z) 뒤면 그날 종가
    assert kis_quotes.session_day("kr", _utc("2026-12-01T07:00:00")) == "2026-12-01"


def test_session_day_refuses_during_session():
    # 장중 현재가는 종가가 아니라 어느 날 종가와 짝지어도 기준점이 어긋난다
    with pytest.raises(kis_quotes.MarketOpen):
        kis_quotes.session_day("kr", _utc("2026-12-01T01:10:00"))


def test_session_day_stops_after_calendar_end():
    # 달력 끝 뒤에는 장중 검사가 안 되고 거래일이 달력 마지막 날로 굳는다(MR !48 리뷰)
    with pytest.raises(SystemExit, match="make_calendar"):
        kis_quotes.session_day("kr", _utc("2099-01-02T07:00:00"))


def test_all_skips_market_in_session_and_continues(monkeypatch):
    # 한국 장중(미국은 마감 뒤)에 all로 돌리면 국내만 건너뛰고 미국은 받는다. 건너뛴 시장이 있으면 실패로 끝난다
    done = []

    def fake(market):
        if market == "kr":
            raise kis_quotes.MarketOpen("kr 장중")
        done.append(market)

    monkeypatch.setattr(kis_quotes, "snapshot", fake)
    with pytest.raises(SystemExit) as e:
        kis_quotes.main("all")
    assert done == ["us"] and e.value.code


def test_other_exit_is_not_reported_as_session(monkeypatch):
    # 장중이 아닌 종료(달력 끝 등)는 다른 시장으로 넘어가지 않고 그 메시지로 멈춘다
    def fake(market):
        raise SystemExit("달력 끝")

    monkeypatch.setattr(kis_quotes, "snapshot", fake)
    with pytest.raises(SystemExit, match="달력 끝"):
        kis_quotes.main("all")
