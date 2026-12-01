"""KIS 현재가 스냅샷: 종목별 상장주식수·시가총액·PER·PBR·EPS·BPS 현재값.

사용법:
    python kis_quotes.py kr     # 국내 보통주 (kis_daily/_universe.csv)
    python kis_quotes.py us     # 미국 보통주 (kis_daily/_universe.csv)
    python kis_quotes.py all

현재값만 주는 API라 과거 주식수는 국내는 kr_fsc.py(공공데이터포털), 미국은 us_sec.py의 dei 값을 쓴다.
이 스냅샷은 그 값이 없거나 오래된 종목(미국 클래스주 등)을 메우고 최신 주식수를 맞춰 보는 데 쓴다.
출력: data/raw/{kr,us}/kis_quote/quote_YYYYMMDD.csv (같은 날 다시 돌리면 덮어쓴다)
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd

import kis
from common import log, raw_dir, write_meta
from kis_prices import WORKERS

# 원천 필드 이름 그대로 남긴다(raw 층). 국내 hts_avls는 억원 단위
FIELDS = {
    "kr": ["stck_prpr", "lstn_stcn", "hts_avls", "per", "pbr", "eps", "bps"],
    "us": ["last", "shar", "tomv", "perx", "pbrx", "epsx", "bpsx", "curr"],
}


def _targets(market: str) -> list[tuple[str, callable]]:
    # 일봉과 같은 대상을 쓰려고 kis_prices.py가 남긴 유니버스를 읽는다(미국은 거래소 코드 excd 포함)
    uni = pd.read_csv(raw_dir(market, "kis_daily") / "_universe.csv", dtype=str, keep_default_na=False)
    if market == "kr":
        return [(c, lambda c=c: kis.kr_quote(c)) for c in uni["stock_code"]]
    # KIS 미국 클래스주 표기는 BRK/B
    return [(s, lambda s=s, e=e: kis.us_quote(s.replace(".", "/"), e)) for s, e in zip(uni["symbol"], uni["excd"])]


def _fetch(jobs, workers: int) -> tuple[list[dict], list[str]]:
    rows, fails = [], []
    def one(job):
        sym, fn = job
        try:
            return sym, fn(), None
        except Exception as e:  # 한 종목 실패로 전체를 멈추지 않는다
            return sym, None, str(e)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, (sym, out, err) in enumerate(ex.map(one, jobs), 1):
            if err:
                fails.append(sym)
            else:
                rows.append(out | {"symbol": sym})
            if i % 500 == 0:
                log(f"  {i}/{len(jobs)} (실패 {len(fails)})")
    return rows, fails


def snapshot(market: str) -> None:
    kis.token()  # 스레드 시작 전에 토큰을 한 번 확보
    jobs = _targets(market)
    log(f"{market} 현재가 스냅샷: {len(jobs)}종목")
    rows, fails = _fetch(jobs, WORKERS)
    if fails:  # 한도 초과로 떨어진 종목은 천천히 한 번 더
        log(f"{market} 재시도 {len(fails)}종목")
        again = dict(jobs)
        more, fails = _fetch([(s, again[s]) for s in fails], 2)
        rows += more
    out = raw_dir(market, "kis_quote")
    day = f"{datetime.now():%Y%m%d}"
    df = pd.DataFrame(rows).reindex(columns=["symbol", *FIELDS[market]])
    df.to_csv(out / f"quote_{day}.csv", index=False)
    # 없는 종목·거래정지 종목은 오류 대신 0이나 빈 값이 온다
    shares = pd.to_numeric(df[FIELDS[market][1]], errors="coerce").fillna(0)
    empty = df.loc[shares == 0, "symbol"].tolist()
    write_meta(market, "kis_quote", {"source": "KIS 현재가 시세", "last_file": f"quote_{day}.csv",
                                     "rows": len(df), "no_shares": empty[:200], "no_shares_count": len(empty),
                                     "failed": fails[:200], "failed_count": len(fails)})
    log(f"{market} 스냅샷 끝: {len(df)}행, 주식수 없음 {len(empty)}, 실패 {len(fails)}")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what not in ("kr", "us", "all"):
        sys.exit("대상은 kr, us, all 중에서 고릅니다")
    for m in ("kr", "us"):
        if what in (m, "all"):
            snapshot(m)
