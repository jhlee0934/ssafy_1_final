"""한국은행 ECOS: 금리·환율·주가지수 일별 시계열.

쓰이는 곳: 현금·예금 기대수익률(기준금리·CD91), 샤프 비율, 원화 환산(원/달러),
시장 지수(KOSPI·KOSDAQ — KRX OPEN API 승인 전 대체 출처).
"""
from __future__ import annotations

import sys
from datetime import date

import pandas as pd

from common import get_with_key, load_env, log, raw_dir, session, write_meta

SERIES = {
    # name: (통계표코드, 주기, 항목코드)
    "base_rate": ("722Y001", "D", "0101000"),   # 한국은행 기준금리
    "cd91": ("817Y002", "D", "010502000"),      # CD(91일)
    "ktb3y": ("817Y002", "D", "010200000"),     # 국고채(3년)
    "ktb10y": ("817Y002", "D", "010210000"),    # 국고채(10년)
    "usdkrw": ("731Y001", "D", "0000001"),      # 원/달러 매매기준율
    "kospi": ("802Y001", "D", "0001000"),       # KOSPI 지수
    "kosdaq": ("802Y001", "D", "0089000"),      # KOSDAQ 지수
}


def fetch(key: str, stat: str, cycle: str, item: str, start: str, end: str) -> pd.DataFrame:
    s = session()
    rows, step, i = [], 10000, 1
    while True:
        url = (f"https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/"
               f"{i}/{i + step - 1}/{stat}/{cycle}/{start}/{end}/{item}")
        j = get_with_key(s, url, None, key, timeout=30).json()
        if "StatisticSearch" not in j:
            raise RuntimeError(j.get("RESULT", j))
        block = j["StatisticSearch"]
        rows += block["row"]
        if i + step - 1 >= block["list_total_count"]:
            break
        i += step
    df = pd.DataFrame(rows)
    out = pd.DataFrame({
        "date": pd.to_datetime(df["TIME"], format="%Y%m%d").dt.date,
        "value": pd.to_numeric(df["DATA_VALUE"], errors="coerce"),
    })
    out.attrs["name"] = df["ITEM_NAME1"].iloc[0]
    out.attrs["unit"] = df["UNIT_NAME"].iloc[0]
    return out


def main(start: str = "20100101") -> None:
    key = load_env().get("ECOS_API_KEY")
    if not key:
        sys.exit("ECOS_API_KEY가 .env에 없습니다.")
    end = date.today().strftime("%Y%m%d")
    out_dir = raw_dir("kr", "ecos")
    summary = {}
    for name, (stat, cycle, item) in SERIES.items():
        try:
            df = fetch(key, stat, cycle, item, start, end)
        except Exception as e:  # 한 계열 실패가 전체를 막지 않게
            log(f"ECOS {name} 실패: {e}")
            summary[name] = {"error": str(e)}
            continue
        df.to_csv(out_dir / f"{name}.csv", index=False)
        summary[name] = {"label": df.attrs["name"], "unit": df.attrs["unit"], "rows": len(df),
                         "first": str(df["date"].min()), "last": str(df["date"].max())}
        log(f"ECOS {name}: {df.attrs['name']} {len(df)}행 {df['date'].min()}~{df['date'].max()}")
    write_meta("kr", "ecos", {"source": "한국은행 ECOS OpenAPI", "series": summary})


if __name__ == "__main__":
    main(*sys.argv[1:])
