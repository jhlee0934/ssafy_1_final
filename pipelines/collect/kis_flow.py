"""KIS 국내 수급: 공매도 일별추이(FHPST04830000)와 종목별 투자자매매동향 일별(FHPTJ04160001).

사용법:
    python kis_flow.py backfill    # 파일이 없는 종목만 2016-12-01부터 받는다(중단 후 다시 실행하면 이어받기)
    python kis_flow.py update      # 종목별 마지막 날짜 UPDATE_DAYS일 전부터 다시 받아 합친다(daily_kr DAG)

유니버스는 kis_prices.py 국내와 같다(코스피·코스닥 보통주, 스팩 제외). 출력은 data/raw/kr/kis_flow/{short_sale,investor}/{code}.csv.
과거 범위 실측과 필드 뜻은 model/recommend_value/RESULT.md에 있다(JMC-56).
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

import pandas as pd

import kis
from common import log, raw_dir, write_meta
from kis_prices import FAILED, kr_universe, run_parallel

START = date(2016, 12, 1)
# 공매도는 기간을 받지만 최근 쪽에서 100행만 준다. 140 달력일이면 영업일이 100일을 넘지 않는다(kis_prices.kr_one과 같다)
WINDOW_DAYS = 140
# 투자자 값은 장 종료 뒤에 확정되고, 공매도는 결제일 기준 보고로 며칠 뒤에 고쳐질 수 있어 최근 구간을 다시 받아 덮어쓴다
UPDATE_DAYS = 14
SHORT_COLS = {"stck_bsop_date": "date", "ssts_cntg_qty": "ssts_cntg_qty", "ssts_vol_rlim": "ssts_vol_rlim",
              "ssts_tr_pbmn": "ssts_tr_pbmn", "ssts_tr_pbmn_rlim": "ssts_tr_pbmn_rlim", "acml_vol": "acml_vol",
              "acml_tr_pbmn": "acml_tr_pbmn"}
# 순매수 대금(*_ntby_tr_pbmn)은 백만 원, acml_tr_pbmn은 원 단위다
INVESTOR_COLS = {"stck_bsop_date": "date", "frgn_ntby_qty": "frgn_ntby_qty", "orgn_ntby_qty": "orgn_ntby_qty",
                 "prsn_ntby_qty": "prsn_ntby_qty", "frgn_ntby_tr_pbmn": "frgn_ntby_tr_pbmn",
                 "orgn_ntby_tr_pbmn": "orgn_ntby_tr_pbmn", "prsn_ntby_tr_pbmn": "prsn_ntby_tr_pbmn",
                 "acml_tr_pbmn": "acml_tr_pbmn"}
KINDS = ("short_sale", "investor")
KST = timezone(timedelta(hours=9))
# 투자자매매동향(일별)은 그날 날짜를 15:40 전에 넣으면 OPSQ2001 TIME LIMIT 00:00 ~ 15:40으로 거절한다(2026-12-05 실측)
INVESTOR_OPEN = (15, 40)


def merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """날짜로 합친다. 겹치는 날은 새로 받은 값을 남긴다."""
    out = pd.concat([old, new], ignore_index=True).drop_duplicates("date", keep="last")
    return out.sort_values("date").reset_index(drop=True)


def short_windows(start: str, end: str) -> list[tuple[str, str]]:
    """[start, end]를 WINDOW_DAYS보다 짧은 연속 구간(YYYYMMDD)으로 나눈다."""
    s, e, out = date.fromisoformat(start), date.fromisoformat(end), []
    while s <= e:
        t = min(e, s + timedelta(days=WINDOW_DAYS - 1))
        out.append((f"{s:%Y%m%d}", f"{t:%Y%m%d}"))
        s = t + timedelta(days=1)
    return out


def _frame(rows: list[dict], cols: dict) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=list(cols.values()))
    df = pd.DataFrame(rows)[list(cols)].rename(columns=cols)
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d").dt.strftime("%Y-%m-%d")
    return df.drop_duplicates("date").sort_values("date").reset_index(drop=True)


def fetch_short(code: str, start: date) -> pd.DataFrame:
    rows = []
    for a, b in short_windows(str(start), str(date.today())):
        rows += kis.kr_short_sale(code, a, b)
    return _frame(rows, SHORT_COLS)


def first_day(now: datetime | None = None) -> date:
    """투자자 조회를 시작할 기준일. 15:40(KST) 전이면 그날을 넣을 수 없어 전날부터."""
    now = (now or datetime.now(KST)).astimezone(KST)
    return now.date() if (now.hour, now.minute) >= INVESTOR_OPEN else now.date() - timedelta(days=1)


def fetch_investor(code: str, start: date) -> pd.DataFrame:
    # 기준일 하나를 받아 과거로 30행을 주므로, 받은 가장 이른 날 하루 전으로 옮기며 start까지 내려간다
    rows, day = [], first_day()
    while day >= start:
        got = kis.kr_investor_daily(code, f"{day:%Y%m%d}")
        if not got:
            break
        rows += got
        day = date.fromisoformat(pd.to_datetime(min(r["stck_bsop_date"] for r in got)).strftime("%Y-%m-%d")) - timedelta(days=1)
    df = _frame(rows, INVESTOR_COLS)
    return df[df["date"] >= str(start)].reset_index(drop=True)


FETCH = {"short_sale": fetch_short, "investor": fetch_investor}


def _read(path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"date": str})


def _update_one(kind: str, code: str, path) -> pd.DataFrame:
    old = _read(path) if path.exists() and path.stat().st_size > 10 else None
    if old is None or old.empty:
        return FETCH[kind](code, START)
    since = date.fromisoformat(old["date"].max()) - timedelta(days=UPDATE_DAYS)
    return merge(old, FETCH[kind](code, since))


def run(mode: str) -> None:
    codes = kr_universe()["stock_code"]
    for kind in KINDS:
        out = raw_dir("kr", f"kis_flow/{kind}")
        if mode == "backfill":
            jobs = [(c, out / f"{c}.csv", lambda c=c: FETCH[kind](c, START)) for c in codes if not (out / f"{c}.csv").exists()]
        else:
            jobs = [(c, out / f"{c}.csv", lambda c=c, p=out / f"{c}.csv": _update_one(kind, c, p)) for c in codes]
        log(f"수급 {kind} {mode}: 대상 {len(codes)}종목, 남은 {len(jobs)}종목")
        fails = run_parallel(f"수급 {kind}", jobs, every=100, fail_file=out / FAILED)
        files = [p for p in out.glob("*.csv") if not p.name.startswith("_")]
        write_meta("kr", f"kis_flow/{kind}", {"mode": mode, "start": str(START), "run": str(date.today()),
                                              "universe": len(codes), "files": len(files),
                                              "failed": fails[:200], "failed_count": len(fails)})


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("backfill", "update"):
        sys.exit("사용법: python kis_flow.py {backfill|update}")
    run(mode)
