import math

import pytest

from alert_logic import SymbolState, close_bucket, iso, on_control, on_tick, parse_control, parse_tick, ts_ms


def tick(price, ts="2026-12-09T01:00:00Z", prev_close=100.0, replay=False):
    return {"market": "kr", "currency": "KRW", "symbol": "005930", "ts": ts, "price": price,
            "volume": 1, "prev_close": prev_close, "replay": replay}


def state(sigma_daily=None):
    return SymbolState(sigma_daily=sigma_daily)


def stop_msg(price, user_key="u1"):
    return {"kind": "stop", "market": "kr", "symbol": "005930", "user_key": user_key, "stop_price": price}


def test_ts_ms_parses_z_suffix():
    assert ts_ms("2026-12-09T00:06:35Z") == 1796774795000
    assert iso(1796774795000) == "2026-12-09T00:06:35Z"


def test_parse_tick_rejects_bad_input():
    assert parse_tick("not json") is None
    assert parse_tick('{"market":"kr","symbol":"005930","ts":"2026-12-09T00:00:00Z"}') is None
    assert parse_tick('{"market":"kr","symbol":"005930","ts":"2026-12-09T00:00:00Z","price":0}') is None
    t = parse_tick('{"market":"kr","currency":"KRW","symbol":"005930","ts":"2026-12-09T00:00:00Z",'
                   '"price":100,"prev_close":0}')
    assert t["prev_close"] is None


def test_surge_once_per_direction_per_day():
    s = state(sigma_daily=0.02)
    a, _, _ = on_tick(s, tick(105.0))
    assert [x["type"] for x in a] == ["surge"]
    assert a[0]["alert_id"] == "surge:kr:005930:2026-12-09:up"
    assert a[0]["multiple"] == pytest.approx(2.5) and a[0]["user_key"] is None and a[0]["stop_price"] is None
    assert on_tick(s, tick(106.0, ts="2026-12-09T01:00:10Z"))[0] == []
    a, _, _ = on_tick(s, tick(94.0, ts="2026-12-09T01:00:20Z"))
    assert a[0]["alert_id"].endswith(":down")
    assert on_tick(s, tick(104.9, ts="2026-12-09T01:00:30Z"))[0] == []


def test_alert_has_every_spec_field():
    a, _, _ = on_tick(state(sigma_daily=0.02), tick(105.0))
    assert set(a[0]) == {"alert_id", "type", "market", "currency", "symbol", "user_key", "ts", "price",
                         "day_return", "sigma_daily", "multiple", "rv_intraday", "stop_price", "replay"}


def test_day_rollover_resets_sent_and_rv():
    # 2026-12-09T15:00:00Z = KST 12-10 00:00
    s = state(sigma_daily=0.02)
    on_tick(s, tick(105.0))
    s.sum_r5_sq = 0.01
    a, _, _ = on_tick(s, tick(105.0, ts="2026-12-09T15:00:00Z"))
    assert a[0]["alert_id"] == "surge:kr:005930:2026-12-10:up"
    assert a[0]["rv_intraday"] == 0.0


def test_no_sigma_no_surge():
    assert on_tick(state(sigma_daily=None), tick(150.0))[0] == []


def test_bad_sigma_disables_surge_only():
    s = state()
    for bad in (0, -0.1, float("nan"), None):
        on_control(s, {"kind": "ref", "market": "kr", "symbol": "005930", "sigma_ann": bad})
        assert s.sigma_daily is None
    on_control(s, stop_msg(90.0))
    a, _, _ = on_tick(s, tick(80.0))
    assert [x["type"] for x in a] == ["stoploss"]
    assert a[0]["sigma_daily"] is None and a[0]["multiple"] is None


def test_ref_sets_sigma_daily():
    s = state()
    on_control(s, {"kind": "ref", "market": "kr", "symbol": "005930", "sigma_ann": 0.02 * math.sqrt(252)})
    assert s.sigma_daily == pytest.approx(0.02)


def test_missing_prev_close_still_checks_stoploss():
    s = state(sigma_daily=0.02)
    s.stops["u1"] = 90.0
    a, _, _ = on_tick(s, tick(80.0, prev_close=None))
    assert [x["type"] for x in a] == ["stoploss"] and a[0]["day_return"] is None


def test_stoploss_release_and_reset_rules():
    s = state()
    on_control(s, stop_msg(90.0))
    on_control(s, stop_msg(None))
    assert on_tick(s, tick(80.0))[0] == []
    on_control(s, stop_msg(90.0))
    a, _, _ = on_tick(s, tick(85.0, ts="2026-12-09T01:00:10Z"))
    assert a[0]["alert_id"] == "stoploss:kr:005930:2026-12-09:u1" and a[0]["stop_price"] == 90.0
    on_control(s, stop_msg(95.0))
    assert on_tick(s, tick(84.0, ts="2026-12-09T01:00:20Z"))[0] == []


