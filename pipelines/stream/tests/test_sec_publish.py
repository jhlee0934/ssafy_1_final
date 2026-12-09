from datetime import datetime, timedelta, timezone

import pytest

from sec_publish import publish_once, to_message
from streamlib import Sender

NOW = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
# batch_disclosure의 filed_at은 뉴욕 0시를 UTC로 바꾼 값이다(load_service_db.MARKET_TZ)
FILED = datetime(2026, 12, 8, 5, 0, tzinfo=timezone.utc)


def row(id_, symbol="AAPL", filed_at=FILED, event_type=None, form="8-K"):
    return (id_, "us", symbol, f"0000320193-26-{id_:06d}", form, f"{form} 2.02,9.01", event_type, filed_at,
            f"https://www.sec.gov/Archives/edgar/data/320193/000032019326{id_:06d}/a.htm")


def test_to_message_matches_disclosure_new_shape():
    assert to_message(row(7, event_type="dilution")) == {
        "market": "us", "symbol": "AAPL", "source_id": "0000320193-26-000007", "form": "8-K",
        "title": "8-K 2.02,9.01", "event_type": "dilution", "filed_at": "2026-12-08T05:00:00Z",
        "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000007/a.htm"}


def test_first_run_saves_watermark_without_sending(tmp_path, producer):
    state = tmp_path / "sec_last_id.txt"
    n = publish_once(Sender(producer), rows_after=lambda last: [], max_id=lambda: 120, state_path=state, now=NOW)
    assert n == 0 and producer.sent == [] and state.read_text() == "120"


def test_sends_rows_after_watermark_and_advances(tmp_path, producer):
    state = tmp_path / "sec_last_id.txt"
    state.write_text("120")
    asked = []

    def rows_after(last):
        asked.append(last)
        return [row(121), row(122, symbol="BRK.B")]

    n = publish_once(Sender(producer), rows_after=rows_after, max_id=lambda: 10**6, state_path=state, now=NOW)
    assert asked == [120] and n == 2 and state.read_text() == "122"
    assert [k for _, k, _ in producer.sent] == [b"us:AAPL", b"us:BRK.B"]
    assert {t for t, _, _ in producer.sent} == {"disclosure.new"}


def test_old_rows_of_new_instrument_are_skipped_but_counted(tmp_path, producer):
    # 새로 편입된 종목은 load_service_db가 과거 공시 전체를 넣는다. 그 행까지 알림으로 보내지 않는다
    state = tmp_path / "sec_last_id.txt"
    state.write_text("10")
    rows = [row(11, filed_at=FILED - timedelta(days=400)), row(12)]
    n = publish_once(Sender(producer), rows_after=lambda last: rows, max_id=lambda: 10**6, state_path=state, now=NOW)
    assert n == 1 and state.read_text() == "12"


def test_structured_note_forms_are_skipped_but_watermark_advances(tmp_path, producer):
    # 424B2·424B3·FWP는 은행 구조화 채권·상품 공시라 JPM 같은 종목에서 하루 수십 건씩 나온다(MR 71 리뷰)
    state = tmp_path / "sec_last_id.txt"
    state.write_text("10")
    rows = [row(11, form="424B2"), row(12, form="8-K"), row(13, form="FWP"), row(14, form="424B3")]
    n = publish_once(Sender(producer), rows_after=lambda last: rows, max_id=lambda: 10**6, state_path=state, now=NOW)
    assert n == 1 and [k for _, k, _ in producer.sent] == [b"us:AAPL"] and state.read_text() == "14"


def test_noise_only_day_advances_watermark_and_keeps_event_rows(tmp_path, producer):
    # 구조화 채권 공시만 나온 날도 기준 id는 오른다. 이벤트가 붙은 행은 양식과 관계없이 보낸다
    state = tmp_path / "sec_last_id.txt"
    state.write_text("10")
    n = publish_once(Sender(producer), rows_after=lambda last: [row(11, form="424B2"), row(12, form="424B3")],
                     max_id=lambda: 10**6, state_path=state, now=NOW)
    assert n == 0 and producer.sent == [] and state.read_text() == "12"
    n = publish_once(Sender(producer), rows_after=lambda last: [row(13, form="424B3", event_type="dilution")],
                     max_id=lambda: 10**6, state_path=state, now=NOW)
    assert n == 1 and state.read_text() == "13"


def test_no_new_rows_keeps_watermark(tmp_path, producer):
    state = tmp_path / "sec_last_id.txt"
    state.write_text("50")
    assert publish_once(Sender(producer), rows_after=lambda last: [], max_id=lambda: 10**6, state_path=state, now=NOW) == 0
    assert state.read_text() == "50"


def test_recreated_db_reseeds_instead_of_waiting_forever(tmp_path, producer):
    # pgdata를 지우고 다시 적재하면 id가 1부터 붙는다. 예전 기준 id가 남아 있으면 그 값을 넘을 때까지 아무것도 못 보낸다
    state = tmp_path / "sec_last_id.txt"
    state.write_text("5995236")
    n = publish_once(Sender(producer), rows_after=lambda last: [row(10)], max_id=lambda: 900, state_path=state, now=NOW)
    assert n == 0 and producer.sent == [] and state.read_text() == "900"


def test_kafka_failure_fails_task_and_keeps_watermark(tmp_path, producer):
    producer.flush = lambda timeout=10: 1
    state = tmp_path / "sec_last_id.txt"
    state.write_text("120")
    with pytest.raises(SystemExit):
        publish_once(Sender(producer), rows_after=lambda last: [row(121)], max_id=lambda: 10**6, state_path=state, now=NOW)
    assert state.read_text() == "120"
