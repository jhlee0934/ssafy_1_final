"""2017~2025 시점(Point-in-Time) 재무·시총·변동성·군집 스냅샷 빌더(JMC-93 2차 정밀 실험).

PostgreSQL(일봉·환율·심리·희석공시)과 원천 재무(DART·SEC)·주식수(FSC·KIS·SEC DEI)를
순수 Python/Pandas/NumPy로 결합해 미래 정보 유입 없이 18개 반기 점검일(2017-01 ~ 2025-07)
스냅샷과 일별 원화 가격 행렬을 만들고 data/sim/v2_pit_cache.pkl에 캐시한다.

사용법:
    .venv/Scripts/python.exe model/multifactor_erc/pit_data.py [--rebuild]
"""
from __future__ import annotations

import argparse
import math
import pickle
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from sklearn.covariance import LedoitWolf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "pipelines" / "collect"))

from common import load_env  # noqa: E402
from risk.profiles import BOND_ETF, INDEX_ETF  # noqa: E402

CACHE_PATH = ROOT / "data" / "sim" / "v2_pit_cache.pkl"
CIK_ALIAS_PATH = ROOT / "pipelines" / "collect" / "sec_cik_alias.csv"
RAW_ROOT = ROOT / "data" / "raw"

# 비겹침 3개 국면 (각 3년, 반기 6회 점검)
REGIMES: dict[str, tuple[list[date], date]] = {
    "2017-2019": (
        [
            date(2017, 1, 2),
            date(2017, 7, 3),
            date(2018, 1, 2),
            date(2018, 7, 2),
            date(2019, 1, 2),
            date(2019, 7, 2),
        ],
        date(2019, 12, 30),
    ),
    "2020-2022": (
        [
            date(2020, 1, 2),
            date(2020, 7, 2),
            date(2021, 1, 4),
            date(2021, 7, 2),
            date(2022, 1, 3),
            date(2022, 7, 4),
        ],
        date(2022, 12, 30),
    ),
    "2023-2025": (
        [
            date(2023, 1, 2),
            date(2023, 7, 3),
            date(2024, 1, 2),
            date(2024, 7, 2),
            date(2025, 1, 2),
            date(2025, 7, 2),
        ],
        date(2025, 12, 30),
    ),
}
ALL_CHECK_DAYS: list[date] = [d for days, _ in REGIMES.values() for d in days]

# 편중 포트폴리오 시작 시나리오 종목(항상 가격 행렬에 포함)
CONC_TICKERS: set[tuple[str, str]] = {
    ("kr", "005930"),
    ("kr", "000660"),
    ("kr", "068270"),
    ("kr", "035720"),
    ("us", "NVDA"),
    ("us", "AAPL"),
    ("us", "MSFT"),
    ("us", "AMZN"),
}

