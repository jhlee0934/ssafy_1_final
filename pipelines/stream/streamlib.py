"""실시간 프로듀서 공용: 환경값, Kafka 전송, 시각 문자열, 녹화 경로, 거래일 창, heartbeat (명세서 2.6).

프로듀서는 pipelines/collect를 sys.path에 넣고 common·kis·kr_dart를 그대로 가져온다(토큰·DART 호출·희석성 판별을
다시 짜지 않는다). 그래서 이 폴더에는 common.py를 두지 않는다: 이름이 겹치면 수집 쪽 common이 가려진다.
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import sys
import tempfile
import zlib
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

COLLECT = Path(__file__).resolve().parents[1] / "collect"
if str(COLLECT) not in sys.path:
    sys.path.insert(0, str(COLLECT))

from common import DATA, load_env, log  # noqa: E402

KST = ZoneInfo("Asia/Seoul")


def env() -> dict[str, str]:
    # 컨테이너는 env_file·environment로, 호스트는 루트 .env로 받는다. 같은 키면 프로세스 환경이 이긴다
    return {**load_env(), **os.environ}


def key_of(msg: dict) -> str:
    # 명세서 2.6: 모든 토픽의 키는 "{market}:{symbol}"
    return f"{msg['market']}:{msg['symbol']}"


def iso_utc(dt: datetime) -> str:
    # 명세서 1장: 시각은 UTC로 저장한다
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Sender:
    """Kafka 전송. producer를 넘기면 그것을 쓴다(테스트)."""

    def __init__(self, producer=None):
        if producer is None:
            from confluent_kafka import Producer

            producer = Producer({"bootstrap.servers": env().get("KAFKA_BOOTSTRAP", "127.0.0.1:9094")})
        self.producer = producer

    def send(self, topic: str, msg: dict) -> None:
        key = key_of(msg).encode("utf-8")
        value = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        while True:
            try:
                self.producer.produce(topic, key=key, value=value, on_delivery=_delivery)
                break
            except BufferError:
                # 로컬 전송 큐가 찼다. 브로커로 나간 만큼 비워지길 기다렸다 다시 넣는다
                self.producer.poll(1)
        self.producer.poll(0)

    def flush(self, timeout: float = 10) -> int:
        return self.producer.flush(timeout)


def _delivery(err, msg) -> None:
    if err is not None:
        log(f"Kafka 전송 실패 {msg.topic()}: {err}")


def tick_path(market: str, day: date, root: Path | None = None) -> Path:
    # 명세서 2.6: 녹화 파일. 날짜는 그 시장의 거래일(현지 날짜)
    return (root or DATA / "tick") / market / f"{day:%Y%m%d}.jsonl.gz"


def read_tick_file(path: Path) -> tuple[list[dict], bool]:
    """녹화 파일의 틱과 끝까지 온전히 읽었는지. 녹화 중 강제 종료로 gzip 꼬리가 잘리면 그 앞까지만 돌려준다."""
    ticks: list[dict] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                ticks.append(json.loads(line))
    except (EOFError, gzip.BadGzipFile, zlib.error, json.JSONDecodeError):
        return ticks, False
    return ticks, True


@lru_cache(maxsize=None)
def _calendar(market: str) -> dict[date, tuple[datetime, datetime]]:
    with open(COLLECT / f"calendar_{market}.csv", encoding="utf-8") as f:
        return {
            date.fromisoformat(r["date"]): (
                datetime.fromisoformat(r["open_utc"].replace("Z", "+00:00")),
                datetime.fromisoformat(r["close_utc"].replace("Z", "+00:00")),
            )
            for r in csv.DictReader(f)
        }


def trading_window(market: str, day: date) -> tuple[datetime, datetime] | None:
    cal = _calendar(market)
    # 캘린더가 끝난 뒤를 휴장일로 보면 프로듀서가 오류 없이 매일 쉰다. 실패해야 make_calendar.py로 늘릴 때인 줄 안다
    # (DAG의 is_trading_day와 같은 이유)
    if day > max(cal):
        raise ValueError(f"calendar_{market}.csv가 {max(cal)}에서 끝난다. make_calendar.py로 기간을 늘린다")
    return cal.get(day)


def previous_trading_day(market: str, day: date) -> date:
    return max(d for d in _calendar(market) if d < day)


def write_state(path: Path, text: str) -> None:
    # 쓰는 도중에 컨테이너가 죽어 파일이 잘리면 dart_seen은 본 공시를 다시 보내고 sec 기준 id는 읽다가 실패한다.
    # 같은 폴더의 임시 파일에 다 쓴 뒤 바꿔 넣는다
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def heartbeat(name: str) -> None:
    # Compose healthcheck가 이 파일의 수정 시각을 본다(상시 프로듀서가 멈춰 있는지)
    (Path(tempfile.gettempdir()) / f"{name}.alive").touch()
