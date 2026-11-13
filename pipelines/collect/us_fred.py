"""FRED(세인트루이스 연준): 미국 금리·변동성·환율·지수 일별 시계열.

키 없이 공개 CSV(fredgraph.csv)로 받는다. 운영 단계에서 대량·자동 호출이 필요하면
FRED API 키(무료)를 발급받아 공식 API로 옮긴다.

쓰이는 곳: 미국 현금 기대수익률(3개월물), 샤프 비율, 변동성 모델의 시장 피처(VIX·신용스프레드),
원/달러 환산 보조, 미국 시장 지수.
"""
from __future__ import annotations

import io

import pandas as pd

from common import log, raw_dir, session, write_meta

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
    s = session()
    out = raw_dir("us", "fred")
    summary = {}
    for sid, label in SERIES.items():
        r = s.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid, "cosd": start}, timeout=60)
        df = pd.read_csv(io.StringIO(r.text))
        df.columns = ["date", "value"]
        df["value"] = pd.to_numeric(df["value"], errors="coerce")  # 휴장일 '.' → NaN
        df = df.dropna()
        df.to_csv(out / f"{sid}.csv", index=False)
        summary[sid] = {"label": label, "rows": len(df), "first": df["date"].min(), "last": df["date"].max()}
        log(f"FRED {sid} ({label}): {len(df)}행 {df['date'].min()}~{df['date'].max()}")
    write_meta("us", "fred", {"source": "FRED fredgraph.csv", "series": summary})


if __name__ == "__main__":
    main()
