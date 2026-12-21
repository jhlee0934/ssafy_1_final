"""FRED(세인트루이스 연준): 미국 금리·변동성·환율·지수 일별 시계열.

공식 API(series/observations)로 받는다. 키는 .env의 FRED_API_KEY(무료 발급).
키 없는 공개 CSV(fredgraph.csv)는 2026-12-19부터 스크립트 호출에 403을 줘서 옮겼다.

쓰이는 곳: 미국 현금 기대수익률(3개월물), 샤프 비율, 변동성 모델의 시장 피처(VIX·신용스프레드),
원/달러 환산 보조, 미국 시장 지수.
"""
from __future__ import annotations

import sys

import pandas as pd

from common import get_with_key, load_env, log, raw_dir, session, write_meta

API = "https://api.stlouisfed.org/fred/series/observations"

SERIES = {
    "DFF": "연방기금 실효금리",
    "DGS3MO": "미 국채 3개월",
    "DGS2": "미 국채 2년",
    "DGS10": "미 국채 10년",
    "T10Y2Y": "10년-2년 금리차",
    "VIXCLS": "VIX",
    "BAMLH0A0HYM2": "하이일드 스프레드",
    "DEXKOUS": "원/달러 환율(연준 기준)",
    "SP500": "S&P 500 지수",
    "NASDAQCOM": "나스닥 종합지수",
}


def main(start: str = "2010-01-01") -> None:
    key = load_env().get("FRED_API_KEY")
    if not key:
        sys.exit("FRED_API_KEY가 .env에 없습니다.")
    s = session()
    out = raw_dir("us", "fred")
    summary = {}
    for sid, label in SERIES.items():
        params = {"series_id": sid, "api_key": key, "file_type": "json", "observation_start": start}
        r = get_with_key(s, API, params, key, timeout=60)
        # 오류 응답 본문(error_message)에는 키가 없다. 예외 메시지의 URL에는 키가 들어 있어 raise_for_status는 쓰지 않는다
        if r.status_code != 200:
            sys.exit(f"FRED {sid}: HTTP {r.status_code} {r.text[:200]}")
        df = pd.DataFrame(r.json()["observations"], columns=["date", "value"])
        df["value"] = pd.to_numeric(df["value"], errors="coerce")  # 휴장일 '.' → NaN
        df = df.dropna()
        # 빈 응답(계열 폐지·일시 장애)으로 지난 파일을 덮어쓰지 않는다
        if df.empty:
            sys.exit(f"FRED {sid}: 관측치 없음")
        df.to_csv(out / f"{sid}.csv", index=False)
        summary[sid] = {"label": label, "rows": len(df), "first": df["date"].min(), "last": df["date"].max()}
        log(f"FRED {sid} ({label}): {len(df)}행 {df['date'].min()}~{df['date'].max()}")
    write_meta("us", "fred", {"source": "FRED API series/observations", "series": summary})


if __name__ == "__main__":
    main()
