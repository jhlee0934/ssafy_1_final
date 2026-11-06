"""KIS 일봉 백필: 국내 보통주, 미국 시장 ETF, 미국 보통주.

사용법:
    python kis_prices.py kr        # 코스피·코스닥 보통주 (DART company_info 기준, 스팩 제외)
    python kis_prices.py us_etf    # 미국 시장·업황 ETF
    python kis_prices.py us        # 미국 보통주 (자산 규모 큰 순서)
    python kis_prices.py all

종목별 CSV로 저장하고, 이미 받은 종목은 건너뛴다(중단 후 다시 실행하면 이어받기).
수정주가 기준. 2016-01-01부터.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta

import pandas as pd

import kis
from common import log, raw_dir, write_meta

START = date(2016, 1, 1)
WORKERS = 8  # 응답 지연(~0.9초)을 겹치기 위한 동시 요청 수. 총 속도는 kis.RL(초당 10회)이 제한
US_ETF = {  # symbol: (KIS 거래소, 설명)
    "SPY": ("AMS", "S&P 500"), "QQQ": ("NAS", "나스닥 100"), "IWM": ("AMS", "러셀 2000"),
    "SOXX": ("NAS", "반도체(SOX 대체)"), "SMH": ("NAS", "반도체"), "XLK": ("AMS", "기술"),
    "XLF": ("AMS", "금융"), "XLE": ("AMS", "에너지"), "XLV": ("AMS", "헬스케어"),
    "TLT": ("NAS", "미 장기국채"), "GLD": ("AMS", "금"), "EWY": ("AMS", "한국 MSCI"),
}
KIS_EXCD = {"NASDAQ": "NAS", "NYSE": "NYS", "NYSE American": "AMS", "NYSE Arca": "AMS"}


# ---------------------------------------------------------------- 국내
def kr_universe() -> pd.DataFrame:
    info = pd.read_csv(raw_dir("kr", "dart") / "company_info.csv", dtype=str)
    u = info[info["corp_cls"].isin(["Y", "K"])].copy()
    spac = u["corp_name"].str.contains("스팩|기업인수목적", na=False)
    u = u[~spac]
    u["market"] = u["corp_cls"].map({"Y": "KOSPI", "K": "KOSDAQ"})
    return u[["stock_code", "corp_code", "corp_name", "market", "induty_code"]]


def kr_one(code: str) -> pd.DataFrame:
    rows, end, empty = [], date.today(), 0
    while end >= START and empty < 2:
        start = max(START, end - timedelta(days=140))  # 140일 ≈ 영업일 100일 이하
        got = kis.kr_daily(code, f"{start:%Y%m%d}", f"{end:%Y%m%d}")
        empty = 0 if got else empty + 1
        rows += got
        end = start - timedelta(days=1)
    df = pd.DataFrame(rows).drop_duplicates("stck_bsop_date") if rows else pd.DataFrame()
    return df.sort_values("stck_bsop_date") if not df.empty else df


def kr() -> None:
    out = raw_dir("kr", "kis_daily")
    uni = kr_universe()
    uni.to_csv(out / "_universe.csv", index=False)
    todo = [(c, out / f"{c}.csv", lambda c=c: kr_one(c))
            for c in uni["stock_code"] if not (out / f"{c}.csv").exists()]
    log(f"국내 일봉: 대상 {len(uni)}종목, 남은 {len(todo)}종목")
    fails = run_parallel("국내 일봉", todo, every=100)
    _meta("kr", out, len(uni), fails)


def run_parallel(label: str, jobs: list, every: int, workers: int = WORKERS) -> list[str]:
    """jobs: (이름, 저장 경로, 받기 함수). 전체 호출 속도는 kis.RL이 제한한다."""
    kis.token()  # 스레드 시작 전에 토큰을 한 번 확보
    fails, done = [], 0
    def work(job):
        name, path, fn = job
        fn().to_csv(path, index=False)
        return name
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, j): j[0] for j in jobs}
        for f in as_completed(futs):
            done += 1
            try:
                f.result()
            except Exception as e:
                fails.append(futs[f])
                log(f"  {futs[f]} 실패: {e}")
            if done % every == 0 or done == len(jobs):
                log(f"{label} {done}/{len(jobs)} (실패 {len(fails)})")
    return fails


# ---------------------------------------------------------------- 미국
def us_one(symbol: str, excd: str) -> pd.DataFrame:
    rows, bymd = [], ""
    while True:
        got = kis.us_daily(symbol, excd, bymd)
        if not got:
            break
        rows += got
        oldest = min(x["xymd"] for x in got)
        if len(got) < 100 or oldest <= f"{START:%Y%m%d}":
            break
        bymd = (datetime.strptime(oldest, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")
    df = pd.DataFrame(rows).drop_duplicates("xymd") if rows else pd.DataFrame()
    if not df.empty:
        df = df[df["xymd"] >= f"{START:%Y%m%d}"].sort_values("xymd")
    return df


def us_etf() -> None:
    out = raw_dir("us", "kis_etf_daily")
    jobs = [(s, out / f"{s}.csv", lambda s=s, e=e: us_one(s, e)) for s, (e, _) in US_ETF.items()]
    run_parallel("ETF", jobs, every=4)
    write_meta("us", "kis_etf_daily", {"source": "KIS 해외주식 기간별시세", "symbols": US_ETF})


def us_universe() -> pd.DataFrame:
    """자산 규모 큰 순으로 정렬 (시가총액 대용 — 시세 없이 순서를 정하기 위함)."""
    uni = pd.read_csv(raw_dir("us", "symbols") / "universe.csv", dtype=str)
    uni = uni[uni["exchange"].isin(KIS_EXCD)].copy()
    facts = pd.read_csv(raw_dir("us", "sec") / "facts_major.csv.gz", dtype={"cik": str},
                        usecols=["cik", "concept", "end", "val"])
    assets = (facts[facts["concept"] == "Assets"].sort_values("end").groupby("cik")["val"].last())
    uni["assets"] = uni["cik"].map(assets)
    uni["excd"] = uni["exchange"].map(KIS_EXCD)
    return uni.sort_values("assets", ascending=False, na_position="last")


def us() -> None:
    out = raw_dir("us", "kis_daily")
    uni = us_universe()
    uni.to_csv(out / "_universe.csv", index=False)
    safe = lambda s: s.replace("/", "_").replace(".", "_")
    # KIS 심볼 표기: 클래스주는 '/' 사용 (예: BRK/B). 제출 순서 = 자산 규모 순
    todo = [(s, out / f"{safe(s)}.csv", lambda s=s, e=e: us_one(s.replace(".", "/"), e))
            for s, e in zip(uni["symbol"], uni["excd"]) if not (out / f"{safe(s)}.csv").exists()]
    log(f"미국 일봉: 대상 {len(uni)}종목, 남은 {len(todo)}종목 (자산 규모 순)")
    fails = run_parallel("미국 일봉", todo, every=200)
    _meta("us", out, len(uni), fails)


def _meta(market: str, out, n: int, fails: list[str]) -> None:
    files = [p for p in out.glob("*.csv") if not p.name.startswith("_")]
    empty = [p.stem for p in files if p.stat().st_size < 10]
    write_meta(market, out.name, {"source": "KIS 기간별시세(수정주가)", "start": str(START),
                                  "universe": n, "files": len(files), "empty": len(empty),
                                  "failed": fails[:200], "failed_count": len(fails)})
    log(f"{market} 완료: 파일 {len(files)}개, 빈 파일 {len(empty)}개, 실패 {len(fails)}개")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("kr", "all"):
        kr()
    if what in ("us_etf", "all"):
        us_etf()
    if what in ("us", "all"):
        us()
