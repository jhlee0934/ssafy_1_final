import gzip
import json
from datetime import date, datetime, timezone

import pytest
import replay
from kis_ws import TickRecorder
from replay import delays, read_ticks, restamp


def tick(ts, price=1.0):
    return {"market": "kr", "currency": "KRW", "symbol": "005930", "ts": ts, "price": price,
            "volume": 1, "prev_close": 1.0, "replay": False}


def test_delays_scaled_and_clamped():
    ts = ["2026-12-09T00:00:00Z", "2026-12-09T00:00:10Z", "2026-12-09T00:00:05Z", "2026-12-09T00:00:25Z"]
    assert delays([tick(t) for t in ts], speed=10) == [0, 1.0, 0, 2.0]


def test_restamp_marks_replay_without_mutating():
    t = tick("2026-12-09T00:00:00Z")
    out = restamp(t, datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc))
    assert out["ts"] == "2026-12-09T12:00:00Z" and out["replay"] is True and t["replay"] is False


def test_read_ticks_roundtrip_with_recorder(tmp_path):
    r = TickRecorder(tmp_path)
    r.write(tick("2026-12-09T00:00:00Z"), date(2026, 12, 9))
    r.close()
    assert read_ticks(tmp_path / "kr" / "20261209.jsonl.gz") == [tick("2026-12-09T00:00:00Z")]


def test_read_ticks_truncated_tail(tmp_path):
    p = tmp_path / "t.jsonl.gz"
    with gzip.open(p, "wt", encoding="utf-8") as f:
        for i in range(2000):
            f.write(json.dumps(tick(f"2026-12-09T00:00:{i % 60:02d}Z", price=i)) + "\n")
    p.write_bytes(p.read_bytes()[:-20])
    got = read_ticks(p)
    assert 0 < len(got) < 2000 and got[0]["price"] == 0


def test_main_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "tick_path", lambda m, d: tmp_path / "none.jsonl.gz")
    with pytest.raises(SystemExit, match="none.jsonl.gz"):
        replay.main(["--date", "2026-12-09"])
