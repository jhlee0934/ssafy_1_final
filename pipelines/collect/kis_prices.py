"""KIS 일봉 백필: 국내 보통주, 국내·미국 ETF, 미국 보통주.

사용법:
    python kis_prices.py kr        # 코스피·코스닥 보통주 (DART company_info 기준, 스팩 제외)
    python kis_prices.py kr_etf    # 국내 ETF (etf_category.csv의 market=kr)
    python kis_prices.py us_etf    # 미국 ETF (etf_category.csv의 market=us, 거래소는 Nasdaq Trader 파일)
    python kis_prices.py us        # 미국 보통주 (자산 규모 큰 순서)
    python kis_prices.py all
    python kis_prices.py retry     # 실패 종목만 천천히 재시도 (us 단계 끝에서도 자동 실행)
    python kis_prices.py update [kr] [kr_etf] [us] [us_etf]   # 증분 갱신 (대상을 안 주면 넷 다)

백필 모드는 종목별 CSV로 저장하고, 이미 받은 종목은 건너뛴다(중단 후 다시 실행하면 이어받기).
update 모드는 종목 파일의 마지막 날짜 30일 전부터 다시 받아 마지막 날 이후를 새 값으로 바꾸고,
그 앞의 겹치는 종가가 하나라도 다르면(분할·배당 등 수정주가 변경) 그 종목을 2016년부터 다시 받는다
(명세서 2.2). 저장된 마지막 행은 확정 전 값일 수 있어 비교에서 뺀다.
실패 종목은 data/raw/{kr,us}/kis_daily/_failed.csv 에 기록된다.
수정주가 기준. 2016-01-01부터.
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

import kis
from common import log, raw_dir, write_meta

START = date(2016, 1, 1)
WORKERS = 8  # 응답 지연(~0.9초)을 겹치기 위한 동시 요청 수. 총 속도는 kis.RL(초당 10회)이 제한
KIS_EXCD = {"NASDAQ": "NAS", "NYSE": "NYS", "NYSE American": "AMS", "NYSE Arca": "AMS"}
ETF_CATEGORY = Path(__file__).with_name("etf_category.csv")
OVERLAP_DAYS = 30  # update 모드에서 다시 받아 기존 종가와 맞춰 볼 구간
# 마지막 날짜가 이보다 오래된 파일은 처음부터 다시 받는다. KIS 일봉은 한 번에 100영업일까지만 주므로
# 그보다 긴 구간을 한 번에 요청하면 응답 일부가 빠진 채 겹침 검사를 통과할 수 있다
STALE_DAYS = 120
KR_COLS = ("stck_bsop_date", "stck_clpr")  # (날짜 열, 종가 열)
US_COLS = ("xymd", "clos")


@lru_cache(maxsize=None)
def _close_utc(market: str) -> dict[str, str]:
    cal = pd.read_csv(Path(__file__).with_name(f"calendar_{market}.csv"), dtype=str)
    return dict(zip(cal["date"].str.replace("-", ""), cal["close_utc"]))


def drop_unfinished(df: pd.DataFrame, market: str, date_col: str, now: datetime | None = None) -> pd.DataFrame:
    """받는 시각에 장이 아직 안 끝난 날(캘린더 close_utc 이전)의 봉을 뺀다(명세서 2.4).

    장중 봉은 거래량이 쌓이는 중이고, 미국은 장 전에 받으면 거래량 0인 자리표시 행이 온다.
    계산 단계에서 실행 시각으로 거르면 장중에 받아 둔 raw를 마감 뒤에 돌릴 때 새어 들므로 받을 때 거른다.
    now는 요청 전에 잰 시각을 넘긴다. 받은 뒤에 재면 마감 직전에 받은 봉이 판정 때 마감을 넘겨 남는다.
    """
    if df.empty:
        return df
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # 캘린더에 없는 날(빈 문자열)은 남긴다. 캘린더가 짧으면 features가 실패로 알린다
    return df[~(df[date_col].map(_close_utc(market)).fillna("") > now_utc)]


# ---------------------------------------------------------------- 국내
def kr_universe() -> pd.DataFrame:
    info = pd.read_csv(raw_dir("kr", "dart") / "company_info.csv", dtype=str)
    u = info[info["corp_cls"].isin(["Y", "K"])].copy()
    spac = u["corp_name"].str.contains("스팩|기업인수목적", na=False)
    u = u[~spac]
    u["market"] = u["corp_cls"].map({"Y": "KOSPI", "K": "KOSDAQ"})
    return u[["stock_code", "corp_code", "corp_name", "stock_name", "market", "induty_code"]]


def kr_one(code: str) -> pd.DataFrame:
    rows, end, empty, asked = [], date.today(), 0, datetime.now(timezone.utc)
    while end >= START and empty < 2:
        start = max(START, end - timedelta(days=140))  # 140일 ≈ 영업일 100일 이하
        got = kis.kr_daily(code, f"{start:%Y%m%d}", f"{end:%Y%m%d}")
        empty = 0 if got else empty + 1
        rows += got
        end = start - timedelta(days=1)
    df = pd.DataFrame(rows).drop_duplicates("stck_bsop_date") if rows else pd.DataFrame()
    return drop_unfinished(df.sort_values("stck_bsop_date"), "kr", KR_COLS[0], asked) if not df.empty else df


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
        df = fn()
        # 임시 파일에 다 쓴 뒤 바꿔 넣는다: 쓰는 도중에 멈춰도 종목 파일이 잘린 채 남지 않는다
        tmp = path.with_suffix(".tmp")
        df.to_csv(tmp, index=False)
        tmp.replace(path)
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
    rows, bymd, asked = [], "", datetime.now(timezone.utc)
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
        df = drop_unfinished(df[df["xymd"] >= f"{START:%Y%m%d}"].sort_values("xymd"), "us", US_COLS[0], asked)
    return df


def us_etf() -> None:
    out = raw_dir("us", "kis_etf_daily")
    targets = us_etf_targets()
    jobs = [(s, out / f"{s}.csv", lambda s=s, e=e: us_one(s, e)) for s, e in targets.items()]
    run_parallel("ETF", jobs, every=4)
    write_meta("us", "kis_etf_daily", {"source": "KIS 해외주식 기간별시세", "symbols": targets})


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


def kr_etf_codes() -> list[str]:
    if not ETF_CATEGORY.exists():
        raise SystemExit(f"{ETF_CATEGORY.name}이 없습니다. 국내 ETF 목록은 이 분류표에서 읽습니다.")
    cat = pd.read_csv(ETF_CATEGORY, dtype=str, keep_default_na=False)
    return cat.loc[cat["market"] == "kr", "symbol"].tolist()


def us_etf_targets(category: Path = ETF_CATEGORY, symbols_dir: Path | None = None) -> dict[str, str]:
    """분류표의 미국 ETF → KIS 거래소 코드. 거래소는 us_symbols.py가 받아 둔 Nasdaq Trader 파일에서 찾는다."""
    from us_symbols import EXCH

    d = symbols_dir or raw_dir("us", "symbols")
    cat = pd.read_csv(category, dtype=str, keep_default_na=False)
    nas = pd.read_csv(d / "nasdaqlisted.csv", dtype=str, keep_default_na=False)
    oth = pd.read_csv(d / "otherlisted.csv", dtype=str, keep_default_na=False)
    listed = pd.concat([
        pd.DataFrame({"symbol": nas["Symbol"], "exchange": "NASDAQ", "etf": nas["ETF"]}),
        pd.DataFrame({"symbol": oth["ACT Symbol"], "exchange": oth["Exchange"].map(EXCH), "etf": oth["ETF"]}),
    ]).drop_duplicates("symbol").set_index("symbol")
    out, bad = {}, []
    for s in cat.loc[cat["market"] == "us", "symbol"]:
        row = listed.loc[s] if s in listed.index else None
        # 오타·ETF 아닌 종목·KIS가 받지 않는 거래소(Cboe BZX·IEX)를 수집 전에 멈춰 조용한 종목 실패를 막는다
        if row is None or row["etf"] != "Y" or row["exchange"] not in KIS_EXCD:
            bad.append(s if row is None else f"{s}({row['exchange']}, ETF={row['etf']})")
            continue
        out[s] = KIS_EXCD[row["exchange"]]
    if bad:
        raise SystemExit(f"{category.name}의 미국 ETF를 KIS로 받을 수 없습니다: {bad}")
    return out


def kr_etf() -> None:
    out = raw_dir("kr", "kis_etf_daily")
    codes = kr_etf_codes()
    run_parallel("국내 ETF", kr_jobs(out, codes), every=max(1, len(codes) // 2), fail_file=out / FAILED)
    write_meta("kr", "kis_etf_daily", {"source": "KIS 국내주식 기간별시세(수정주가)", "symbols": codes})


# ---------------------------------------------------------------- 증분 갱신
def merge_update(old: pd.DataFrame, new: pd.DataFrame, date_col: str, close_col: str) -> pd.DataFrame | None:
    """겹치는 날짜의 종가가 모두 같으면 마지막 날 이후를 새 값으로 바꾼 표를,
    다르거나 겹치는 날짜가 없으면 None(전체 다시 받기)을 돌려준다.

    저장된 마지막 행은 비교에서 빼고 새 값으로 덮어쓴다. 장중이나 장 전에 받으면 그 행이 확정 전 값이다
    (미국은 장이 열리기 전에 받으면 전날 종가·거래량 0인 자리표시 행이 온다). 이 행까지 비교하면
    수정주가 변경이 없는데도 종목 전체를 다시 받게 된다.
    값은 float으로 비교한다(KIS 미국 응답은 '123.4500'처럼 자릿수가 바뀌어 올 수 있다).
    겹치는 날짜가 없으면(오래 거래정지된 종목 등) 그사이 수정주가가 바뀌었는지 알 수 없어 다시 받는다.
    """
    if new.empty:
        return old
    new = new.drop_duplicates(date_col)
    last = old[date_col].max()
    body = old[old[date_col] < last]
    o = body.set_index(date_col)[close_col].astype(float)
    n = new.set_index(date_col)[close_col].astype(float)
    common = o.index.intersection(n.index)
    if common.empty or not np.allclose(o[common], n[common], rtol=0, atol=1e-6):
        return None
    add = new[new[date_col] >= last].sort_values(date_col).reindex(columns=old.columns)
    if add.empty:
        return old
    merged = pd.concat([body, add], ignore_index=True)
    return old if merged.equals(old) else merged


def _update_one(path, recent, full, cols, market: str, stats: list[str]) -> pd.DataFrame:
    """종목 하나를 갱신한 표를 돌려준다. stats에 결과 종류를 남긴다(append는 스레드 안전)."""
    if not path.exists() or path.stat().st_size < 10:  # 새 상장·빈 파일은 처음부터
        stats.append("new")
        return full()
    old = pd.read_csv(path, dtype=str, keep_default_na=False)
    last = old[cols[0]].max()
    if datetime.strptime(last, "%Y%m%d").date() < date.today() - timedelta(days=STALE_DAYS):
        stats.append("refetched")
        return full()
    asked = datetime.now(timezone.utc)
    merged = merge_update(old, recent(last), *cols)
    if merged is None:
        stats.append("refetched")
        return full()
    stats.append("unchanged" if merged is old else "appended")
    # 이 규칙 전에 장중에 받아 저장된 미완성 봉도 여기서 빠진다
    return drop_unfinished(merged, market, cols[0], asked)


def _kr_recent(code: str):
    def fetch(last: str) -> pd.DataFrame:
        start = datetime.strptime(last, "%Y%m%d").date() - timedelta(days=OVERLAP_DAYS)
        return pd.DataFrame(kis.kr_daily(code, f"{start:%Y%m%d}", f"{date.today():%Y%m%d}"), dtype=str)
    return fetch


def _us_recent(symbol: str, excd: str):
    # 최근 100거래일이 한 번에 와서 30일 겹침 구간을 덮는다
    return lambda last: pd.DataFrame(kis.us_daily(symbol, excd, ""), dtype=str)


def update(target: str) -> None:
    market = "kr" if target.startswith("kr") else "us"
    out = raw_dir(market, "kis_etf_daily" if target.endswith("_etf") else "kis_daily")
    if target == "kr":
        uni = kr_universe()
        uni.to_csv(out / "_universe.csv", index=False)
        items = [(c, c, None) for c in uni["stock_code"]]
    elif target == "kr_etf":
        items = [(c, c, None) for c in kr_etf_codes()]
    elif target == "us":
        uni = us_universe()
        uni.to_csv(out / "_universe.csv", index=False)
        items = [(s, _safe(s), e) for s, e in zip(uni["symbol"], uni["excd"])]
    else:
        items = [(s, s, e) for s, e in us_etf_targets().items()]
    stats: list[str] = []
    jobs = []
    for name, stem, excd in items:  # 유니버스에서 빠진 종목의 파일은 건드리지 않는다
        if market == "kr":
            recent, full, cols = _kr_recent(name), (lambda c=name: kr_one(c)), KR_COLS
        else:
            kis_sym = name.replace(".", "/")  # KIS 미국 클래스주 표기는 BRK/B
            recent, full, cols = _us_recent(kis_sym, excd), (lambda s=kis_sym, e=excd: us_one(s, e)), US_COLS
        path = out / f"{stem}.csv"
        jobs.append((name, path, lambda p=path, r=recent, f=full, c=cols: _update_one(p, r, f, c, market, stats)))
    log(f"{target} 증분 갱신: {len(jobs)}종목")
    fails = run_parallel(f"{target} 갱신", jobs, every=max(1, len(jobs) // 10), fail_file=out / FAILED)
    counts = {k: stats.count(k) for k in ("appended", "unchanged", "refetched", "new")}
    write_meta(market, out.name, {"updated_at": datetime.now().isoformat(timespec="seconds"),
                                  "update": {**counts, "failed": len(fails), "failed_symbols": fails[:200]}})
    log(f"{target} 갱신 끝: {counts}, 실패 {len(fails)}")


def _meta(market: str, out, n: int, fails: list[str]) -> None:
    files = [p for p in out.glob("*.csv") if not p.name.startswith("_")]
    empty = [p.stem for p in files if p.stat().st_size < 10]
    write_meta(market, out.name, {"source": "KIS 기간별시세(수정주가)", "start": str(START),
                                  "universe": n, "files": len(files), "empty": len(empty),
                                  "failed": fails[:200], "failed_count": len(fails)})
    log(f"{market} 완료: 파일 {len(files)}개, 빈 파일 {len(empty)}개, 실패 {len(fails)}개")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what == "update":
        targets = sys.argv[2:] or ["kr", "kr_etf", "us", "us_etf"]
        bad = [t for t in targets if t not in ("kr", "kr_etf", "us", "us_etf")]
        if bad:
            sys.exit(f"update 대상은 kr, kr_etf, us, us_etf 중에서 고릅니다: {bad}")
        for t in targets:
            update(t)
    if what in ("kr", "all"):
        kr()
    if what in ("kr_etf", "all"):
        kr_etf()
    if what in ("us_etf", "all"):
        us_etf()
    if what in ("us", "all"):
        us()  # 끝에서 retry("kr"), retry("us")까지 자동 실행
    if what == "retry":
        retry("kr")
        retry("us")