# silver.py와 동일한 재무 계정 매핑·우선순위
FIN_COLS = ["revenue", "op_income", "net_income", "assets", "liabilities", "equity"]
FLOW_COLS = ["revenue", "op_income", "net_income"]
ACCOUNTS_KR = {
    "매출액": "revenue",
    "영업이익": "op_income",
    "당기순이익(손실)": "net_income",
    "자산총계": "assets",
    "부채총계": "liabilities",
    "자본총계": "equity",
}
CONCEPTS_US = {
    "revenue": [
        ("us-gaap", "Revenues"),
        ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
        ("us-gaap", "SalesRevenueNet"),
        ("ifrs-full", "Revenue"),
        ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
        ("us-gaap", "RevenuesNetOfInterestExpense"),
    ],
    "op_income": [
        ("us-gaap", "OperatingIncomeLoss"),
        ("ifrs-full", "ProfitLossFromOperatingActivities"),
        ("us-gaap", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"),
        (
            "us-gaap",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ),
    ],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLoss")],
    "assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
    "liabilities": [("us-gaap", "Liabilities"), ("ifrs-full", "Liabilities")],
    "equity": [("us-gaap", "StockholdersEquity"), ("ifrs-full", "Equity")],
}

DILUTION_PENALTY = {"kr": (0.0, 7.4, 17.3), "us": (0.0, 10.5, 11.8)}
DILUTION_DAYS = 365
BACKTEST_LAG_DAYS = 90
STALE_DAYS = 548  # 18개월
TTM_SPAN_DAYS = (245, 290)
JUMP_RATIO = 3.0
SPLIT_TOL = 0.05
MIN_TRADING_DAYS = 60
DRAWDOWN_DAYS = 252
LIQUIDITY_DAYS = 60
HORIZON = 20
Y_MIN_VALID = 15
# 역분할 왜곡 시총 상한(USD 6조 달러 = 극단 역분할 아티팩트 차단)
MAX_CAP_USD = 6.0e12
MAX_CAP_KRW = 8.0e15


@dataclass
class PitDaySnapshot:
    day: date
    as_of: dict[str, date]
    vol: dict[tuple[str, str], float]
    p75: dict[str, float]
    risk: dict[tuple[str, str], dict]
    cluster: dict[tuple[str, str], dict]
    cand_df: pd.DataFrame
    scores: dict[str, float]


@dataclass
class PitDataset:
    inst_meta: dict[tuple[str, str], dict]
    prices_local: pd.DataFrame
    prices_krw: pd.DataFrame
    fx_series: pd.Series
    snapshots: dict[date, PitDaySnapshot]


def connect():
    e = load_env()
    return psycopg.connect(
        host="127.0.0.1",
        port=e.get("POSTGRES_PORT", "5432"),
        dbname=e["POSTGRES_DB"],
        user=e["POSTGRES_USER"],
        password=e["POSTGRES_PASSWORD"],
        connect_timeout=15,
    )


def _pct_series(s: pd.Series, average: bool = False) -> pd.Series:
    """risk_score.py pct()와 동일한 0~100 백분위 (null 유지)."""
    valid = s.dropna()
    out = pd.Series(np.nan, index=s.index, dtype=float)
    n = len(valid)
    if n == 0:
        return out
    if n == 1:
        out.loc[valid.index] = 0.0
        return out
    method = "average" if average else "min"
    ranks = valid.rank(method=method, ascending=True)
    out.loc[valid.index] = (ranks - 1.0) / (n - 1.0) * 100.0
    return out


def _load_kr_financials() -> tuple[pd.DataFrame, dict[str, str]]:
    """DART financials_major.csv.gz에서 silver.py _financial_kr과 동일한 분기 재무 표를 만든다."""
    path = RAW_ROOT / "kr" / "dart" / "financials_major.csv.gz"
    usecols = [
        "reprt_code",
        "bsns_year",
        "corp_code",
        "stock_code",
        "fs_div",
        "account_nm",
        "thstrm_dt",
        "thstrm_amount",
        "currency",
    ]
    raw = pd.read_csv(path, usecols=usecols, dtype=str, low_memory=False)
    raw = raw[(raw["currency"] == "KRW") & raw["account_nm"].isin(ACCOUNTS_KR) & raw["stock_code"].notna()].copy()
    raw["symbol"] = raw["stock_code"].str.strip().str.zfill(6)
    raw["metric"] = raw["account_nm"].map(ACCOUNTS_KR)

    # (stock_code → corp_code) 발행사 매핑
    corp_map = dict(zip(raw["symbol"], raw["corp_code"].str.strip()))

    dt_str = raw["thstrm_dt"].str.extract(r"(\d{4}\.\d{2}\.\d{2})(?:\s*현재)?\s*$")[0]
    raw["period_end"] = pd.to_datetime(dt_str, format="%Y.%m.%d", errors="coerce").dt.date
    val_str = raw["thstrm_amount"].str.replace(",", "", regex=False).str.strip()
    raw["value"] = pd.to_numeric(val_str, errors="coerce")
    raw = raw[raw["period_end"].notna() & raw["value"].notna()].copy()

    report = ["symbol", "bsns_year", "reprt_code", "fs_div"]
    raw = raw.drop_duplicates(subset=[*report, "metric"], keep="last")

    # DART 1,000배 단위 오류 보정 (silver.py L336-347)
    assets = raw[raw["metric"] == "assets"][[*report, "value"]].rename(columns={"value": "assets"})
    med = assets.groupby(["symbol", "fs_div"])["assets"].median().rename("med")
    assets = assets.join(med, on=["symbol", "fs_div"])
    ratio = assets["assets"] / assets["med"]
    lg = np.where((assets["assets"] > 0) & (assets["med"] > 0), np.log10(np.maximum(ratio, 1e-30)), 0.0)
    assets["scale"] = np.where(np.abs(lg) >= 2.5, np.power(1000.0, np.round(lg / 3.0)), 1.0)
    raw = raw.merge(assets[[*report, "scale"]], on=report, how="left")
    raw["value"] = raw["value"] / raw["scale"].fillna(1.0)

    is_fy = raw["reprt_code"] == "11011"
    is_flow = raw["metric"].isin(FLOW_COLS)

    # 4분기 손익 = 연간 - (1~3분기 합)
    flow = raw[is_flow].copy()
    fy_part = flow[flow["reprt_code"] == "11011"][["symbol", "bsns_year", "fs_div", "metric", "period_end", "value"]]
    fy_part = fy_part.rename(columns={"value": "fy"})
    q_part = (
        flow[flow["reprt_code"] != "11011"]
        .groupby(["symbol", "bsns_year", "fs_div", "metric"], as_index=False)
        .agg(q_sum=("value", "sum"), q_n=("value", "count"))
    )
    q4 = fy_part.merge(q_part, on=["symbol", "bsns_year", "fs_div", "metric"], how="inner")
    q4 = q4[q4["q_n"] == 3].copy()
    q4["value"] = q4["fy"] - q4["q_sum"]
    q4 = q4[["symbol", "fs_div", "metric", "period_end", "value"]]

    quarterly = raw[~(is_flow & is_fy)][["symbol", "fs_div", "metric", "period_end", "value"]]
    long = pd.concat([quarterly, q4], ignore_index=True)

    # 연결(CFS) 우선 (분기 단위)
    has_cfs = long[long["fs_div"] == "CFS"][["symbol", "period_end"]].drop_duplicates()
    has_cfs["_has_cfs"] = True
    long = long.merge(has_cfs, on=["symbol", "period_end"], how="left")
    long = long[(long["fs_div"] == "CFS") | long["_has_cfs"].isna()]

    wide = long.pivot_table(index=["symbol", "period_end"], columns="metric", values="value", aggfunc="first")
    for c in FIN_COLS:
        if c not in wide.columns:
            wide[c] = np.nan
    wide = wide[FIN_COLS].reset_index()
    wide["filed"] = pd.NaT
    wide["market"] = "kr"

    # 2017-01처럼 4분기 TTM이 아직 3분기뿐인 초기 시점용 연간 사업보고서(11011) 폴백
    fy_long = raw[is_flow & is_fy][["symbol", "fs_div", "metric", "period_end", "value"]]
    has_cfs_fy = fy_long[fy_long["fs_div"] == "CFS"][["symbol", "period_end"]].drop_duplicates()
    has_cfs_fy["_has_cfs"] = True
    fy_long = fy_long.merge(has_cfs_fy, on=["symbol", "period_end"], how="left")
    fy_long = fy_long[(fy_long["fs_div"] == "CFS") | fy_long["_has_cfs"].isna()]
    fy_wide = fy_long.pivot_table(index=["symbol", "period_end"], columns="metric", values="value", aggfunc="first")
    for c in FLOW_COLS:
        if c not in fy_wide.columns:
            fy_wide[c] = np.nan
    fy_wide = fy_wide[FLOW_COLS].reset_index()
    fy_wide["filed"] = pd.NaT
    fy_wide["market"] = "kr"
    return wide, fy_wide, corp_map


def _load_us_financials_and_dei() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, str]]:
    """SEC facts_major.csv.gz에서 분기 재무, 연간 손익(20-F 폴백), DEI 주식수, symbol→cik 매핑을 만든다."""
    uni = pd.read_csv(RAW_ROOT / "us" / "symbols" / "universe.csv", dtype=str)
    uni = uni[uni["cik"].notna() & (uni["cik"] != "")][["cik", "symbol"]].drop_duplicates()
    uni["cik"] = uni["cik"].str.strip().str.zfill(10)
    cik_of_sym = dict(zip(uni["symbol"], uni["cik"]))

    alias = pd.read_csv(CIK_ALIAS_PATH, dtype=str)[["cik", "old_cik"]]
    alias["cik"] = alias["cik"].str.strip().str.zfill(10)
    alias["old_cik"] = alias["old_cik"].str.strip().str.zfill(10)
    old_to_new = dict(zip(alias["old_cik"], alias["cik"]))
    valid_ciks = set(uni["cik"]) | set(alias["old_cik"])

    rank_map = {(t, c): (m, i) for m, cs in CONCEPTS_US.items() for i, (t, c) in enumerate(cs)}
    path = RAW_ROOT / "us" / "sec" / "facts_major.csv.gz"
    usecols = ["cik", "taxonomy", "concept", "unit", "start", "end", "val", "filed"]
    raw = pd.read_csv(path, usecols=usecols, dtype={"cik": str, "taxonomy": str, "concept": str, "unit": str, "start": str, "end": str, "filed": str}, low_memory=False)
    raw["cik"] = raw["cik"].str.strip().str.zfill(10)
    raw = raw[raw["cik"].isin(valid_ciks)].copy()
    raw["val"] = pd.to_numeric(raw["val"], errors="coerce")
    raw = raw[raw["val"].notna()].copy()

    # 1) DEI 상장주식수 (단일 티커 CIK만)
    dei_mask = (
        (raw["taxonomy"] == "dei")
        & (raw["concept"] == "EntityCommonStockSharesOutstanding")
        & (raw["unit"] == "shares")
        & (raw["val"] > 0)
    )
    dei = raw[dei_mask][["cik", "end", "val", "filed"]].copy()
    dei["date"] = pd.to_datetime(dei["end"], errors="coerce").dt.date
    dei["filed_dt"] = pd.to_datetime(dei["filed"], errors="coerce").dt.date
    dei = dei[dei["date"].notna()].sort_values("filed_dt").drop_duplicates(subset=["cik", "date"], keep="last")
    # 단일 티커 CIK만 매핑 (BRK.A/BRK.B 등 제외)
    cik_counts = uni.groupby("cik")["symbol"].count()
    single_uni = uni[uni["cik"].isin(cik_counts[cik_counts == 1].index)]
    dei = dei.merge(single_uni, on="cik", how="inner")[["symbol", "date", "val"]].rename(columns={"val": "shares"})

    # 2) 재무 계정 (USD)
    usd = raw[raw["unit"] == "USD"].copy()
    pairs = list(zip(usd["taxonomy"], usd["concept"]))
    mapped = [rank_map.get(p) for p in pairs]
    usd["metric"] = [x[0] if x else None for x in mapped]
    usd["prio"] = [x[1] if x else -1 for x in mapped]
    usd = usd[usd["metric"].notna()].copy()

    end_dt = pd.to_datetime(usd["end"], errors="coerce")
    start_dt = pd.to_datetime(usd["start"], errors="coerce")
    days = (end_dt - start_dt).dt.days
    usd["kind"] = np.where(
        start_dt.isna(),
        "stock",
        np.where(days.between(80, 100), "q", np.where(days.between(350, 380), "fy", None)),
    )
    usd = usd[usd["kind"].notna() & end_dt.notna()].copy()
    usd["end_date"] = end_dt.dt.date
    usd["start_date"] = start_dt.dt.date
    usd["filed_date"] = pd.to_datetime(usd["filed"], errors="coerce").dt.date

    # 시점(Point-in-Time) 무누수: 최초 공시(first) 값을 써서 1~2년 뒤 비교재무제표의 미래 filed 날짜로
    # 과거 분기가 탈락하거나 미래 정정 수치가 흘러드는 것을 동시에 차단한다.
    key_cols = ["cik", "metric", "prio", "kind", "end_date"]
    usd_sorted = usd.sort_values(["filed_date", "start_date"])
    first = usd_sorted.drop_duplicates(subset=key_cols, keep="first")

    # 4분기 역산: 연간(fy) - 같은 회계연도 내 1~3분기(q) (최초 공시 기준)
    q_first = first[first["kind"] == "q"][["cik", "metric", "prio", "end_date", "val"]]
    a_first = first[first["kind"] == "fy"][["cik", "metric", "prio", "start_date", "end_date", "val", "filed_date"]]
    m = a_first.merge(q_first, on=["cik", "metric", "prio"], suffixes=("_a", "_q"))
    m = m[(m["end_date_q"] > m["start_date"]) & (m["end_date_q"] < m["end_date_a"])]
    q4 = (
        m.groupby(["cik", "metric", "prio", "end_date_a", "val_a", "filed_date"], as_index=False)
        .agg(q_n=("val_q", "count"), q_sum=("val_q", "sum"))
    )
    q4 = q4[q4["q_n"] == 3].copy()
    q4["val"] = q4["val_a"] - q4["q_sum"]
    q4 = q4.rename(columns={"end_date_a": "period_end"})[["cik", "metric", "prio", "period_end", "val", "filed_date"]]

    direct_q = first[first["kind"] == "q"].rename(columns={"end_date": "period_end"})[
        ["cik", "metric", "prio", "period_end", "val", "filed_date"]
    ]
    direct_keys = set(zip(direct_q["cik"], direct_q["metric"], direct_q["prio"], direct_q["period_end"]))
    q4 = q4[[k not in direct_keys for k in zip(q4["cik"], q4["metric"], q4["prio"], q4["period_end"])]]

    stock_bs = first[first["kind"] == "stock"].rename(columns={"end_date": "period_end"})[
        ["cik", "metric", "prio", "period_end", "val", "filed_date"]
    ]
    long = pd.concat([direct_q, q4, stock_bs], ignore_index=True)

    def _finalize_us(df_long: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
        # 우선순위 가장 높은 계정 1개 선택
        df_long = df_long.sort_values("prio").drop_duplicates(subset=["cik", "metric", "period_end"], keep="first")
        # old_cik → new_cik 병합 (새 CIK 최초 기간 이전만)
        old_rows = df_long[df_long["cik"].isin(old_to_new)].copy()
        if not old_rows.empty:
            old_rows["cik"] = old_rows["cik"].map(old_to_new)
            first_new = df_long.groupby(["cik", "metric"])["period_end"].min().rename("_first")
            old_rows = old_rows.join(first_new, on=["cik", "metric"])
            old_rows = old_rows[old_rows["_first"].isna() | (old_rows["period_end"] < old_rows["_first"])].drop(
                columns=["_first"]
            )
            df_long = pd.concat([df_long, old_rows], ignore_index=True)
        df_long = df_long.merge(uni, on="cik", how="inner")
        filed_min = df_long.groupby(["symbol", "period_end"])["filed_date"].min()
        wide = df_long.pivot_table(index=["symbol", "period_end"], columns="metric", values="val", aggfunc="first")
        for c in cols:
            if c not in wide.columns:
                wide[c] = np.nan
        wide = wide[cols].join(filed_min.rename("filed")).reset_index()
        wide["market"] = "us"
        return wide

    fin_us_q = _finalize_us(long, FIN_COLS)
    fy_only = first[first["kind"] == "fy"].rename(columns={"end_date": "period_end"})[
        ["cik", "metric", "prio", "period_end", "val", "filed_date"]
    ]
    fy_only = fy_only[fy_only["metric"].isin(FLOW_COLS)]
    fin_us_fy = _finalize_us(fy_only, FLOW_COLS)
    return fin_us_q, fin_us_fy, dei, cik_of_sym


def _compute_kr_caps(
    px_df: pd.DataFrame,
    check_as_of: dict[date, date],
) -> dict[date, pd.Series]:
    """FSC 월별 실제 시총(2020-01~) + KIS 스냅샷 + 3배 점프 차단 수정주가 역산으로 2017~2025 시총 복원."""
    # 반기 점검 월(2020-01 ~ 2025-07)의 FSC 파일에서 월초 1일치 + 2026-12-01 KIS 스냅샷 로드
    fsc_dir = RAW_ROOT / "kr" / "fsc_stock"
    target_months = sorted({f"{d.year}{d.month:02d}" for d in ALL_CHECK_DAYS if d.year >= 2020})
    anchors_list = []
    for ym in target_months:
        p = fsc_dir / f"{ym}.csv.gz"
        if not p.exists():
            continue
        df = pd.read_csv(p, usecols=["basDt", "srtnCd", "mrktTotAmt"], dtype=str)
        # 각 월에서 종목별 첫 거래일 1행만 취하면 충분
        df = df.sort_values("basDt").drop_duplicates(subset=["srtnCd"], keep="first")
        df["symbol"] = df["srtnCd"].str.strip().str.zfill(6)
        df["date"] = pd.to_datetime(df["basDt"], format="%Y%m%d", errors="coerce").dt.date
        df["cap"] = pd.to_numeric(df["mrktTotAmt"], errors="coerce")
        df = df[df["date"].notna() & (df["cap"] > 0)][["symbol", "date", "cap"]]
        anchors_list.append(df)

    kq_path = RAW_ROOT / "kr" / "kis_quote" / "quote_20261201.csv"
    if kq_path.exists():
        kq = pd.read_csv(kq_path, usecols=["symbol", "stck_prpr", "lstn_stcn", "session_date"], dtype=str)
        kq["symbol"] = kq["symbol"].str.strip().str.zfill(6)
        kq["date"] = pd.to_datetime(kq["session_date"].fillna("2026-12-01"), errors="coerce").dt.date
        kq["cap"] = pd.to_numeric(kq["stck_prpr"], errors="coerce") * pd.to_numeric(kq["lstn_stcn"], errors="coerce")
        kq = kq[kq["date"].notna() & (kq["cap"] > 0)][["symbol", "date", "cap"]]
        anchors_list.append(kq)

    anc = pd.concat(anchors_list, ignore_index=True).drop_duplicates(subset=["symbol", "date"], keep="first")
    return _project_caps_from_anchors(anc, px_df, check_as_of, max_cap=MAX_CAP_KRW)


def _compute_us_caps(
    px_df: pd.DataFrame,
    dei: pd.DataFrame,
    check_as_of: dict[date, date],
) -> dict[date, pd.Series]:
    """US KIS 스냅샷 + SEC DEI(분할 보정 + 단위 맞춤) + 3배 점프 차단으로 2017~2025 시총 복원."""
    uq_path = RAW_ROOT / "us" / "kis_quote" / "quote_20261201.csv"
    uq = pd.read_csv(uq_path, usecols=["symbol", "last", "shar", "session_date"], dtype=str)
    uq["date"] = pd.to_datetime(uq["session_date"].fillna("2026-12-01"), errors="coerce").dt.date
    uq["shares"] = pd.to_numeric(uq["shar"], errors="coerce")
    uq["price"] = pd.to_numeric(uq["last"], errors="coerce")
    uq["market_cap"] = np.where(uq["price"] > 0, uq["shares"] * uq["price"], np.nan)
    uq["source"] = "kis_quote"
    uq = uq[uq["date"].notna() & (uq["shares"] > 0)][["symbol", "date", "shares", "market_cap", "source"]]

    dei_part = dei.copy()
    dei_part["market_cap"] = np.nan
    dei_part["source"] = "dei"
    shares = pd.concat([uq, dei_part[["symbol", "date", "shares", "market_cap", "source"]]], ignore_index=True)

    # fundamentals.py split_adjusted(): 정수 분할(2배 이상, 5% 오차) 누적 보정
    shares = shares.sort_values(["symbol", "date", "source"]).reset_index(drop=True)
    prev_sh = shares.groupby("symbol")["shares"].shift(1)
    r = shares["shares"] / prev_sh
    n = np.round(r)
    inv_r = 1.0 / np.where(r > 0, r, np.nan)
    m = np.round(inv_r)
    factor = np.where(
        (n >= 2) & (np.abs(r - n) <= SPLIT_TOL * n),
        n,
        np.where((m >= 2) & (np.abs(inv_r - m) <= SPLIT_TOL * m), 1.0 / m, 1.0),
    )
    factor = np.where(np.isfinite(factor) & (factor > 0), factor, 1.0)
    shares["_lf"] = np.log(factor)
    # 뒤의 분할 배수 합: 역순 cumsum 후 자기 자신 제외
    rev_cs = shares.iloc[::-1].groupby("symbol")["_lf"].cumsum().iloc[::-1] - shares["_lf"]
    shares["shares_adj"] = shares["shares"] * np.exp(rev_cs)

    # 같은 (symbol, date)는 kis_quote 우선
    shares["_rk"] = np.where(shares["source"] == "kis_quote", 0, 1)
    shares = shares.sort_values(["symbol", "date", "_rk"]).drop_duplicates(subset=["symbol", "date"], keep="first")

    # 각 기준점 날짜 이전 마지막 수정종가 부착
    px_dates = px_df.index.to_numpy()
    sym_to_col = {s: idx for idx, s in enumerate(px_df.columns)}
    px_vals = px_df.to_numpy(dtype=np.float64)

    close_at = np.full(len(shares), np.nan)
    for idx, (sym, dt) in enumerate(zip(shares["symbol"], shares["date"])):
        col = sym_to_col.get(sym)
        if col is None:
            continue
        pos = int(np.searchsorted(px_dates, dt, side="right")) - 1
        if pos >= 0:
            # 최근 유효 종가 탐색
            col_arr = px_vals[: pos + 1, col]
            valid = np.flatnonzero(np.isfinite(col_arr))
            if len(valid) > 0:
                close_at[idx] = col_arr[valid[-1]]
    shares["close"] = close_at

    # 최신 kis_quote 기준 단위 비율(_unit) 계산
    has_mc = shares[shares["market_cap"].notna() & (shares["close"] > 0)].sort_values("date")
    unit_map = dict(
        zip(
            has_mc.drop_duplicates("symbol", keep="last")["symbol"],
            (
                has_mc.drop_duplicates("symbol", keep="last")["market_cap"]
                / (
                    has_mc.drop_duplicates("symbol", keep="last")["shares_adj"]
                    * has_mc.drop_duplicates("symbol", keep="last")["close"]
                )
            ),
        )
    )
    shares["unit"] = shares["symbol"].map(unit_map).fillna(1.0)
    shares["cap"] = shares["market_cap"].fillna(shares["shares_adj"] * shares["close"] * shares["unit"])
    anc = shares[shares["cap"].notna() & (shares["cap"] > 0) & (shares["cap"] <= MAX_CAP_USD)][
        ["symbol", "date", "cap"]
    ]
    return _project_caps_from_anchors(anc, px_df, check_as_of, max_cap=MAX_CAP_USD)


def _project_caps_from_anchors(
    anc: pd.DataFrame,
    px_df: pd.DataFrame,
    check_as_of: dict[date, date],
    max_cap: float,
) -> dict[date, pd.Series]:
    """fundamentals.py market_caps()와 동일: 3배 점프 구간이 같은 가장 가까운 기준점에서 종가 비례 투영."""
    # forward-filled 종가와 3배 점프 누적 구간 번호(_j)
    px_ff = px_df.ffill()
    dates_arr = px_ff.index.to_numpy()
    cols = list(px_ff.columns)
    sym_to_col = {s: i for i, s in enumerate(cols)}
    vals = px_ff.to_numpy(dtype=np.float64)

    # 유효 거래일 기준 전일 대비 3배 이상 점프 감지
    with np.errstate(divide="ignore", invalid="ignore"):
        lr = np.zeros_like(vals)
        lr[1:] = np.abs(np.log(vals[1:] / vals[:-1]))
    jump = (np.isfinite(lr) & (lr >= math.log(JUMP_RATIO))).astype(np.int32)
    seg = np.cumsum(jump, axis=0)

    # 종목별 기준점 정리: list of (pos, k = cap/close, seg_id)
    anc_by_col: dict[int, list[tuple[int, float, int]]] = {}
    for sym, dt, cap in anc.itertuples(index=False):
        col = sym_to_col.get(sym)
        if col is None or not (0 < cap <= max_cap):
            continue
        pos = int(np.searchsorted(dates_arr, dt, side="right")) - 1
        if pos < 0:
            pos = 0
        c = vals[pos, col]
        if not np.isfinite(c) or c <= 0:
            continue
        anc_by_col.setdefault(col, []).append((pos, float(cap) / float(c), int(seg[pos, col])))
    for lst in anc_by_col.values():
        lst.sort(key=lambda x: x[0])

    out: dict[date, pd.Series] = {}
    for chk_day, mkt_day in check_as_of.items():
        t_pos = int(np.searchsorted(dates_arr, mkt_day, side="right")) - 1
        caps = np.full(len(cols), np.nan, dtype=np.float64)
        if t_pos >= 0:
            for col, lst in anc_by_col.items():
                c_now = vals[t_pos, col]
                if not np.isfinite(c_now) or c_now <= 0:
                    continue
                s_now = int(seg[t_pos, col])
                # 같은 점프 구간의 t_pos 이하 가장 가까운 기준점, 없으면 t_pos 이후 가장 가까운 기준점
                before_k = None
                after_k = None
                for a_pos, k, a_seg in lst:
                    if a_seg != s_now:
                        continue
                    if a_pos <= t_pos:
                        before_k = k
                    elif after_k is None:
                        after_k = k
                k_use = before_k if before_k is not None else after_k
                if k_use is not None:
                    est = k_use * c_now
                    if 0 < est <= max_cap:
                        caps[col] = est
        out[chk_day] = pd.Series(caps, index=cols, dtype=float)
    return out


def _fit_predict_har(
    rv5: np.ndarray,
    rv20: np.ndarray,
    rv60: np.ndarray,
    y: np.ndarray,
    t_idx: int,
) -> np.ndarray:
    """t_idx 시점 이전 완료 표본(t + 20 < t_idx)만으로 HAR 로그 회귀 적합 + 로그정규 편의 보정 예측."""
    max_train_t = t_idx - HORIZON - 1
    n_assets = rv5.shape[1]
    pred = np.full(n_assets, np.nan, dtype=np.float64)

    cur_valid = (
        np.isfinite(rv5[t_idx]) & (rv5[t_idx] > 0)
        & np.isfinite(rv20[t_idx]) & (rv20[t_idx] > 0)
        & np.isfinite(rv60[t_idx]) & (rv60[t_idx] > 0)
    )
    if not np.any(cur_valid):
        return pred

    if max_train_t < 60:
        # 2016년 데이터가 극히 부족한 예외 상황만 rv20 폴백
        pred[cur_valid] = rv20[t_idx, cur_valid]
        return pred

    r5 = rv5[: max_train_t + 1]
    r20 = rv20[: max_train_t + 1]
    r60 = rv60[: max_train_t + 1]
    yt = y[: max_train_t + 1]
    ok = (
        np.isfinite(r5) & (r5 > 0)
        & np.isfinite(r20) & (r20 > 0)
        & np.isfinite(r60) & (r60 > 0)
        & np.isfinite(yt) & (yt > 0)
    )
    n_obs = int(ok.sum())
    if n_obs < 100:
        pred[cur_valid] = rv20[t_idx, cur_valid]
        return pred

    x1 = np.log(r5[ok])
    x2 = np.log(r20[ok])
    x3 = np.log(r60[ok])
    ly = np.log(yt[ok])
    X = np.column_stack([np.ones(n_obs), x1, x2, x3])
    beta, *_ = np.linalg.lstsq(X, ly, rcond=None)
    resid = ly - X @ beta
    sigma2 = float(np.mean(resid * resid))

    Xc = np.column_stack(
        [
            np.ones(int(cur_valid.sum())),
            np.log(rv5[t_idx, cur_valid]),
            np.log(rv20[t_idx, cur_valid]),
            np.log(rv60[t_idx, cur_valid]),
        ]
    )
    mu = Xc @ beta
    # 1차 기준 C에서 검증된 로그정규 편의 보정 exp(μ + 0.5·σ²)
    pred[cur_valid] = np.exp(mu + 0.5 * sigma2)
    return pred


def _build_pit_clusters(
    px_krw_sub: pd.DataFrame,
    sectors: dict[str, str | None],
    market: str,
    as_of_ts: pd.Timestamp,
) -> dict[str, dict]:
    """점검일 이전 주간 원화 수익률(최대 160주)로 Ward 계층 군집(style 4개, cluster 20개)을 시점 생성."""
    syms = list(px_krw_sub.columns)
    if len(syms) == 0:
        return {}
    start_ts = as_of_ts - pd.Timedelta(days=160 * 7)
    window = px_krw_sub.loc[start_ts:as_of_ts]
    # 금요일 종가 기준 주간 로그 수익률
    weekly = window.resample("W-FRI").last()
    lr = np.log(weekly / weekly.shift(1))
    valid_cols = [c for c in lr.columns if int(lr[c].notna().sum()) >= 26]

    out: dict[str, dict] = {}
    if len(valid_cols) >= 8:
        sub = lr[valid_cols].fillna(0.0)
        try:
            cov = LedoitWolf().fit(sub.to_numpy(dtype=np.float64)).covariance_
            sd = np.sqrt(np.maximum(np.diag(cov), 1e-12))
            corr = np.clip(cov / np.outer(sd, sd), -1.0, 1.0)
            np.fill_diagonal(corr, 1.0)
        except Exception:
            corr = np.nan_to_num(sub.corr().to_numpy(dtype=np.float64), nan=0.0)
            np.fill_diagonal(corr, 1.0)

        dist = np.sqrt(np.maximum(0.0, 2.0 * (1.0 - corr)))
        np.fill_diagonal(dist, 0.0)
        Z = linkage(squareform(dist, checks=False), method="ward")
        k_style = min(4, len(valid_cols))
        k_leaf = min(20, len(valid_cols))
        styles = fcluster(Z, t=k_style, criterion="maxclust")
        leaves = fcluster(Z, t=k_leaf, criterion="maxclust")
        for s, st, lf in zip(valid_cols, styles, leaves):
            sec = sectors.get(s)
            out[s] = {
                "cluster_id": f"{market}-c{int(lf)}",
                "style_id": f"{market}-s{int(st)}",
                "parent_id": f"{market}-sec-{sec}" if sec else f"{market}-s{int(st)}",
            }

    # 이력이 짧은 종목은 섹터 기반 폴백
    for s in syms:
        if s not in out:
            sec = sectors.get(s)
            tag = sec if sec else "other"
            out[s] = {
                "cluster_id": f"{market}-sec-{tag}",
                "style_id": f"{market}-s0",
                "parent_id": f"{market}-sec-{tag}",
            }
    return out


def _compute_pit_financial_features(
    fin_q: pd.DataFrame,
    fin_fy: pd.DataFrame | None,
    check_day: date,
    market: str,
) -> pd.DataFrame:
    """check_day 기준 90일 지연(미국은 filed <= check_day 추가) 시점 재무 지표를 종목별로 산출."""
    cutoff = check_day - timedelta(days=BACKTEST_LAG_DAYS)
    stale_cut = check_day - timedelta(days=STALE_DAYS)

    f = fin_q[fin_q["period_end"] <= cutoff]
    if market == "us":
        f = f[f["filed"].isna() | (f["filed"] <= check_day)]
    if f.empty:
        return pd.DataFrame(
            columns=[
                "symbol",
                "debt_ratio",
                "equity_nonpos",
                "loss_quarters",
                "roe",
                "op_margin",
                "margin_std",
                "pos_op_frac",
                "ni_ttm",
                "equity",
            ]
        )

    f = f.sort_values(["symbol", "period_end"], ascending=[True, False])
    # 최근 분기가 18개월 이내인 종목만 유지
    latest_pe = f.groupby("symbol")["period_end"].first()
    fresh_syms = latest_pe[latest_pe >= stale_cut].index
    f = f[f["symbol"].isin(fresh_syms)]

    # 연간 폴백 준비(국내 초기 시점 + 미국 20-F)
    fy_map: dict[str, tuple[float, float, float]] = {}
    if fin_fy is not None and not fin_fy.empty:
        fy_sub = fin_fy[fin_fy["period_end"] <= cutoff]
        if market == "us":
            fy_sub = fy_sub[fy_sub["filed"].isna() | (fy_sub["filed"] <= check_day)]
        fy_sub = fy_sub.sort_values(["symbol", "period_end"], ascending=[True, False]).drop_duplicates("symbol")
        fy_sub = fy_sub[fy_sub["period_end"] >= stale_cut]
        for r in fy_sub.itertuples(index=False):
            fy_map[r.symbol] = (r.revenue, r.op_income, r.net_income)

    rows = []
    for sym, g in f.groupby("symbol", sort=False):
        g8 = g.head(8)
        r0 = g8.iloc[0]
        eq = float(r0["equity"]) if pd.notna(r0["equity"]) else np.nan
        liab = float(r0["liabilities"]) if pd.notna(r0["liabilities"]) else np.nan
        eq_nonpos = bool(np.isfinite(eq) and eq <= 0)
        debt_ratio = (liab / eq) if (np.isfinite(eq) and eq > 0 and np.isfinite(liab)) else np.nan

        # 연속 영업적자 분기 수 (risk_score.py L65-68)
        ops = g8["op_income"].to_numpy(dtype=np.float64)
        if np.isnan(ops[0]):
            loss_q = np.nan
        else:
            streak = 0
            for v in ops:
                if np.isfinite(v) and v < 0:
                    streak += 1
                else:
                    break
            loss_q = float(streak)

        # TTM (최근 4분기, span 245~290일)
        rev_ttm = op_ttm = ni_ttm = np.nan
        if len(g8) >= 4:
            g4 = g8.iloc[:4]
            span = (g4.iloc[0]["period_end"] - g4.iloc[3]["period_end"]).days
            if TTM_SPAN_DAYS[0] <= span <= TTM_SPAN_DAYS[1]:
                if g4["revenue"].notna().all():
                    rev_ttm = float(g4["revenue"].sum())
                if g4["op_income"].notna().all():
                    op_ttm = float(g4["op_income"].sum())
                if g4["net_income"].notna().all():
                    ni_ttm = float(g4["net_income"].sum())

        # 미국 20-F 연간 폴백
        if np.isnan(ni_ttm) and sym in fy_map:
            fy_rev, fy_op, fy_ni = fy_map[sym]
            if np.isnan(rev_ttm) and pd.notna(fy_rev):
                rev_ttm = float(fy_rev)
            if np.isnan(op_ttm) and pd.notna(fy_op):
                op_ttm = float(fy_op)
            if pd.notna(fy_ni):
                ni_ttm = float(fy_ni)

        roe = (ni_ttm / eq) if (np.isfinite(ni_ttm) and np.isfinite(eq) and eq > 0) else np.nan
        op_margin = (op_ttm / rev_ttm) if (np.isfinite(op_ttm) and np.isfinite(rev_ttm) and rev_ttm > 0) else np.nan

        # 이익 안정성 (최근 4~8분기 분기 영업이익률 표준편차 & 흑자 분기 비율)
        revs_q = g8["revenue"].to_numpy(dtype=np.float64)
        valid_m = np.isfinite(ops) & np.isfinite(revs_q) & (revs_q > 0)
        if int(valid_m.sum()) >= 4:
            q_margins = np.clip(ops[valid_m] / revs_q[valid_m], -2.0, 2.0)
            margin_std = float(np.std(q_margins, ddof=1))
        else:
            margin_std = np.nan

        valid_op = ops[np.isfinite(ops)]
        pos_op_frac = float(np.mean(valid_op > 0)) if len(valid_op) >= 4 else np.nan

        rows.append(
            {
                "symbol": sym,
                "debt_ratio": debt_ratio,
                "equity_nonpos": eq_nonpos,
                "loss_quarters": loss_q,
                "roe": roe,
                "op_margin": op_margin,
                "margin_std": margin_std,
                "pos_op_frac": pos_op_frac,
                "ni_ttm": ni_ttm,
                "equity": eq,
            }
        )
    return pd.DataFrame(rows)


def build_pit_dataset(rebuild: bool = False) -> PitDataset:
    if CACHE_PATH.exists() and not rebuild:
        print(f"Loading cached PIT dataset from {CACHE_PATH}...")
        with CACHE_PATH.open("rb") as fp:
            return pickle.load(fp)

    print("1/5 Loading raw DART & SEC financials...")
    fin_kr_q, fin_kr_fy, kr_corp_map = _load_kr_financials()
    fin_us_q, fin_us_fy, us_dei, us_cik_map = _load_us_financials_and_dei()
    print(f"  KR fin rows: {len(fin_kr_q):,}, US fin rows: {len(fin_us_q):,}, US DEI rows: {len(us_dei):,}")

    print("2/5 Loading DB metadata, FX, sentiment, dilution disclosures...")
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, market, symbol, name, currency, asset_class, risk_bucket, is_etf, sector, leveraged "
            "FROM batch_instrument"
        )
        inst_by_id: dict[int, dict] = {}
        inst_meta: dict[tuple[str, str], dict] = {}
        for iid, m, sym, name, cur_, ac, rb, etf, sec, lev in cur.fetchall():
            meta = {
                "instrument_id": iid,
                "market": m,
                "symbol": sym,
                "name": name,
                "currency": cur_,
                "asset_class": ac,
                "risk_bucket": rb,
                "is_etf": bool(etf),
                "sector": sec,
                "leveraged": bool(lev),
            }
            inst_by_id[iid] = meta
            inst_meta[(m, sym)] = meta

        cur.execute("SELECT date, usdkrw FROM batch_fx_daily WHERE date <= '2026-01-10' ORDER BY date")
        fx_rows = cur.fetchall()
        cur.execute(
            "SELECT market, date, score_5d FROM batch_market_sentiment "
            "WHERE score_5d IS NOT NULL AND date <= '2026-01-10' ORDER BY date"
        )
        sent_rows = cur.fetchall()
        cur.execute(
            "SELECT i.market, i.symbol, d.filed_at, d.source_id "
            "FROM batch_disclosure d JOIN batch_instrument i ON i.id = d.instrument_id "
            "WHERE d.event_type = 'dilution' AND d.filed_at <= '2026-01-10'"
        )
        dil_rows = cur.fetchall()

        cals: dict[str, list[date]] = {}
        for m in ("kr", "us"):
            cur.execute(
                "SELECT date FROM batch_calendar WHERE market = %s AND date <= '2026-01-05' ORDER BY date",
                [m],
            )
            cals[m] = [r[0] for r in cur.fetchall()]

    fx_series = pd.Series({pd.Timestamp(d): float(v) for d, v in fx_rows}, dtype=float).sort_index()
    sent_df = pd.DataFrame(sent_rows, columns=["market", "date", "score_5d"])
    sent_by_m = {m: g.set_index("date")["score_5d"].sort_index() for m, g in sent_df.groupby("market")}
    dil_df = pd.DataFrame(dil_rows, columns=["market", "symbol", "filed_at", "source_id"]).drop_duplicates()
    if not dil_df.empty:
        dil_df["filed_at"] = pd.to_datetime(dil_df["filed_at"], utc=True).dt.date

    # 각 점검일·시장별 마지막 거래일(as_of) 계산
    check_as_of: dict[str, dict[date, date]] = {"kr": {}, "us": {}}
    for m in ("kr", "us"):
        cal_arr = cals[m]
        for d in ALL_CHECK_DAYS:
            idx = int(np.searchsorted(cal_arr, d, side="right")) - 1
            check_as_of[m][d] = cal_arr[max(idx, 0)]

    # 시장별로 전체 일봉을 한 번 올려 HAR·리스크·시총 계산 후, 백테스트에 필요한 종목 가격만 저장
    needed_price_cols: dict[str, pd.Series] = {}
    per_day_vol: dict[date, dict[tuple[str, str], float]] = {d: {} for d in ALL_CHECK_DAYS}
    per_day_p75: dict[date, dict[str, float]] = {d: {} for d in ALL_CHECK_DAYS}
    per_day_risk: dict[date, dict[tuple[str, str], dict]] = {d: {} for d in ALL_CHECK_DAYS}
    per_day_cluster: dict[date, dict[tuple[str, str], dict]] = {d: {} for d in ALL_CHECK_DAYS}
    per_day_cand_parts: dict[date, list[pd.DataFrame]] = {d: [] for d in ALL_CHECK_DAYS}

    benchmarks = {
        ("kr", INDEX_ETF["kr"]),
        ("kr", BOND_ETF["kr"]),
        ("us", INDEX_ETF["us"]),
        ("us", BOND_ETF["us"]),
    }

    for m in ("kr", "us"):
        print(f"3/5 Processing market={m} prices, walk-forward HAR, caps & financials...")
        cal = cals[m]
        cal_idx = pd.Index(cal, name="date")
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT p.instrument_id, p.date, p.close, p.volume, p.value "
                "FROM batch_price_daily p JOIN batch_instrument i ON i.id = p.instrument_id "
                "WHERE i.market = %s AND NOT i.leveraged AND p.close > 0 AND p.date <= '2026-01-05'",
                [m],
            )
            p_rows = cur.fetchall()

        df_p = pd.DataFrame(p_rows, columns=["iid", "date", "close", "volume", "value"])
        df_p["symbol"] = df_p["iid"].map(lambda i: inst_by_id[i]["symbol"])
        df_p["traded"] = df_p["volume"] > 0

        px_all = df_p.pivot(index="date", columns="symbol", values="close").reindex(cal_idx)
        val_all = df_p.pivot(index="date", columns="symbol", values="value").reindex(cal_idx).fillna(0.0)
        trd_all = (
            df_p[df_p["traded"]]
            .pivot(index="date", columns="symbol", values="close")
            .reindex(cal_idx)
        )
        del df_p, p_rows

        # HAR 입력 행렬(rv5, rv20, rv60, y) — 거래량 > 0 종가 기준
        px_trd = trd_all.to_numpy(dtype=np.float64)
        T, N = px_trd.shape
        syms = list(px_all.columns)
        r = np.full_like(px_trd, np.nan)
        r[1:] = np.log(px_trd[1:] / px_trd[:-1])
        r2 = np.where(np.isfinite(r), r * r, 0.0)
        ok = np.isfinite(r).astype(np.int32)
        cs_r2 = np.vstack([np.zeros((1, N)), np.cumsum(r2, axis=0)])
        cs_ok = np.vstack([np.zeros((1, N), dtype=np.int32), np.cumsum(ok, axis=0)])
        cs_trd = np.vstack([np.zeros((1, N), dtype=np.int32), np.cumsum(np.isfinite(px_trd).astype(np.int32), axis=0)])

        def _rolling_vol(win: int, min_valid: int) -> np.ndarray:
            out = np.full((T, N), np.nan)
            s_r2 = cs_r2[win:] - cs_r2[:-win]
            s_ok = cs_ok[win:] - cs_ok[:-win]
            valid = s_ok >= min_valid
            with np.errstate(divide="ignore", invalid="ignore"):
                v = np.sqrt(252.0 / np.where(valid, s_ok, 1) * s_r2)
            out[win - 1 :] = np.where(valid, v, np.nan)
            return out

        rv5 = _rolling_vol(5, math.ceil(0.75 * 5))
        rv20 = _rolling_vol(20, math.ceil(0.75 * 20))
        rv60 = _rolling_vol(60, math.ceil(0.75 * 60))

        y = np.full((T, N), np.nan)
        s_r2_y = cs_r2[HORIZON + 1 :] - cs_r2[1 : T - HORIZON + 1]
        s_ok_y = cs_ok[HORIZON + 1 :] - cs_ok[1 : T - HORIZON + 1]
        valid_y = s_ok_y >= Y_MIN_VALID
        with np.errstate(divide="ignore", invalid="ignore"):
            vy = np.sqrt(252.0 / np.where(valid_y, s_ok_y, 1) * s_r2_y)
        y[: T - HORIZON] = np.where(valid_y, vy, np.nan)

        # 시총 복원
        caps_by_day = (
            _compute_kr_caps(px_all, check_as_of[m])
            if m == "kr"
            else _compute_us_caps(px_all, us_dei, check_as_of[m])
        )

        # 원화 환산 가격(군집 계산용)
        px_ts = px_all.copy()
        px_ts.index = pd.to_datetime(px_ts.index)
        if m == "us":
            fx_aligned = fx_series.reindex(px_ts.index).ffill().bfill()
            px_krw_all = px_ts.mul(fx_aligned, axis=0)
        else:
            px_krw_all = px_ts

        # 메타 배열
        is_etf_arr = np.array([inst_meta[(m, s)]["is_etf"] for s in syms], dtype=bool)
        sector_map = {s: inst_meta[(m, s)]["sector"] for s in syms}
        issuer_map = {
            s: (kr_corp_map.get(s, s) if m == "kr" else us_cik_map.get(s, s))
            for s in syms
        }
        dil_m = dil_df[dil_df["market"] == m]
        fin_q_m = fin_kr_q if m == "kr" else fin_us_q
        fin_fy_m = fin_kr_fy if m == "kr" else fin_us_fy

        # 백테스트에서 후보·벤치마크·편중시작으로 쓰일 종목 집합
        keep_syms: set[str] = {s for mk, s in (benchmarks | CONC_TICKERS) if mk == m}

        val_np = val_all.to_numpy(dtype=np.float64)
        date_to_idx = {d: i for i, d in enumerate(cal)}

        for chk_day in ALL_CHECK_DAYS:
            mkt_day = check_as_of[m][chk_day]
            t_idx = date_to_idx[mkt_day]
            fx_now = float(fx_series.loc[: pd.Timestamp(chk_day)].iloc[-1])

            # 1) 워크포워드 HAR 예측
            sigma_arr = _fit_predict_har(rv5, rv20, rv60, y, t_idx)
            stock_sigmas = sigma_arr[(~is_etf_arr) & np.isfinite(sigma_arr) & (sigma_arr > 0)]
            per_day_p75[chk_day][m] = float(np.percentile(stock_sigmas, 75)) if len(stock_sigmas) else 0.35

            # 2) 가격 기반 위험·유동성·60일선 이탈
            n_days_arr = cs_trd[t_idx + 1]
            insufficient_arr = n_days_arr < MIN_TRADING_DAYS
            suspended_arr = ~np.isfinite(px_trd[t_idx])

            lo_liq = max(0, t_idx - LIQUIDITY_DAYS + 1)
            value60_arr = np.mean(val_np[lo_liq : t_idx + 1], axis=0)
            liq_arr = np.log1p(np.maximum(value60_arr, 0.0))

            # 252 유효 거래일 최대 낙폭 & 60일선 최근 10일 이탈
            dd_arr = np.full(N, np.nan)
            ma_break_arr = np.zeros(N, dtype=bool)
            # 최근 400캘린더 행만 잘라서 계산(252거래일 커버)
            lo_dd = max(0, t_idx - 420)
            sub_trd = px_trd[lo_dd : t_idx + 1]
            for j in range(N):
                if insufficient_arr[j]:
                    continue
                col_v = sub_trd[:, j]
                nz = col_v[np.isfinite(col_v)]
                if len(nz) >= 2:
                    w252 = nz[-DRAWDOWN_DAYS:]
                    peaks = np.maximum.accumulate(w252)
                    dd_arr[j] = float(np.max(1.0 - w252 / peaks))
                if len(nz) >= 70:
                    w70 = nz[-70:]
                    # 단순 60일 이동평균
                    cs = np.concatenate([[0.0], np.cumsum(w70)])
                    ma60 = (cs[60:] - cs[:-60]) / 60.0
                    diff = w70[59:] - ma60  # 길이 11 (t-10..t)
                    if diff[-1] < 0 and np.max(diff[:-1]) >= 0:
                        ma_break_arr[j] = True

            # 3) 희석성 공시 건수(최근 365일)
            d_cut = mkt_day - timedelta(days=DILUTION_DAYS)
            dil_sub = dil_m[(dil_m["filed_at"] > d_cut) & (dil_m["filed_at"] <= mkt_day)]
            dil_cnt = dil_sub.groupby("symbol")["source_id"].nunique().to_dict()

            # 4) 시점 재무 지표
            fin_df = _compute_pit_financial_features(fin_q_m, fin_fy_m, chk_day, m)

            # 5) 시총 + 발행사 합산 시총(issuer_cap)
            cap_local = caps_by_day[chk_day].reindex(syms)
            cap_krw = cap_local * (fx_now if m == "us" else 1.0)

            base = pd.DataFrame(
                {
                    "market": m,
                    "symbol": syms,
                    "sector": [sector_map[s] for s in syms],
                    "issuer_id": [issuer_map[s] for s in syms],
                    "is_etf": is_etf_arr,
                    "n_days": n_days_arr,
                    "insufficient": insufficient_arr,
                    "suspended": suspended_arr,
                    "sigma_ann": sigma_arr,
                    "drawdown": dd_arr,
                    "value60": value60_arr,
                    "liquidity": liq_arr,
                    "ma_breakdown": ma_break_arr,
                    "dilution_365": [int(dil_cnt.get(s, 0)) for s in syms],
                    "cap_local": cap_local.to_numpy(dtype=np.float64),
                    "cap_krw": cap_krw.to_numpy(dtype=np.float64),
                }
            )
            base = base.merge(fin_df, on="symbol", how="left")
            base["equity_nonpos"] = base["equity_nonpos"].astype("boolean").fillna(False).to_numpy(dtype=bool)

            # 발행사 합산 시총(현지 통화, PER/PBR·E/P·B/M 분모)
            iss_sum = base.groupby("issuer_id")["cap_local"].transform("sum")
            iss_ok = base.groupby("issuer_id")["cap_local"].transform(lambda s: s.notna().all())
            base["issuer_cap"] = np.where(iss_ok & (iss_sum > 0), iss_sum, np.nan)
            base["ep"] = np.where(
                base["ni_ttm"].notna() & (base["issuer_cap"] > 0),
                base["ni_ttm"] / base["issuer_cap"],
                np.nan,
            )
            base["bm"] = np.where(
                (base["equity"] > 0) & (base["issuer_cap"] > 0),
                base["equity"] / base["issuer_cap"],
                np.nan,
            )

            # 6) risk_score.py와 동일한 갈래별 백분위 & 총점
            ok_mask = ~base["insufficient"]
            stk_mask = ok_mask & (~base["is_etf"])
            base["s_vol"] = _pct_series(base["sigma_ann"].where(ok_mask))
            base["s_drawdown"] = _pct_series(base["drawdown"].where(ok_mask))
            base["s_liquidity"] = _pct_series((-base["liquidity"]).where(ok_mask))

            is_fin = base["sector"].eq("금융")
            s_debt = pd.Series(np.nan, index=base.index, dtype=float)
            s_loss = pd.Series(np.nan, index=base.index, dtype=float)
            for fin_flag in (False, True):
                grp = stk_mask & (is_fin == fin_flag)
                if not grp.any():
                    continue
                d_raw = base["debt_ratio"].where(~base["equity_nonpos"], np.inf).where(grp)
                d_pct = _pct_series(d_raw)
                d_pct = d_pct.where(~(grp & base["equity_nonpos"]), 100.0)
                s_debt.loc[grp] = d_pct.loc[grp]
                l_pct = _pct_series(base["loss_quarters"].where(grp), average=True)
                s_loss.loc[grp] = l_pct.loc[grp]

            base["s_financial"] = pd.concat([s_debt, s_loss], axis=1).mean(axis=1)
            p0, p1, p2 = DILUTION_PENALTY[m]
            base["s_event"] = np.where(
                stk_mask,
                np.where(base["dilution_365"] >= 2, p2, np.where(base["dilution_365"] == 1, p1, p0)),
                np.nan,
            )
            branch_mean = base[["s_vol", "s_drawdown", "s_liquidity", "s_financial"]].mean(axis=1)
            base["risk_total"] = np.minimum(100.0, branch_mean + base["s_event"].fillna(0.0))

            # 7) 유동성 상위 50% + 시총 유효 종목(최대 상위 300개)에 시점 군집 부여
            eligible = (
                (~base["is_etf"])
                & (~base["insufficient"])
                & (~base["suspended"])
                & (base["n_days"] >= 120)
                & (base["cap_krw"].notna())
                & (base["cap_krw"] > 0)
            )
            val_med = float(base.loc[eligible, "value60"].median()) if eligible.any() else 0.0
            liquid = eligible & (base["value60"] >= val_med)
            cand = base[liquid].sort_values("cap_krw", ascending=False).head(300).copy()

            cl_map = _build_pit_clusters(
                px_krw_all[list(cand["symbol"])],
                sector_map,
                m,
                pd.Timestamp(mkt_day),
            )
            cand["cluster_id"] = cand["symbol"].map(lambda s: cl_map[s]["cluster_id"])
            cand["style_id"] = cand["symbol"].map(lambda s: cl_map[s]["style_id"])
            cand["parent_id"] = cand["symbol"].map(lambda s: cl_map[s]["parent_id"])

            keep_syms.update(cand["symbol"])
            per_day_cand_parts[chk_day].append(cand)

            # 저장용 사전: 후보 + 벤치마크 + 편중 시작 종목
            save_syms = set(cand["symbol"]) | {s for mk, s in (benchmarks | CONC_TICKERS) if mk == m}
            sub_save = base[base["symbol"].isin(save_syms)]
            for r in sub_save.itertuples(index=False):
                k = (m, r.symbol)
                if pd.notna(r.sigma_ann) and r.sigma_ann > 0:
                    per_day_vol[chk_day][k] = float(r.sigma_ann)
                per_day_risk[chk_day][k] = {
                    "total": None if pd.isna(r.risk_total) else float(r.risk_total),
                    "s_vol": None if pd.isna(r.s_vol) else float(r.s_vol),
                    "s_drawdown": None if pd.isna(r.s_drawdown) else float(r.s_drawdown),
                    "s_liquidity": None if pd.isna(r.s_liquidity) else float(r.s_liquidity),
                    "s_financial": None if pd.isna(r.s_financial) else float(r.s_financial),
                    "s_event": None if pd.isna(r.s_event) else float(r.s_event),
                    "suspended": bool(r.suspended),
                    "insufficient": bool(r.insufficient),
                }
            for s, info in cl_map.items():
                per_day_cluster[chk_day][(m, s)] = info

        print(f"  market={m}: keeping {len(keep_syms)} symbols for price matrix")
        for s in sorted(keep_syms):
            if s in px_all.columns:
                needed_price_cols[f"{m}:{s}"] = px_all[s]

    print("4/5 Building unified KRW price matrix and DaySnapshots...")
    prices_local = pd.DataFrame(needed_price_cols)
    prices_local.index = pd.to_datetime(prices_local.index)
    prices_local = prices_local.sort_index()

    full_idx = prices_local.index.union(fx_series.index).sort_values()
    fx_ff = fx_series.reindex(full_idx).ffill().bfill()
    local_ff = prices_local.reindex(full_idx).ffill()
    krw_cols = {}
    for col in local_ff.columns:
        krw_cols[col] = local_ff[col] * fx_ff if col.startswith("us:") else local_ff[col]
    krw_cols["cash:KRW"] = pd.Series(1.0, index=full_idx)
    krw_cols["cash:USD"] = fx_ff
    prices_krw = pd.DataFrame(krw_cols, index=full_idx)

    snapshots: dict[date, PitDaySnapshot] = {}
    for chk_day in ALL_CHECK_DAYS:
        scores: dict[str, float] = {}
        for m in ("kr", "us"):
            s = sent_by_m.get(m)
            if s is not None:
                sub = s[s.index <= check_as_of[m][chk_day]]
                if not sub.empty:
                    scores[m] = float(sub.iloc[-1])
        cand_df = pd.concat(per_day_cand_parts[chk_day], ignore_index=True)
        snapshots[chk_day] = PitDaySnapshot(
            day=chk_day,
            as_of={"kr": check_as_of["kr"][chk_day], "us": check_as_of["us"][chk_day]},
            vol=per_day_vol[chk_day],
            p75=per_day_p75[chk_day],
            risk=per_day_risk[chk_day],
            cluster=per_day_cluster[chk_day],
            cand_df=cand_df,
            scores=scores,
        )

    ds = PitDataset(
        inst_meta=inst_meta,
        prices_local=prices_local,
        prices_krw=prices_krw,
        fx_series=fx_series,
        snapshots=snapshots,
    )
    print(f"5/5 Saving PIT cache to {CACHE_PATH}...")
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CACHE_PATH.open("wb") as fp:
        pickle.dump(ds, fp, protocol=pickle.HIGHEST_PROTOCOL)
    print(f"Done! {len(snapshots)} snapshots, {prices_krw.shape[1]} price columns.")
    return ds


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    build_pit_dataset(rebuild=args.rebuild)
