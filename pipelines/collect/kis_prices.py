"""KIS 일봉 백필: 국내 보통주, 미국 시장 ETF, 미국 보통주.

사용법:
    python kis_prices.py kr        # 코스피·코스닥 보통주 (DART company_info 기준, 스팩 제외)
    python kis_prices.py us_etf    # 미국 시장·업황 ETF
    python kis_prices.py us        # 미국 보통주 (자산 규모 큰 순서)
    python kis_prices.py all
    python kis_prices.py retry     # 실패 종목만 천천히 재시도 (us 단계 끝에서도 자동 실행)

종목별 CSV로 저장하고, 이미 받은 종목은 건너뛴다(중단 후 다시 실행하면 이어받기).
실패 종목은 data/raw/{kr,us}/kis_daily/_failed.csv 에 기록된다.
수정주가 기준. 2016-01-01부터.
"""
from __future__ import annotations

import sys
import time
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


def kr_jobs(out, codes) -> list:
    return [(c, out / f"{c}.csv", lambda c=c: kr_one(c)) for c in codes if not (out / f"{c}.csv").exists()]


def kr() -> None:
    out = raw_dir("kr", "kis_daily")
    uni = kr_universe()
    uni.to_csv(out / "_universe.csv", index=False)
    todo = kr_jobs(out, uni["stock_code"])
    log(f"국내 일봉: 대상 {len(uni)}종목, 남은 {len(todo)}종목")
    fails = run_parallel("국내 일봉", todo, every=100, fail_file=out / FAILED)
    _meta("kr", out, len(uni), fails)


FAILED = "_failed.csv"  # 실패 종목 기록: symbol, reason, failed_at — retry 단계에서 다시 받는다


def _record_fail(fail_file, name: str, reason: str) -> None:
    new = not fail_file.exists()
    with open(fail_file, "a", encoding="utf-8", newline="") as fh:
        if new:
            fh.write("symbol,reason,failed_at\n")
        fh.write(f"{name},\"{reason.replace(chr(34), chr(39))}\",{datetime.now():%Y-%m-%d %H:%M:%S}\n")


def run_parallel(label: str, jobs: list, every: int, workers: int = WORKERS, fail_file=None) -> list[str]:
    """jobs: (이름, 저장 경로, 받기 함수). 전체 호출 속도는 kis.RL이 제한한다.
    실패한 종목은 fail_file(_failed.csv)에 바로 적어 두어 중간에 멈춰도 기록이 남는다."""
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
                if fail_file is not None:
                    _record_fail(fail_file, futs[f], str(e))
            if done % every == 0 or done == len(jobs):
                log(f"{label} {done}/{len(jobs)} (실패 {len(fails)})")
    return fails


def retry(market: str, rounds: int = 3) -> None:
    """실패 종목만 천천히 다시 받는다 (동시 요청 2개, 라운드 사이 1분 휴식).

    대상 = 유니버스 중 아직 파일이 없는 종목. _failed.csv에 적힌 종목과,
    기록 기능이 생기기 전 실패해 로그에만 남은 종목이 모두 여기에 포함된다.
    끝나면 _failed.csv에는 끝내 못 받은 종목만 남는다.
    """
    out = raw_dir(market, "kis_daily")
    uni_path = out / "_universe.csv"
    if not uni_path.exists():
        log(f"{market}: 유니버스 파일이 없어 재시도를 건너뜀")
        return
    uni = pd.read_csv(uni_path, dtype=str, keep_default_na=False)
    for r in range(1, rounds + 1):
        if market == "kr":
            jobs = kr_jobs(out, uni["stock_code"])
        else:
            jobs = us_jobs(out, uni)
        if not jobs:
            break
        log(f"{market} 재시도 {r}/{rounds}: {len(jobs)}종목 {[j[0] for j in jobs[:20]]}")
        (out / FAILED).unlink(missing_ok=True)  # 이번 라운드 결과로 새로 기록
        run_parallel(f"{market} 재시도", jobs, every=max(1, len(jobs) // 5), workers=2, fail_file=out / FAILED)
        time.sleep(60)
    left = kr_jobs(out, uni["stock_code"]) if market == "kr" else us_jobs(out, uni)
    if not left:
        (out / FAILED).unlink(missing_ok=True)
    log(f"{market} 재시도 끝: 남은 실패 {len(left)}종목 {[j[0] for j in left]}")
    write_meta(market, out.name, {"failed_after_retry": [j[0] for j in left]})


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
    uni = pd.read_csv(raw_dir("us", "symbols") / "universe.csv", dtype=str, keep_default_na=False)  # 티커 NA·NAN 등이 결측으로 바뀌지 않게
    uni = uni[uni["exchange"].isin(KIS_EXCD) & (uni["symbol"] != "")].copy()
    facts = pd.read_csv(raw_dir("us", "sec") / "facts_major.csv.gz", dtype={"cik": str},
                        usecols=["cik", "concept", "end", "val"])
    assets = (facts[facts["concept"] == "Assets"].sort_values("end").groupby("cik")["val"].last())
    uni["assets"] = uni["cik"].map(assets)
    uni["excd"] = uni["exchange"].map(KIS_EXCD)
    return uni.sort_values("assets", ascending=False, na_position="last")


def _safe(s: str) -> str:
    return s.replace("/", "_").replace(".", "_")


def us_jobs(out, uni: pd.DataFrame) -> list:
    # KIS 심볼 표기: 클래스주는 '/' 사용 (예: BRK/B). 제출 순서 = 자산 규모 순
    return [(s, out / f"{_safe(s)}.csv", lambda s=s, e=e: us_one(s.replace(".", "/"), e))
            for s, e in zip(uni["symbol"], uni["excd"]) if not (out / f"{_safe(s)}.csv").exists()]


def us() -> None:
    out = raw_dir("us", "kis_daily")
    uni = us_universe()
    uni.to_csv(out / "_universe.csv", index=False)
    todo = us_jobs(out, uni)
    log(f"미국 일봉: 대상 {len(uni)}종목, 남은 {len(todo)}종목 (자산 규모 순)")
    fails = run_parallel("미국 일봉", todo, every=200, fail_file=out / FAILED)
    _meta("us", out, len(uni), fails)
    # 백필이 끝나면 국내·미국 실패 종목을 이어서 재시도
    retry("kr")
    retry("us")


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
        us()  # 끝에서 retry("kr"), retry("us")까지 자동 실행
    if what == "retry":
        retry("kr")
        retry("us")
