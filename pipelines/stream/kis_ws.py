"""KIS WebSocket 국내 실시간 체결가 → Kafka `price.tick`, data/tick/kr/ 녹화 (명세서 2.6).

접속키 발급과 국내 실시간 체결가(H0STCNT0) 구독·해제만 한다. 주문·잔고·체결통보 TR은 부르지 않는다.

사용법:
    python kis_ws.py          # 상시 실행. 장 시간 앞뒤 10분에만 접속한다
    python kis_ws.py --list   # 서비스 DB에서 구독할 종목만 찍고 끝낸다
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import signal
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from streamlib import KST, Sender, env, heartbeat, iso_utc, read_tick_file, tick_path, trading_window

import kis  # noqa: E402  (streamlib가 pipelines/collect를 경로에 넣는다)
from common import log  # noqa: E402

MARKET = "kr"
TR_ID = "H0STCNT0"
# KIS는 한 세션의 실시간 등록을 41건으로 안내한다. 거절을 피하려 하나 남긴다(명세서 7장)
MAX_SUBS = 40
REFRESH_SEC = 300
WS_URL = {False: "ws://ops.koreainvestment.com:21000", True: "ws://ops.koreainvestment.com:31000"}
# 장 시작 직전에 붙어 첫 체결을 놓치지 않고, 마감 직후 늦게 오는 체결까지 받는다
MARGIN = timedelta(minutes=10)
# 절전·NAT 만료로 TCP가 조용히 죽으면 recv는 끝없이 타임아웃만 난다. 프로토콜 ping의 응답이 없으면 끊어 재접속하게 한다.
# 앱 수준 PINGPONG은 구독이 없을 때 45초 넘게 오지 않아(2026-12-08 실측) 수신 공백으로는 판단하지 않는다. KIS는 ping에 응답한다
WS_OPTS = {"ping_interval": 20, "ping_timeout": 20}

# H0STCNT0 응답 필드 순서(KIS 국내주식 실시간체결가)
F_CODE, F_TIME, F_PRICE, F_SIGN, F_DIFF, F_VOL = 0, 1, 2, 3, 4, 12
# 전일 대비 부호: 1 상한, 2 상승, 3 보합, 4 하한, 5 하락
DOWN = {"4", "5"}


def parse_ticks(raw: str, trade_day: date) -> list[dict]:
    """데이터 프레임 `0|H0STCNT0|<건수>|필드^필드^...` → price.tick 값 목록. 깨진 프레임은 버린다."""
    parts = raw.split("|", 3)
    if len(parts) != 4 or parts[0] != "0" or parts[1] != TR_ID:
        return []
    try:
        n = int(parts[2])
        fields = parts[3].split("^")
        # 한 프레임에 여러 체결이 이어 붙는다. 응답 필드 수가 바뀌어도 맞게 건수로 나눠 한 건의 길이를 정한다
        if n <= 0 or len(fields) % n or len(fields) // n <= F_VOL:
            raise ValueError(f"필드 {len(fields)}개를 {n}건으로 나눌 수 없다")
        size = len(fields) // n
        ticks = []
        for i in range(n):
            f = fields[i * size:(i + 1) * size]
            price = float(f[F_PRICE])
            # 전일 대비 값의 부호 표기에 기대지 않고 부호 필드로 방향을 정한다
            diff = abs(float(f[F_DIFF])) * (-1 if f[F_SIGN] in DOWN else 1)
            # ts는 받은 시각이 아니라 체결 시각이다. Flink가 이벤트 시각으로 쓴다(명세서 2.6)
            traded = datetime.combine(trade_day, datetime.strptime(f[F_TIME], "%H%M%S").time(), KST)
            ticks.append({"market": MARKET, "currency": "KRW", "symbol": f[F_CODE], "ts": iso_utc(traded),
                          "price": price, "volume": int(f[F_VOL]), "prev_close": price - diff, "replay": False})
        return ticks
    except (ValueError, IndexError) as e:
        log(f"체결 프레임을 버린다: {e}")
        return []


def _json(raw: str) -> dict | None:
    if not raw.startswith("{"):
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def control_reply(raw: str) -> str | None:
    # KIS는 앱 수준 PINGPONG으로 연결을 확인한다. 받은 그대로 돌려보내지 않으면 끊는다
    j = _json(raw)
    return raw if j and j.get("header", {}).get("tr_id") == "PINGPONG" else None


def rejected_symbol(raw: str) -> str | None:
    j = _json(raw)
    if not j or j.get("header", {}).get("tr_id") != TR_ID:
        return None
    body = j.get("body") or {}
    if body.get("rt_cd", "0") == "0":
        return None
    log(f"구독 거절 {j['header'].get('tr_key')}: {body.get('msg_cd')} {body.get('msg1')}")
    return j["header"].get("tr_key")


def subscribe_msg(approval_key: str, symbol: str, on: bool) -> str:
    return json.dumps({
        "header": {"approval_key": approval_key, "custtype": "P", "tr_type": "1" if on else "2",
                   "content-type": "utf-8"},
        "body": {"input": {"tr_id": TR_ID, "tr_key": symbol}},
    })


def diff_subs(current: set[str], want: list[str]) -> tuple[list[str], list[str]]:
    return [s for s in want if s not in current], sorted(current - set(want))


# 명세서 2.6: 보유·관심 국내 종목을 보유자 수 순으로. 급변 알림은 보유자에게만 가므로(4.5) 보유가 먼저다.
# 사람 수는 COUNT(DISTINCT user_id)로 센다: 한 사람이 포트폴리오를 여럿 가져도 한 번만 센다.
# active=false 종목은 서비스가 더 다루지 않아 급변 기준(예측 변동성)이 없고 상장폐지면 체결도 없다. 40개 자리만 차지하므로 뺀다
WANTED_SQL = """
WITH h AS (
    SELECT h.instrument_id AS iid, COUNT(DISTINCT p.user_id) AS n
    FROM portfolio_holding h JOIN portfolio_portfolio p ON p.id = h.portfolio_id
    WHERE h.instrument_id IS NOT NULL
    GROUP BY h.instrument_id
), w AS (
    SELECT instrument_id AS iid, COUNT(DISTINCT user_id) AS n FROM watchlist GROUP BY instrument_id
)
SELECT i.symbol
FROM batch_instrument i LEFT JOIN h ON h.iid = i.id LEFT JOIN w ON w.iid = i.id
WHERE i.market = %s AND i.active AND (h.iid IS NOT NULL OR w.iid IS NOT NULL)
ORDER BY COALESCE(h.n, 0) DESC, COALESCE(w.n, 0) DESC, i.symbol
LIMIT %s
"""


def wanted_symbols(conn, limit: int = MAX_SUBS) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(WANTED_SQL, (MARKET, limit))
        return [r[0] for r in cur.fetchall()]


def load_wanted() -> list[str]:
    import psycopg

    e = env()
    with psycopg.connect(host=e["POSTGRES_HOST"], port=e.get("POSTGRES_PORT", "5432"), dbname=e["POSTGRES_DB"],
                         user=e["POSTGRES_USER"], password=e["POSTGRES_PASSWORD"], connect_timeout=10) as conn:
        return wanted_symbols(conn)


class TickRecorder:
    """price.tick 값을 하루 한 파일(jsonl.gz)에 이어 붙인다. 다시 켜도 같은 날 파일에 이어 쓴다."""

    FLUSH_SEC = 5

    def __init__(self, root: Path | None = None):
        self.root = root
        self.day: date | None = None
        self.f = None
        self.flushed = 0.0

    def write(self, tick: dict, day: date) -> None:
        if day != self.day:
            self.close()
            path = tick_path(tick["market"], day, self.root)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                _repair(path)
            # "a"로 열면 gzip 멤버가 하나 더 붙는다. gzip.open은 여러 멤버를 이어서 읽는다
            self.f = gzip.open(path, "at", encoding="utf-8")
            self.day = day
        self.f.write(json.dumps(tick, ensure_ascii=False) + "\n")
        # gzip flush는 압축을 끊어 효율이 떨어지므로 몇 초에 한 번만 한다. 죽어도 그 전까지는 읽힌다
        now = time.monotonic()
        if now - self.flushed >= self.FLUSH_SEC:
            self.f.flush()
            self.flushed = now

    def close(self) -> None:
        if self.f is not None:
            self.f.close()
        self.f, self.day = None, None


def _repair(path: Path) -> None:
    # 강제 종료로 꼬리가 잘린 멤버 뒤에 새 멤버를 이어 붙이면 읽는 쪽이 두 멤버를 하나의 deflate 흐름으로 풀다 깨져
    # 이어 쓴 부분까지 못 읽는다. 이어 쓰기 전에 살릴 수 있는 줄만으로 파일을 다시 쓴다
    ticks, complete = read_tick_file(path)
    if complete:
        return
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        f.writelines(json.dumps(t, ensure_ascii=False) + "\n" for t in ticks)
    os.replace(tmp, path)
    log(f"{path.name}: 잘린 녹화 파일을 {len(ticks)}줄로 다시 썼다")


async def run_session(until: datetime, trade_day: date, sender: Sender, recorder: TickRecorder) -> None:
    """한 번 접속해 until까지 받는다. 끊기면 예외가 나가고 main이 다시 접속한다."""
    import websockets

    key = kis.approval_key()
    current: set[str] = set()
    async with websockets.connect(WS_URL[kis.PAPER], **WS_OPTS) as ws:

        async def sync() -> None:
            try:
                want = load_wanted()
            except Exception as e:  # DB를 못 읽으면 지금 구독을 그대로 둔다
                log(f"구독 목록을 읽지 못해 그대로 둔다: {type(e).__name__} {e}")
                return
            add, remove = diff_subs(current, want)
            # 한도 안에 머물도록 빼는 것을 먼저 보낸다
            for s in remove:
                await ws.send(subscribe_msg(key, s, on=False))
                current.discard(s)
            for s in add:
                await ws.send(subscribe_msg(key, s, on=True))
                current.add(s)
            if add or remove:
                log(f"구독 {len(current)}종목 (+{len(add)} -{len(remove)})")
            heartbeat("kis_ws")

        await sync()
        next_sync = time.monotonic() + REFRESH_SEC
        while datetime.now(timezone.utc) < until:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=30)
            except asyncio.TimeoutError:
                raw = None
            if raw:
                if raw[0] in "01":
                    for t in parse_ticks(raw, trade_day):
                        sender.send("price.tick", t)
                        recorder.write(t, trade_day)
                elif (reply := control_reply(raw)) is not None:
                    await ws.send(reply)
                elif (sym := rejected_symbol(raw)) is not None:
                    current.discard(sym)
            if time.monotonic() >= next_sync:
                await sync()
                next_sync = time.monotonic() + REFRESH_SEC


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--list", action="store_true", help="구독할 종목만 찍고 끝낸다")
    args = p.parse_args(argv)
    if args.list:
        print("\n".join(load_wanted()))
        return

    # 컨테이너의 PID 1이라 SIGTERM에 기본 동작이 없다. 무시되면 10초 뒤 SIGKILL로 죽어 finally(녹화 파일 닫기)가 돌지 않는다
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    sender, recorder, backoff = Sender(), TickRecorder(), 1
    try:
        while True:
            heartbeat("kis_ws")
            now = datetime.now(timezone.utc)
            today = now.astimezone(KST).date()
            win = trading_window(MARKET, today)
            if win is None or not (win[0] - MARGIN <= now < win[1] + MARGIN):
                recorder.close()
                sender.flush()
                time.sleep(300)
                continue
            try:
                asyncio.run(run_session(win[1] + MARGIN, today, sender, recorder))
                backoff = 1
            except Exception as e:  # 끊김·접속키 실패: 점점 길게 쉬고 다시 붙는다
                log(f"WebSocket 세션 종료: {type(e).__name__} {e}. {backoff}초 뒤 다시 접속")
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
    finally:
        recorder.close()
        sender.flush()


if __name__ == "__main__":
    main()