def test_alert_id_is_deterministic_across_restart():
    a1 = on_tick(state(sigma_daily=0.02), tick(105.0))[0][0]
    a2 = on_tick(state(sigma_daily=0.02), tick(107.0, ts="2026-12-09T03:00:00Z"))[0][0]
    assert a1["alert_id"] == a2["alert_id"]


def test_bucket_closes_on_next_bucket_tick():
    s = state()
    _, st, timer = on_tick(s, tick(100.0, ts="2026-12-09T01:00:00Z"))
    assert st == [] and timer == ts_ms("2026-12-09T01:05:00Z")
    on_tick(s, tick(102.0, ts="2026-12-09T01:04:59Z"))
    _, st, timer = on_tick(s, tick(103.0, ts="2026-12-09T01:05:00Z"))
    assert st[0]["ts"] == "2026-12-09T01:05:00Z" and st[0]["price"] == 102.0
    assert st[0]["rv_intraday"] == pytest.approx(abs(math.log(1.02)))
    assert st[0]["day_return"] == pytest.approx(0.02) and timer == ts_ms("2026-12-09T01:10:00Z")
    assert set(st[0]) == {"market", "symbol", "ts", "price", "day_return", "rv_intraday"}


def test_timer_closes_bucket_and_accumulates():
    s = state()
    on_tick(s, tick(100.0, ts="2026-12-09T01:00:00Z"))
    on_tick(s, tick(101.0, ts="2026-12-09T01:01:00Z"))
    assert close_bucket(s, ts_ms("2026-12-09T01:05:00Z"))["rv_intraday"] == pytest.approx(math.log(1.01))
    on_tick(s, tick(101.0, ts="2026-12-09T01:06:00Z"))
    on_tick(s, tick(99.0, ts="2026-12-09T01:07:00Z"))
    st2 = close_bucket(s, ts_ms("2026-12-09T01:10:00Z"))
    assert st2["rv_intraday"] == pytest.approx(math.sqrt(math.log(1.01) ** 2 + math.log(99 / 101) ** 2))
    assert close_bucket(s, ts_ms("2026-12-09T01:10:00Z")) is None


def test_late_tick_skips_bucket_but_alerts():
    s = state(sigma_daily=0.02)
    on_tick(s, tick(100.0, ts="2026-12-09T01:06:00Z"))
    a, st, timer = on_tick(s, tick(106.0, ts="2026-12-09T01:04:00Z"))
    assert [x["type"] for x in a] == ["surge"] and st == [] and timer is None and s.last == 100.0


def test_late_tick_does_not_reopen_closed_bucket():
    s = state()
    on_tick(s, tick(100.0, ts="2026-12-09T01:06:00Z"))
    close_bucket(s, ts_ms("2026-12-09T01:10:00Z"))
    _, st, timer = on_tick(s, tick(90.0, ts="2026-12-09T01:09:00Z"))
    assert st == [] and timer is None and s.bucket_start is None


def test_parse_tick_rejects_non_string_ids():
    assert parse_tick('{"market":["kr"],"symbol":"005930","ts":"2026-12-09T00:00:00Z","price":1}') is None
    assert parse_tick('{"market":"kr","symbol":5930,"ts":"2026-12-09T00:00:00Z","price":1}') is None


def test_parse_control_rejects_tombstone_and_bad_types():
    # 제어 소스는 값 없는 레코드와 형식이 틀린 값을 None으로 넘긴다
    assert parse_control(None, "stop") is None
    assert parse_control({"market": "kr", "symbol": "005930", "user_key": ["u1"], "stop_price": 1.0}, "stop") is None
    assert parse_control({"market": "kr", "symbol": None, "sigma_ann": 0.3}, "ref") is None
    msg = parse_control({"market": "kr", "symbol": "005930", "user_key": "u1", "stop_price": None}, "stop")
    assert msg == {"market": "kr", "symbol": "005930", "user_key": "u1", "stop_price": None, "kind": "stop"}


def test_replay_and_live_alerts_do_not_block_each_other():
    # 장 시작 전 리플레이가 그날 실제 급변·손절선 알림 자리를 먼저 쓰면 안 된다
    s = state(sigma_daily=0.02)
    s.stops["u1"] = 90.0
    a, _, _ = on_tick(s, tick(80.0, replay=True))
    assert [x["alert_id"] for x in a] == ["surge:kr:005930:2026-12-09:down:replay",
                                          "stoploss:kr:005930:2026-12-09:u1:replay"]
    assert all(x["replay"] is True for x in a)
    a, _, _ = on_tick(s, tick(80.0, ts="2026-12-09T01:00:10Z"))
    assert [x["alert_id"] for x in a] == ["surge:kr:005930:2026-12-09:down",
                                          "stoploss:kr:005930:2026-12-09:u1"]
    assert all(x["replay"] is False for x in a)


def test_parse_tick_normalizes_replay_flag():
    raw = '{"market":"kr","symbol":"005930","ts":"2026-12-09T00:00:00Z","price":1%s}'
    assert parse_tick(raw % "")["replay"] is False
    assert parse_tick(raw % ',"replay":true')["replay"] is True
