import gzip
import json
from datetime import date

from kis_ws import TickRecorder, control_reply, diff_subs, parse_ticks, rejected_symbol, subscribe_msg

DAY = date(2026, 12, 9)


def frame(*records):
    """H0STCNT0 데이터 프레임. 한 건 46필드, 쓰지 않는 필드는 0."""
    body = []
    for code, hhmmss, price, sign, diff, vol in records:
        f = ["0"] * 46
        f[0], f[1], f[2], f[3], f[4], f[12] = code, hhmmss, price, sign, diff, vol
        body += f
    return f"0|H0STCNT0|{len(records):03d}|" + "^".join(body)


def test_parse_ticks_two_records():
    ticks = parse_ticks(frame(("005930", "093354", "71900", "2", "500", "10"),
                              ("000660", "093355", "180000", "5", "-2000", "3")), DAY)
    assert ticks[0] == {"market": "kr", "currency": "KRW", "symbol": "005930", "ts": "2026-12-09T00:33:54Z",
                        "price": 71900.0, "volume": 10, "prev_close": 71400.0, "replay": False}
    assert ticks[1]["prev_close"] == 182000.0  # 하락: price + |diff|


def test_parse_ticks_unsigned_diff_uses_sign_field():
    assert parse_ticks(frame(("005930", "093354", "71900", "5", "500", "1")), DAY)[0]["prev_close"] == 72400.0


def test_parse_ticks_malformed_returns_empty():
    assert parse_ticks("0|H0STCNT0|002|005930^093354^71900", DAY) == []
    assert parse_ticks(frame(("005930", "093354", "abc", "2", "1", "1")), DAY) == []


def test_control_reply_pingpong():
    raw = '{"header":{"tr_id":"PINGPONG","datetime":"20261209093000"}}'
    assert control_reply(raw) == raw
    assert control_reply(frame(("005930", "093354", "1", "3", "0", "1"))) is None


def test_rejected_symbol_from_ack():
    ok = '{"header":{"tr_id":"H0STCNT0","tr_key":"005930"},"body":{"rt_cd":"0","msg1":"SUBSCRIBE SUCCESS"}}'
    over = ('{"header":{"tr_id":"H0STCNT0","tr_key":"000660"},'
            '"body":{"rt_cd":"1","msg_cd":"OPSP0008","msg1":"MAX SUBSCRIBE OVER"}}')
    assert rejected_symbol(ok) is None and rejected_symbol(over) == "000660"


def test_subscribe_msg_shape():
    m = json.loads(subscribe_msg("KEY", "005930", on=False))
    assert m["header"]["tr_type"] == "2"
    assert m["body"]["input"] == {"tr_id": "H0STCNT0", "tr_key": "005930"}


def test_diff_subs():
    assert diff_subs({"A", "B"}, ["C", "A"]) == (["C"], ["B"])


def test_recorder_appends_across_reopen(tmp_path):
    t = {"market": "kr", "symbol": "005930", "price": 1.0}
    r = TickRecorder(tmp_path)
    r.write(t, DAY)
    r.close()
    r = TickRecorder(tmp_path)
    r.write({**t, "price": 2.0}, DAY)
    r.close()
    with gzip.open(tmp_path / "kr" / "20261209.jsonl.gz", "rt", encoding="utf-8") as f:
        assert [json.loads(x)["price"] for x in f] == [1.0, 2.0]


def test_recorder_repairs_truncated_file_before_append(tmp_path):
    # 녹화 중 강제 종료로 꼬리가 잘린 파일에 그대로 이어 붙이면 리플레이가 하루치를 거의 못 읽는다
    p = tmp_path / "kr" / "20261209.jsonl.gz"
    p.parent.mkdir(parents=True)
    with gzip.open(p, "wt", encoding="utf-8") as f:
        for i in range(2000):
            f.write(json.dumps({"market": "kr", "symbol": "005930", "price": float(i)}) + "\n")
    p.write_bytes(p.read_bytes()[:-20])
    r = TickRecorder(tmp_path)
    r.write({"market": "kr", "symbol": "005930", "price": -1.0}, DAY)
    r.close()
    with gzip.open(p, "rt", encoding="utf-8") as f:
        prices = [json.loads(x)["price"] for x in f]
    assert prices[0] == 0.0 and prices[-1] == -1.0 and len(prices) > 1


def test_ws_detects_half_open_connection_with_protocol_ping():
    # 조용히 죽은 TCP에서 recv가 타임아웃만 되풀이하지 않도록 프로토콜 ping으로 끊김을 드러낸다
    from kis_ws import WS_OPTS
    assert WS_OPTS["ping_interval"] and WS_OPTS["ping_timeout"]
    assert WS_OPTS["ping_interval"] + WS_OPTS["ping_timeout"] <= 60
