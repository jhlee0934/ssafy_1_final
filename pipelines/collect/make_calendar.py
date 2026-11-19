"""거래일 캘린더 calendar_{kr,us}.csv 만들기 (명세서 2.2).

사용법: python make_calendar.py

- 과거 거래일: 대표 종목 일봉 날짜(국내 005930, 미국 SPY). 2016년부터 매일 거래된 종목이다.
- 마지막 일봉 다음 날부터 END까지: 평일에서 아래 HOLIDAYS를 뺀다.
- 장 시간: 국내 09:00~15:30 KST, 미국 09:30~16:00 뉴욕 시각을 UTC로 바꾼다(서머타임은 zoneinfo가 반영).
  과거 거래일은 정규 장 시간으로 둔다. 예외 시간은 앞으로의 날짜만 SPECIAL에 적는다.
휴장일 표를 고치거나 일봉을 크게 다시 받은 뒤 다시 실행한다.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from common import RAW, log

END = date(2027, 6, 30)
OUT = Path(__file__).resolve().parent

MARKETS = {
    # market: (대표 일봉 파일, 날짜 열, 시간대, 정규 개장, 정규 폐장)
    "kr": (RAW / "kr" / "kis_daily" / "005930.csv", "stck_bsop_date", "Asia/Seoul", time(9, 0), time(15, 30)),
    "us": (RAW / "us" / "kis_etf_daily" / "SPY.csv", "xymd", "America/New_York", time(9, 30), time(16, 0)),
}

# 평일 휴장일. 미국은 NYSE 공지(2026~2028), 국내 2027년은 우주항공청 월력요항 기준이고 KRX 공지(매년 12월)가 나오면 맞춰 본다
HOLIDAYS = {
    "kr": {
        "2026-12-25": "성탄절", "2026-12-31": "연말 휴장",
        "2027-01-01": "신정", "2027-02-08": "설날", "2027-02-09": "설날 대체공휴일",
        "2027-03-01": "삼일절", "2027-05-05": "어린이날", "2027-05-13": "부처님오신날",
    },
    "us": {
        "2026-11-26": "Thanksgiving", "2026-12-25": "Christmas",
        "2027-01-01": "New Year's Day", "2027-01-18": "Martin Luther King Jr. Day",
        "2027-02-15": "Washington's Birthday", "2027-03-26": "Good Friday",
        "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth (observed)",
    },
}

# 정규 시간이 아닌 날: 날짜 → (개장, 폐장) 현지 시각
SPECIAL = {
    "kr": {
        "2026-11-19": (time(10, 0), time(16, 30)),  # 수능일: 개장·폐장 1시간씩 늦춤
        "2027-01-04": (time(10, 0), time(15, 30)),  # 새해 첫 거래일 개장식
    },
    "us": {
        "2026-11-27": (time(9, 30), time(13, 0)),  # 추수감사절 다음 날 조기 폐장
        "2026-12-24": (time(9, 30), time(13, 0)),  # 성탄 전날 조기 폐장
    },
}


def utc(d: date, t: time, tz: str) -> str:
    return datetime.combine(d, t, ZoneInfo(tz)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(market: str) -> list[tuple[str, str, str, str]]:
    path, col, tz, open_t, close_t = MARKETS[market]
    past = sorted(pd.read_csv(path, dtype=str, usecols=[col])[col].map(lambda s: date(int(s[:4]), int(s[4:6]), int(s[6:]))))
    days = list(past)
    d = past[-1] + timedelta(days=1)
    while d <= END:
        if d.weekday() < 5 and d.isoformat() not in HOLIDAYS[market]:
            days.append(d)
        d += timedelta(days=1)
    rows = []
    for d in days:
        o, c = SPECIAL[market].get(d.isoformat(), (open_t, close_t))
        rows.append((market, d.isoformat(), utc(d, o, tz), utc(d, c, tz)))
    log(f"{market}: 일봉 거래일 {len(past)}일(~{past[-1]}) + 이후 {len(days) - len(past)}일(~{END})")
    return rows


def main() -> None:
    for market in MARKETS:
        with open(OUT / f"calendar_{market}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["market", "date", "open_utc", "close_utc"])
            w.writerows(build(market))


if __name__ == "__main__":
    main()
