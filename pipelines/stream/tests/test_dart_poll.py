from datetime import date

import kr_dart
from dart_poll import poll_once, prune, select_new, to_message
from streamlib import Sender


def item(no, nm="주요사항보고서(유상증자결정)", cls="Y", code="005930", dt="20261208"):
    return {"rcept_no": no, "report_nm": nm, "corp_cls": cls, "stock_code": code, "rcept_dt": dt}


def test_to_message_matches_batch_values():
    assert to_message(item("20261208000123", nm="[기재정정]주요사항보고서(유상증자결정)")) == {
        "market": "kr", "symbol": "005930", "source_id": "20261208000123",
        "form": "주요사항보고서", "title": "[기재정정]주요사항보고서(유상증자결정)",
        "event_type": None,  # 정정은 이벤트로 세지 않는다
        "filed_at": "2026-12-07T15:00:00Z",
        "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261208000123"}
    assert to_message(item("1"))["event_type"] == "dilution"
    assert to_message(item("2", cls="N")) is None and to_message(item("3", code=" ")) is None


def test_select_new_dedups_and_skips_seen():
    got = select_new([item("A1"), item("A1"), item("B2"), item("C3", cls="E")], seen={"B2"})
    assert [m["source_id"] for m in got] == ["A1"]


def test_prune_keeps_recent():
    assert prune({"20261130000001", "20261201000001"}, date(2026, 12, 8)) == {"20261201000001"}


def test_poll_first_run_seeds_without_sending(tmp_path, producer):
    p = producer
    seen = tmp_path / "seen.txt"
    n = poll_once(Sender(p), date(2026, 12, 8), fetch=lambda b, e: [item("20261208000001")], seen_path=seen)
    assert n == 0 and p.sent == [] and "20261208000001" in seen.read_text()
    n = poll_once(Sender(p), date(2026, 12, 8),
                  fetch=lambda b, e: [item("20261208000001"), item("20261208000002")], seen_path=seen)
    assert n == 1 and p.sent[0][1] == b"kr:005930"


def test_poll_queries_from_previous_trading_day(tmp_path, producer):
    asked = []
    poll_once(Sender(producer), date(2026, 12, 7), fetch=lambda b, e: asked.append((b, e)) or [],
              seen_path=tmp_path / "s.txt")
    assert asked == [(date(2026, 12, 4), date(2026, 12, 7))]


def test_poll_survives_dart_error(tmp_path, producer):
    def boom(b, e):
        raise kr_dart.DartError("020")
    assert poll_once(Sender(producer), date(2026, 12, 8), fetch=boom, seen_path=tmp_path / "s.txt") == 0
