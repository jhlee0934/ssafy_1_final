"""Flink 알림 잡의 판정 로직(명세서 2.6). alert_job.py가 종목 상태를 넘겨 부른다.

PyFlink를 가져오지 않아 호스트에서 테스트한다. Flink 이미지의 Python은 3.10이라 3.11 이상 문법·API를 쓰지 않는다.
"""
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# 명세서 0·2.6: 급변은 당일 등락률 절대값이 일일 예측 변동성의 2.5배 이상
SURGE_MULTIPLE = 2.5
WINDOW_MS = 300_000
TRADING_DAYS = 252
# 명세서 2.6 6번: '오늘'은 시장 날짜로 나눈다
MARKET_TZ = {"kr": "Asia/Seoul", "us": "America/New_York"}

TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def ts_ms(ts: str) -> int:
    # Python 3.10의 fromisoformat은 끝의 Z를 읽지 못한다
    return int(datetime.strptime(ts, TS_FORMAT).replace(tzinfo=timezone.utc).timestamp() * 1000)


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime(TS_FORMAT)


def key_of(msg: dict) -> str:
    # 명세서 2.6: 모든 토픽의 키는 "{market}:{symbol}"
    return f"{msg['market']}:{msg['symbol']}"


def _positive(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x > 0 else None


def _valid(msg, ids: tuple[str, ...]) -> bool:
    # 식별 필드가 문자열이 아니면 상태 맵 키·시장 조회에서 예외가 나 잡이 재시작을 되풀이한다
    return isinstance(msg, dict) and all(isinstance(msg.get(k), str) and msg[k] for k in ids)


def parse_tick(raw: str) -> dict | None:
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not _valid(msg, ("market", "symbol", "ts")) or msg["market"] not in MARKET_TZ:
        return None
    msg["price"] = _positive(msg.get("price"))
    if msg["price"] is None:
        return None
    try:
        ts_ms(msg["ts"])
    except (TypeError, ValueError):
        return None
    msg["prev_close"] = _positive(msg.get("prev_close"))
    msg.setdefault("currency", None)
    msg["replay"] = msg.get("replay") is True
    return msg


def parse_control(msg: dict | None, kind: str) -> dict | None:
    """제어 소스가 JSON을 행으로 읽어 넘긴 dict. 값 없는 레코드·형식이 틀린 값은 None으로 온다."""
    ids = ("market", "symbol", "user_key") if kind == "stop" else ("market", "symbol")
    if not _valid(msg, ids):
        return None
    return {**msg, "kind": kind}


@dataclass
class SymbolState:
    market: str | None = None
    symbol: str | None = None
    currency: str | None = None
    sigma_daily: float | None = None
    stops: dict[str, float] = field(default_factory=dict)
    day: str | None = None
    sent: set[str] = field(default_factory=set)
    bucket_start: int | None = None
    first: float | None = None
    last: float | None = None
    prev_close: float | None = None
    sum_r5_sq: float = 0.0
    closed_end: int = 0


def on_control(s: SymbolState, msg: dict) -> None:
    if msg["kind"] == "ref":
        sigma_ann = _positive(msg.get("sigma_ann"))
        s.sigma_daily = sigma_ann / math.sqrt(TRADING_DAYS) if sigma_ann else None
        return
    stop_price = _positive(msg.get("stop_price"))
    if stop_price is None:
        # 명세서 2.6: 해제는 stop_price null
        s.stops.pop(msg["user_key"], None)
    else:
        s.stops[msg["user_key"]] = stop_price


def _day_return(price: float, prev_close: float | None) -> float | None:
    return price / prev_close - 1 if prev_close else None


def close_bucket(s: SymbolState, end_ms: int) -> dict | None:
    # 이미 다음 틱이 닫은 구간의 타이머가 뒤늦게 돌면 아무것도 하지 않는다
    if s.bucket_start is None or s.bucket_start + WINDOW_MS != end_ms:
        return None
    s.sum_r5_sq += math.log(s.last / s.first) ** 2
    s.bucket_start, s.first, s.closed_end = None, None, end_ms
    return {"market": s.market, "symbol": s.symbol, "ts": iso(end_ms), "price": s.last,
            "day_return": _day_return(s.last, s.prev_close), "rv_intraday": math.sqrt(s.sum_r5_sq)}


def on_tick(s: SymbolState, tick: dict) -> tuple[list[dict], list[dict], int | None]:
    s.market, s.symbol, s.currency = tick["market"], tick["symbol"], tick.get("currency")
    s.prev_close = tick.get("prev_close")
    price, ms = tick["price"], ts_ms(tick["ts"])
    b = ms - ms % WINDOW_MS
    stats, timer = [], None

    if s.bucket_start is not None and b > s.bucket_start:
        stats.append(close_bucket(s, s.bucket_start + WINDOW_MS))

    day = datetime.fromtimestamp(ms / 1000, tz=ZoneInfo(MARKET_TZ[s.market])).strftime("%Y-%m-%d")
    # 늦게 온 전날 틱으로 날짜를 되돌리지 않는다
    if s.day is None or day > s.day:
        s.day, s.sent, s.sum_r5_sq = day, set(), 0.0
        s.bucket_start = s.first = None

    if s.bucket_start is None:
        # 이미 닫은 구간에 늦게 온 틱은 구간을 다시 열지 않는다(알림 판정은 한다)
        if b >= s.closed_end:
            s.bucket_start, s.first, s.last = b, price, price
            timer = b + WINDOW_MS
    elif b == s.bucket_start:
        s.last = price

    return _alerts(s, tick, price), stats, timer


def _alerts(s: SymbolState, tick: dict, price: float) -> list[dict]:
    r = _day_return(price, s.prev_close)
    multiple = abs(r) / s.sigma_daily if r is not None and s.sigma_daily else None
    replay = tick.get("replay") is True
    # 명세서 2.6: 리플레이는 ts를 지금으로 바꾸므로, 따로 세지 않으면 장 시작 전 시연이 그날 실제 알림을 막는다
    tag = ":replay" if replay else ""
    base = {"market": s.market, "currency": s.currency, "symbol": s.symbol, "ts": tick["ts"], "price": price,
            "day_return": r, "sigma_daily": s.sigma_daily, "multiple": multiple,
            "rv_intraday": math.sqrt(s.sum_r5_sq), "replay": replay}
    out = []
    # 명세서 2.6 7번: sigma_daily가 없으면 급변을 판단하지 않는다
    if multiple is not None and multiple >= SURGE_MULTIPLE:
        direction = "up" if r > 0 else "down"
        if f"surge:{direction}{tag}" not in s.sent:
            s.sent.add(f"surge:{direction}{tag}")
            out.append({**base, "alert_id": f"surge:{s.market}:{s.symbol}:{s.day}:{direction}{tag}",
                        "type": "surge", "user_key": None, "stop_price": None})
    for user_key, stop_price in sorted(s.stops.items()):
        if price <= stop_price and f"stoploss:{user_key}{tag}" not in s.sent:
            s.sent.add(f"stoploss:{user_key}{tag}")
            out.append({**base, "alert_id": f"stoploss:{s.market}:{s.symbol}:{s.day}:{user_key}{tag}",
                        "type": "stoploss", "user_key": user_key, "stop_price": stop_price})
    return out
