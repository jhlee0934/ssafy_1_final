"""녹화한 틱 파일 하나를 원래 간격의 1/배속으로 `price.tick`에 다시 보낸다 (명세서 2.6).

장이 닫힌 시간에 실시간 경로(Flink 알림, 알림 API)를 시연·확인하는 데 쓴다. ts는 지금 시각으로 바꾸고 replay: true를 넣는다.

사용법:
    python replay.py --date 2026-12-09 [--speed 10]
    (호스트에서는 기본값 127.0.0.1:9094로 붙는다)
"""
from __future__ import annotations

import argparse
import time
from datetime import date, datetime, timezone
from pathlib import Path

from streamlib import Sender, iso_utc, read_tick_file, tick_path

from common import log  # noqa: E402  (streamlib가 pipelines/collect를 경로에 넣는다)

MARKET = "kr"


def read_ticks(path: Path) -> list[dict]:
    ticks, complete = read_tick_file(path)
    # 녹화 중 프로세스가 죽으면 gzip 꼬리가 잘린다. 그 앞까지는 flush된 온전한 틱이라 살려 쓴다
    if not complete:
        log(f"{path.name}: 파일 끝이 잘려 {len(ticks)}줄까지만 읽었다")
    return ticks


def _ts(tick: dict) -> datetime:
    return datetime.fromisoformat(tick["ts"].replace("Z", "+00:00"))


def delays(ticks: list[dict], speed: float) -> list[float]:
    out: list[float] = [0]
    for prev, cur in zip(ticks, ticks[1:]):
        # 같은 초의 체결이 받은 순서로 기록돼 시각이 거꾸로 갈 수 있다. 그때는 쉬지 않는다
        out.append(max(0.0, (_ts(cur) - _ts(prev)).total_seconds()) / speed)
    return out


def restamp(tick: dict, now: datetime) -> dict:
    return {**tick, "ts": iso_utc(now), "replay": True}


def _speed(v: str) -> float:
    x = float(v)
    if x <= 0:
        raise argparse.ArgumentTypeError("--speed는 0보다 커야 한다")
    return x


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--date", type=date.fromisoformat, required=True, help="녹화한 거래일 YYYY-MM-DD")
    p.add_argument("--speed", type=_speed, default=10, help="배속(기본 10)")
    args = p.parse_args(argv)

    path = tick_path(MARKET, args.date)
    if not path.exists():
        raise SystemExit(f"녹화 파일이 없다: {path}")
    ticks = read_ticks(path)
    log(f"{path.name}: {len(ticks)}틱을 {args.speed}배속으로 보낸다")
    sender = Sender()
    for tick, delay in zip(ticks, delays(ticks, args.speed)):
        if delay:
            time.sleep(delay)
        sender.send("price.tick", restamp(tick, datetime.now(timezone.utc)))
    left = sender.flush()
    log(f"리플레이 끝: {len(ticks) - left}틱 보냄" + (f", {left}틱 전송 실패" if left else ""))
    if left:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
