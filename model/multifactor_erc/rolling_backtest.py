"""다중 시작일 3년 롤링 백테스트(JMC-93): baseline vs core vs hybrid vs stock.

설계·계획서: docs/superpowers/plans/2026-12-20-multifactor-erc-backtest.md 2~3절.
data/sim/inputs/ 42개 점검일(2020-01-02 ~ 2026-11-02)과 PostgreSQL 일봉·환율·심리지수를 메모리에 한 번 올려
24개 롤링 3년 시작일 × 4전략 × 3성향(왕복 거래비용 0.25%)을 공정 비교한다.

사용법:
    .venv/Scripts/python.exe model/multifactor_erc/rolling_backtest.py
"""
from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "pipelines" / "collect"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import load_env  # noqa: E402
from erc import erc_weights, safe_concentrate, split_by_weights  # noqa: E402
from risk.allocation import (  # noqa: E402
    applied_allocation,
    asset_group,
    blended_f,
    market_shares,
    stock_shift,
)
from risk.calc import (  # noqa: E402
    TOL,
    correlation,
    fx_adjusted_sigma,
    group_risk_share,
    portfolio_risk,
    realized_vol,
    weekly_log_returns,
)
from risk.curation import (  # noqa: E402
    bundle_card,
    held_exclusions,
    joint_corr,
    rec_risk_score,
    select,
    slots,
    split,
)
def fallback_group(asset: dict) -> tuple[str, str | None]:
    if "cash_currency" not in asset and not asset["is_etf"]:
        if asset.get("sector"):
            return f"{asset['market']}-sector-{asset['sector']}", asset["sector"]
        return f"{asset['market']}-solo-{asset['symbol']}", asset.get("name")
    return f"asset-{asset.get('asset_class') or 'other'}", None
from risk.performance import drawdown_periods, stats  # noqa: E402
from risk.profiles import (  # noqa: E402
    BOND_ETF,
    CALM_LOOKBACK,
    CALM_WINDOW,
    INDEX_ETF,
    PROFILES,
    TEMPLATES,
    Profile,
)
from risk.proposal import Step, concentrate, grow, to_quantities, trim  # noqa: E402
from selection import (  # noqa: E402
    DILUTION_HARD_CUT,
    FINANCIAL_HARD_CUT,
    TOP_CAP_N,
    filter_investable_pool,
    rec_risk_clean,
    select_diversified,
)

INPUTS_DIR = ROOT / "data" / "sim" / "inputs"
OUT_DIR = Path(__file__).resolve().parent / "out"
STRATEGIES = ("baseline", "core", "hybrid", "stock")
PROFILES_ORDER = ("stable", "neutral", "aggressive")
# 3년 보유 = 2개월 격자 18구간(시작일 k → 종료일 k + 18)
HORIZON_STEPS = 18
# 왕복 거래비용 0.25% → 편도 0.125%
ONE_WAY_FEE = 0.00125
HYBRID_CORE_RATIO = 0.70
HYBRID_MAX_CARDS = 4
STOCK_MAX_CARDS = 8
WINDOW_DAYS = 160 * 7  # 160주


def connect():
    e = load_env()
    return psycopg.connect(
        host="127.0.0.1",
        port=e.get("POSTGRES_PORT", "5432"),
        dbname=e["POSTGRES_DB"],
        user=e["POSTGRES_USER"],
        password=e["POSTGRES_PASSWORD"],
        connect_timeout=10,
    )


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"symbol": str}, keep_default_na=False, na_values=[""])


@dataclass
class DaySnapshot:
    day: date
    as_of: dict[str, date]
    vol: dict[tuple[str, str], float]
    p75: dict[str, float]
    risk: dict[tuple[str, str], dict]
    rec: dict[tuple[str, str], dict]
    cluster: dict[tuple[str, str], dict]
    cand_df: pd.DataFrame  # cluster_candidate + risk + rec + cluster + style_id
    style_of_parent: dict[str, str]
    scores: dict[str, float]  # market sentiment score_5d


@dataclass
class MarketData:
    inst_meta: dict[tuple[str, str], dict]
    prices_local: pd.DataFrame  # index=Timestamp, columns=("kr:005930", ...)
    prices_krw: pd.DataFrame  # index=Timestamp, columns=("kr:005930", ..., "cash:KRW", "cash:USD")
    fx_series: pd.Series  # index=Timestamp, usdkrw
    days: list[DaySnapshot]


def load_all_data() -> MarketData:
    folders = sorted(f for f in INPUTS_DIR.iterdir() if (f / "manifest.json").exists())
    # 먼저 모든 점검일 파일과 필요한 종목 키 수집
    needed_keys: set[tuple[str, str]] = {
        *(("kr", s) for s in (INDEX_ETF["kr"], BOND_ETF["kr"])),
        *(("us", s) for s in (INDEX_ETF["us"], BOND_ETF["us"])),
    }
    raw_days = []
    for folder in folders:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        d = date.fromisoformat(man["day"])
        as_of = {m: date.fromisoformat(v) for m, v in man["as_of"].items()}
        vol_df = _read_csv(folder / "vol_forecast.csv")
        risk_df = _read_csv(folder / "risk_score.csv")
        rec_df = _read_csv(folder / "recommend_score.csv")
        cl_df = _read_csv(folder / "cluster.csv")
        cm_df = _read_csv(folder / "cluster_meta.csv")
        cc_df = _read_csv(folder / "cluster_candidate.csv")

        for df_ in (cc_df,):
            needed_keys.update(zip(df_["market"], df_["symbol"]))
        raw_days.append((d, as_of, vol_df, risk_df, rec_df, cl_df, cm_df, cc_df))

    # DB에서 종목 메타, 환율, 심리, 필요한 종목 일봉만 일괄 로드
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, market, symbol, name, currency, asset_class, risk_bucket, is_etf, sector "
            "FROM batch_instrument"
        )
        inst_by_id = {}
        inst_meta = {}
        id_of = {}
        for iid, m, sym, name, cur_, ac, rb, etf, sec in cur.fetchall():
            meta = {"instrument_id": iid, "market": m, "symbol": sym, "name": name, "currency": cur_,
                    "asset_class": ac, "risk_bucket": rb, "is_etf": bool(etf), "sector": sec}
            inst_by_id[iid] = meta
            inst_meta[(m, sym)] = meta
            id_of[(m, sym)] = iid

        # 시총 상위 200·대표 후보로 나올 수 있는 cluster 종목도 모두 포함
        for _, _, _, _, _, cl_df, _, _ in raw_days:
            top_cl = cl_df[cl_df["cap_krw"].notna()].sort_values("cap_krw", ascending=False)
            for m, g in top_cl.groupby("market"):
                needed_keys.update(zip(g["market"].head(250), g["symbol"].head(250)))

        need_ids = [id_of[k] for k in needed_keys if k in id_of]
        print(f"Loading prices for {len(need_ids)} instruments across {len(raw_days)} check days...")
        cur.execute(
            "SELECT instrument_id, date, close FROM batch_price_daily "
            "WHERE instrument_id = ANY(%s) AND close > 0",
            [need_ids],
        )
        p_rows = cur.fetchall()
        cur.execute("SELECT date, usdkrw FROM batch_fx_daily ORDER BY date")
        fx_rows = cur.fetchall()
        cur.execute("SELECT market, date, score_5d FROM batch_market_sentiment WHERE score_5d IS NOT NULL ORDER BY date")
        sent_rows = cur.fetchall()

    fx_series = pd.Series({pd.Timestamp(d): float(v) for d, v in fx_rows}, dtype=float).sort_index()
    sent_df = pd.DataFrame(sent_rows, columns=["market", "date", "score_5d"])
    sent_by_m = {
        m: g.set_index("date")["score_5d"].sort_index() for m, g in sent_df.groupby("market")
    }

    p_df = pd.DataFrame(p_rows, columns=["iid", "date", "close"])
    p_df["key"] = p_df["iid"].map(lambda i: f"{inst_by_id[i]['market']}:{inst_by_id[i]['symbol']}")
    prices_local = p_df.pivot(index="date", columns="key", values="close")
    prices_local.index = pd.to_datetime(prices_local.index)
    prices_local = prices_local.sort_index()

    full_idx = prices_local.index.union(fx_series.index).sort_values()
    fx_ff = fx_series.reindex(full_idx).ffill()
    local_ff = prices_local.reindex(full_idx).ffill()
    krw_cols = {}
    for col in local_ff.columns:
        krw_cols[col] = local_ff[col] * fx_ff if col.startswith("us:") else local_ff[col]
    krw_cols["cash:KRW"] = pd.Series(1.0, index=full_idx)
    krw_cols["cash:USD"] = fx_ff
    prices_krw = pd.DataFrame(krw_cols, index=full_idx)

    # 점검일별 스냅샷 조립
    snapshots: list[DaySnapshot] = []
    for d, as_of, vol_df, risk_df, rec_df, cl_df, cm_df, cc_df in raw_days:
        vol_map = {(r.market, r.symbol): float(r.sigma_ann) for r in vol_df.itertuples(index=False)}
        p75 = {m: float(np.percentile(g["sigma_ann"].to_numpy(dtype=float), 75)) for m, g in vol_df.groupby("market")}

        risk_df["suspended"] = risk_df["suspended"].astype(str) == "True"
        risk_df["insufficient"] = risk_df["insufficient"].astype(str) == "True"
        risk_map = {
            (r.market, r.symbol): {
                "total": None if pd.isna(r.total) else float(r.total),
                "s_drawdown": None if pd.isna(r.s_drawdown) else float(r.s_drawdown),
                "s_liquidity": None if pd.isna(r.s_liquidity) else float(r.s_liquidity),
                "s_financial": None if pd.isna(r.s_financial) else float(r.s_financial),
                "s_event": None if pd.isna(r.s_event) else float(r.s_event),
                "suspended": bool(r.suspended),
                "insufficient": bool(r.insufficient),
            }
            for r in risk_df.itertuples(index=False)
        }
        rec_map = {
            (r.market, r.symbol): {
                "total": None if pd.isna(r.total) else float(r.total),
                "s_trend": None if pd.isna(r.s_trend) else float(r.s_trend),
                "s_momentum": None if pd.isna(r.s_momentum) else float(r.s_momentum),
                "s_earnings": None if pd.isna(r.s_earnings) else float(r.s_earnings),
                "s_value": None if pd.isna(r.s_value) else float(r.s_value),
                "situations": "" if pd.isna(r.situations) else str(r.situations),
            }
            for r in rec_df.itertuples(index=False)
        }
        style_of_parent = {
            r.node_id: r.parent_id
            for r in cm_df[cm_df["kind"] == "parent"].itertuples(index=False)
            if pd.notna(r.parent_id)
        }
        cl_map = {
            (r.market, r.symbol): {
                "cluster_id": r.cluster_id,
                "parent_id": None if pd.isna(r.parent_id) else r.parent_id,
                "style_id": style_of_parent.get(r.parent_id) if pd.notna(r.parent_id) else None,
                "cap_krw": None if pd.isna(r.cap_krw) else float(r.cap_krw),
                "role": r.role,
            }
            for r in cl_df.itertuples(index=False)
        }

        # 후보 조인 테이블 (cluster_candidate ∩ risk ∩ rec ∩ cluster)
        cand = cc_df[["market", "symbol", "cluster_id"]].merge(
            cl_df[["market", "symbol", "parent_id", "cap_krw"]], on=["market", "symbol"], how="left"
        ).merge(
            risk_df[["market", "symbol", "total", "s_drawdown", "s_liquidity", "s_financial", "s_event", "suspended", "insufficient"]]
            .rename(columns={"total": "risk_total"}),
            on=["market", "symbol"], how="left",
        ).merge(
            rec_df[["market", "symbol", "total", "s_trend", "s_momentum", "s_earnings", "s_value", "situations"]]
            .rename(columns={"total": "rec_total"}),
            on=["market", "symbol"], how="left",
        )
        cand["style_id"] = cand["parent_id"].map(style_of_parent)

        # 심리 지수: 각 시장 as_of 이하 최신 score_5d
        scores = {}
        for m in ("kr", "us"):
            s = sent_by_m[m]
            sub = s[s.index <= as_of[m]]
            if len(sub):
                scores[m] = float(sub.iloc[-1])

        snapshots.append(DaySnapshot(d, as_of, vol_map, p75, risk_map, rec_map, cl_map, cand, style_of_parent, scores))

    return MarketData(inst_meta, prices_local, prices_krw, fx_series, snapshots)


class WeeklyCache:
    """(key, as_of) 주간 로그수익률과 FX 변동성 캐시."""

    def __init__(self, md: MarketData):
        self.md = md
        self._wret: dict[tuple[str, date], pd.Series] = {}
        self._fx: dict[date, tuple[float, pd.Series, float]] = {}
        self._calm: dict[date, float | None] = {}

    def fx(self, until: date) -> tuple[float, pd.Series, float]:
        if until not in self._fx:
            end = pd.Timestamp(until)
            s = self.md.fx_series.loc[:end]
            last_dt = s.index[-1]
            sub = s.loc[last_dt - pd.Timedelta(days=WINDOW_DAYS):last_dt]
            self._fx[until] = (float(s.iloc[-1]), weekly_log_returns(sub), realized_vol(sub))
        return self._fx[until]

    def weekly_krw(self, market: str, symbol: str, as_of: date) -> pd.Series:
        key = f"{market}:{symbol}"
        ck = (key, as_of)
        if ck not in self._wret:
            if key not in self.md.prices_local.columns:
                self._wret[ck] = pd.Series(dtype=float)
            else:
                end = pd.Timestamp(as_of)
                col = self.md.prices_local[key].loc[end - pd.Timedelta(days=WINDOW_DAYS):end].dropna()
                local = weekly_log_returns(col) if len(col) else pd.Series(dtype=float)
                if market == "us":
                    _, fx_ret, _ = self.fx(as_of)
                    self._wret[ck] = (local + fx_ret).dropna()
                else:
                    self._wret[ck] = local
        return self._wret[ck]

    def weekly_local(self, market: str, symbol: str, as_of: date) -> pd.Series:
        key = f"{market}:{symbol}"
        ck = (f"loc:{key}", as_of)
        if ck not in self._wret:
            if key not in self.md.prices_local.columns:
                self._wret[ck] = pd.Series(dtype=float)
            else:
                end = pd.Timestamp(as_of)
                col = self.md.prices_local[key].loc[end - pd.Timedelta(days=WINDOW_DAYS):end].dropna()
                self._wret[ck] = weekly_log_returns(col) if len(col) else pd.Series(dtype=float)
        return self._wret[ck]

    def calm_us(self, us_as_of: date) -> float | None:
        if us_as_of not in self._calm:
            key = f"us:{INDEX_ETF['us']}"
            s = self.md.prices_local[key].loc[:pd.Timestamp(us_as_of)].dropna()
            need = CALM_LOOKBACK + CALM_WINDOW + 1
            if len(s) < need:
                self._calm[us_as_of] = None
            else:
                vol = np.log(s.iloc[-need:]).diff().rolling(CALM_WINDOW).std().dropna()
                cur, normal = float(vol.iloc[-1]), float(vol.iloc[-CALM_LOOKBACK - 1:-1].median())
                self._calm[us_as_of] = (normal / cur) if cur > 0 else None
        return self._calm[us_as_of]


def _eval_asset(md: MarketData, wc: WeeklyCache, snap: DaySnapshot, h: dict) -> tuple[dict, pd.Series] | None:
    if "cash_currency" in h:
        ccy = h["cash_currency"]
        if ccy == "KRW":
            a = {"cash_currency": "KRW", "currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None,
                 "quantity": float(h["quantity"]), "value_krw": float(h["quantity"]), "sigma": 0.0}
            return a, pd.Series(dtype=float)
        usdkrw, fx_ret, fx_vol = wc.fx(snap.as_of["us"])
        a = {"cash_currency": "USD", "currency": "USD", "asset_class": "cash", "is_etf": False, "sector": None,
             "quantity": float(h["quantity"]), "value_krw": float(h["quantity"]) * usdkrw, "sigma": fx_vol}
        return a, fx_ret

    m, sym = h["market"], h["symbol"]
    meta = md.inst_meta.get((m, sym))
    key = f"{m}:{sym}"
    if meta is None or key not in md.prices_local.columns:
        return None
    end = pd.Timestamp(snap.as_of[m])
    s = md.prices_local[key].loc[end - pd.Timedelta(days=365):end].dropna()
    if s.empty:
        return None
    price = float(s.iloc[-1])
    sigma = snap.vol.get((m, sym), snap.p75[m])
    krw_ret = wc.weekly_krw(m, sym, snap.as_of[m])
    if m == "us":
        usdkrw, _, _ = wc.fx(snap.as_of["us"])
        local_ret = wc.weekly_local(m, sym, snap.as_of[m])
        sigma = fx_adjusted_sigma(sigma, local_ret, krw_ret)
        val = price * float(h["quantity"]) * usdkrw
    else:
        val = price * float(h["quantity"])
    a = {
        **meta, "price": price, "quantity": float(h["quantity"]), "value_krw": val, "sigma": float(sigma),
    }
    return a, krw_ret


@dataclass(frozen=True)
class _SlotCand:
    market: str
    symbol: str
    cluster_id: str
    branch: str
    cap_krw: float | None
    held: bool


def _baseline_ranked(snap: DaySnapshot, profile: Profile, held_groups: set[str], held_assets: set[tuple[str, str]]):
    """현행 JMC-89: (시장, 스타일) 칸별 시총 1등, 보유 대표가 있으면 칸 닫기."""
    pool = []
    seen = set()
    for r in snap.cand_df.itertuples(index=False):
        k = (r.market, r.symbol)
        seen.add(k)
        held = k in held_assets
        if r.cluster_id in held_groups and not held:
            continue
        branch = r.style_id if pd.notna(r.style_id) else (r.parent_id if pd.notna(r.parent_id) else r.cluster_id)
        cap = None if pd.isna(r.cap_krw) else float(r.cap_krw)
        if held:
            pool.append(_SlotCand(r.market, r.symbol, r.cluster_id, branch, cap, True))
            continue
        if bool(r.suspended) or bool(r.insufficient) or pd.isna(r.risk_total) or pd.isna(r.rec_total):
            continue
        sit = "" if pd.isna(r.situations) else str(r.situations)
        if "ma_breakdown" in sit.split(","):
            continue
        rr = rec_risk_score(
            None if pd.isna(r.s_drawdown) else float(r.s_drawdown),
            None if pd.isna(r.s_liquidity) else float(r.s_liquidity),
            None if pd.isna(r.s_financial) else float(r.s_financial),
            None if pd.isna(r.s_event) else float(r.s_event),
        )
        if rr is None or rr > profile.rec_risk_cap:
            continue
        pool.append(_SlotCand(r.market, r.symbol, r.cluster_id, branch, cap, False))
    # 후보 표에서 빠진 보유 종목도 군집 행에서 읽어 대표 판정에 남긴다(MR 95 반영)
    for k in held_assets - seen:
        cl = snap.cluster.get(k)
        if cl and cl["cap_krw"] is not None:
            branch = cl["style_id"] or cl["parent_id"] or cl["cluster_id"]
            pool.append(_SlotCand(k[0], k[1], cl["cluster_id"], branch, cl["cap_krw"], True))
    return slots(pool)


def _group_id(snap: DaySnapshot, asset: dict) -> str:
    if "cash_currency" in asset:
        return fallback_group(asset)[0]
    cl = snap.cluster.get((asset["market"], asset["symbol"]))
    if cl:
        return cl["cluster_id"]
    return fallback_group(asset)[0]


def _is_risky(snap: DaySnapshot, asset: dict, profile: Profile, clean: bool) -> bool:
    if "market" not in asset or asset.get("is_etf"):
        return False
    r = snap.risk.get((asset["market"], asset["symbol"]))
    if r is None:
        return False
    if r["suspended"] or r["insufficient"]:
        return True
    if clean:
        if (r["s_event"] or 0.0) >= DILUTION_HARD_CUT - 1e-9:
            return True
        if r["s_financial"] is not None and r["s_financial"] >= FINANCIAL_HARD_CUT:
            return True
        rr = rec_risk_clean(r["s_drawdown"], r["s_financial"], r["s_event"])
    else:
        rr = rec_risk_score(r["s_drawdown"], r["s_liquidity"], r["s_financial"], r["s_event"])
    return rr is not None and rr > profile.rec_risk_cap


def _rebalance_step(
    md: MarketData,
    wc: WeeklyCache,
    snap: DaySnapshot,
    holdings: list[dict],
    profile_key: str,
    prev: dict[tuple[str, str], float] | None,
    strategy: str,
    one_way_fee: float,
) -> tuple[list[dict], dict[tuple[str, str], float] | None, float]:
    """한 점검일의 조정안 계산 + 거래비용 차감 반영. (새 보유, 새 prev, 거래액 합) 반환."""
    profile = PROFILES[profile_key]
    base = dict(TEMPLATES[profile_key])
    evaled = [_eval_asset(md, wc, snap, h) for h in holdings]
    evaled = [x for x in evaled if x is not None]
    assets = [a for a, _ in evaled]
    rets_list = [r for _, r in evaled]

    values = np.array([a["value_krw"] for a in assets], dtype=float)
    total = float(values.sum())
    if total <= TOL:
        return holdings, prev, 0.0

    # 원화 현금 칸 확보
    cash = next((n for n, a in enumerate(assets) if a.get("cash_currency") == "KRW"), None)
    if cash is None:
        virtual = {"cash_currency": "KRW", "currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None,
                   "quantity": 0.0, "value_krw": 0.0, "sigma": 0.0}
        assets.append(virtual)
        rets_list.append(pd.Series(dtype=float))
        values = np.append(values, 0.0)
        cash = len(assets) - 1

    sigmas = np.array([a["sigma"] for a in assets], dtype=float)
    returns = pd.concat(rets_list, axis=1, keys=range(len(rets_list)))
    corr = correlation(returns)
    ids = [_group_id(snap, a) for a in assets]
    groups = [asset_group(a) for a in assets]
    n0 = len(assets)

    shares = market_shares(assets)
    calm = wc.calm_us(snap.as_of["us"]) if shares["us"] > 0 and "us" in snap.scores else None
    applied = applied_allocation(base, stock_shift(snap.scores, shares, calm))
    before = portfolio_risk(values / total, sigmas, corr, total)

    clean_mode = strategy != "baseline"
    risky_idx = [n for n, a in enumerate(assets) if _is_risky(snap, a, profile, clean=clean_mode)]
    growable = [n for n in range(len(assets)) if n not in set(risky_idx)]
    prev_cells = None if prev is None else {
        n: prev[(a["market"], a["symbol"])] for n, a in enumerate(assets)
        if "market" in a and (a["market"], a["symbol"]) in prev
    }
    t = trim(values, groups, cash, applied, prev_cells, before.risk_share)

    # 장부 복사
    b_values = t.values.copy()
    b_sigmas = sigmas.copy()
    b_corr = corr.copy()
    b_ids = list(ids)
    b_groups = list(groups)
    b_assets = list(assets)
    b_returns = returns.copy()
    check_assets = len(holdings) >= 5

    def add_cell(asset_dict: dict, ret_s: pd.Series, jc: np.ndarray, cid: str, grp: str, amt: float) -> int:
        nonlocal b_values, b_sigmas, b_corr, b_returns
        idx = len(b_values)
        b_values = np.append(b_values, amt)
        b_values[cash] -= amt
        b_sigmas = np.append(b_sigmas, asset_dict["sigma"])
        b_corr = jc
        b_ids.append(cid)
        b_groups.append(grp)
        b_assets.append(asset_dict)
        b_returns = pd.concat([b_returns, ret_s.rename(idx).to_frame()], axis=1)
        return idx

    def fill_index_etfs(budget: float) -> float:
        """시장 몫 비례(없으면 50:50)로 지수 ETF 채우기. 이미 가진 ETF는 늘리고 없으면 새로 붙인다."""
        if budget <= TOL:
            return 0.0
        markets = [m for m in ("kr", "us") if shares.get(m, 0) > 0] or ["kr", "us"]
        wsum = sum(shares.get(m, 0.5) for m in markets) or len(markets)
        left = budget
        for m in markets:
            sym = INDEX_ETF[m]
            amt = budget * (shares.get(m, 0.5) / wsum)
            existing = next((n for n, a in enumerate(b_assets) if a.get("market") == m and a.get("symbol") == sym), None)
            if existing is not None:
                b_values[existing] += amt
                b_values[cash] -= amt
                left -= amt
            else:
                got = _eval_asset(md, wc, snap, {"market": m, "symbol": sym, "quantity": 1})
                if got is None:
                    continue
                a_etf, r_etf = got
                jc = joint_corr(b_corr, b_returns, r_etf)
                if jc is None:
                    continue
                add_cell(a_etf, r_etf, jc, fallback_group(a_etf)[0], "stock", amt)
                left -= amt
        return max(0.0, left)

    def fill_cards(budget: float, max_cards: int, use_erc: bool) -> float:
        if budget <= TOL:
            return 0.0
        held = {(a["market"], a["symbol"]) for a in b_assets if "market" in a}
        excl = held_exclusions(ids, before.risk_share, profile.cluster_limit)
        if strategy == "baseline":
            ranked = _baseline_ranked(snap, profile, excl, held)
            # baseline: (market, branch)별 1장
            cap = profile.card_cap * total
            room = budget
            picked_meta = []
            closed = set()
            for r in ranked:
                if len(picked_meta) >= max_cards:
                    break
                if (r.market, r.branch) in closed:
                    continue
                got = _eval_asset(md, wc, snap, {"market": r.market, "symbol": r.symbol, "quantity": 1})
                if got is None or got[0]["sigma"] <= TOL or got[0]["value_krw"] > min(room, cap):
                    continue
                a, rets = got
                jc = joint_corr(b_corr, b_returns, rets)
                if jc is None:
                    continue
                if bundle_card(b_values, cash, np.append(b_sigmas, a["sigma"]), jc, [*b_ids, r.cluster_id],
                               a["value_krw"], profile, check_assets, budget) is None:
                    continue
                closed.add((r.market, r.branch))
                room -= a["value_krw"]
                picked_meta.append((r.cluster_id, a, rets))
        else:
            pool = filter_investable_pool(snap.cand_df, profile.rec_risk_cap, excl, held, top_cap_n=TOP_CAP_N)
            per_m = max(1, max_cards // 2)
            ranked = select_diversified(pool, per_market=per_m, tries_per_slot=3)
            cap = profile.card_cap * total
            room = budget
            picked_meta = []
            used_cl, used_m = set(), {}
            for r in ranked:
                if len(picked_meta) >= max_cards:
                    break
                if r.cluster_id in used_cl or used_m.get(r.market, 0) >= per_m:
                    continue
                got = _eval_asset(md, wc, snap, {"market": r.market, "symbol": r.symbol, "quantity": 1})
                if got is None or got[0]["sigma"] <= TOL or got[0]["value_krw"] > min(room, cap):
                    continue
                a, rets = got
                jc = joint_corr(b_corr, b_returns, rets)
                if jc is None:
                    continue
                if bundle_card(b_values, cash, np.append(b_sigmas, a["sigma"]), jc, [*b_ids, r.cluster_id],
                               a["value_krw"], profile, check_assets, budget) is None:
                    continue
                used_cl.add(r.cluster_id)
                used_m[r.market] = used_m.get(r.market, 0) + 1
                room -= a["value_krw"]
                picked_meta.append((r.cluster_id, a, rets))

        if not picked_meta:
            return budget

        card_sigmas = [a["sigma"] for _, a, _ in picked_meta]
        card_prices = [a["value_krw"] for _, a, _ in picked_meta]
        caps = [profile.card_cap * total] * len(picked_meta)
        if use_erc and len(picked_meta) >= 2:
            card_ret_df = pd.concat([r.rename(i) for i, (_, _, r) in enumerate(picked_meta)], axis=1)
            card_corr = correlation(card_ret_df)
            target_w = erc_weights(card_sigmas, card_corr)
            qs = split_by_weights(budget, target_w, card_prices, caps)
        else:
            qs = split(budget, [1.0 / s for s in card_sigmas], card_prices, caps)

        left = budget
        for (cid, a, rets), n_sh in zip(picked_meta, qs):
            if n_sh <= 0:
                continue
            jc = joint_corr(b_corr, b_returns, rets)
            if jc is None:
                continue
            got = bundle_card(b_values, cash, np.append(b_sigmas, a["sigma"]), jc, [*b_ids, cid],
                              a["value_krw"], profile, check_assets, n_sh * a["value_krw"])
            if got is None:
                continue
            left -= got.amount
            add_cell(a, rets, jc, cid, "stock", got.amount)
        return max(0.0, left)

    # 1단계: 주식 부족분 채우기 (전략별 분기)
    stock_need = t.fill.get("stock", 0.0)
    if stock_need > TOL:
        if strategy == "core":
            stock_need = fill_index_etfs(stock_need)
        elif strategy == "hybrid":
            core_budget = stock_need * HYBRID_CORE_RATIO
            sat_budget = stock_need - core_budget
            rem_sat = fill_cards(sat_budget, max_cards=HYBRID_MAX_CARDS, use_erc=True)
            # 카드로 못 채운 몫은 지수 ETF로 흡수해 현금 잔여 최소화
            stock_need = fill_index_etfs(core_budget + rem_sat)
        elif strategy == "stock":
            stock_need = fill_cards(stock_need, max_cards=STOCK_MAX_CARDS, use_erc=True)
        else:  # baseline
            stock_need = fill_cards(stock_need, max_cards=STOCK_MAX_CARDS, use_erc=False)

        if stock_need > TOL:
            grown = grow(b_values, [n for n in growable if n < n0 and groups[n] == "stock"], stock_need, cash)
            if grown is not None:
                b_values = grown

    # 1단계: 채권 부족분 채우기(공통)
    bond_need = t.fill.get("bond", 0.0)
    if bond_need > TOL:
        bonds = [n for n in range(n0) if groups[n] == "bond"]
        if bonds:
            grown = grow(b_values, [n for n in bonds if n in growable], bond_need, cash)
            if grown is not None:
                b_values = grown
        else:
            markets = [m for m in ("kr", "us") if shares.get(m, 0) > 0] or ["kr", "us"]
            wsum = sum(shares.get(m, 0.5) for m in markets) or len(markets)
            for m in markets:
                got = _eval_asset(md, wc, snap, {"market": m, "symbol": BOND_ETF[m], "quantity": 1})
                if got is None:
                    continue
                a_b, r_b = got
                jc = joint_corr(b_corr, b_returns, r_b)
                if jc is None:
                    continue
                add_cell(a_b, r_b, jc, fallback_group(a_b)[0], "bond", bond_need * shares.get(m, 0.5) / wsum)

    start_vals = np.pad(values, (0, len(b_values) - len(values)))
    ran_alloc = float(np.abs(b_values - start_vals).sum()) > 0.5

    # 2단계: 집중 완화
    risky_groups = {g for g, x in zip(b_ids, b_values) if x > 0 and g != "asset-cash"}
    if len(risky_groups) > 2:
        if strategy == "baseline":
            step = concentrate(b_values / total, b_sigmas, b_corr, b_ids, cash, profile, check_assets, b_groups)
        else:
            b_risky = [n for n, a in enumerate(b_assets) if _is_risky(snap, a, profile, clean=True)]
            fb_idx = (
                [n for n, a in enumerate(b_assets)
                 if a.get("is_etf") and a.get("symbol") in (INDEX_ETF["kr"], INDEX_ETF["us"])]
                if strategy in ("core", "hybrid") else []
            )
            step = safe_concentrate(
                b_values / total, b_sigmas, b_corr, b_ids, cash, profile, check_assets, b_groups,
                risky_idx=b_risky, fallback_idx=fb_idx,
            )
    else:
        step = Step(b_values / total, False)

    if not ran_alloc and not step.ran:
        return holdings, prev, 0.0

    unit = np.array([1.0 if n == cash else a["value_krw"] / a["quantity"] for n, a in enumerate(b_assets)], dtype=float)
    trade_step = np.array([0.0 if a.get("cash_currency") == "KRW" else (0.01 if "cash_currency" in a else 1.0)
                           for a in b_assets], dtype=float)
    q = to_quantities(unit, step.weights if step.ran else b_values / total, total, cash, trade_step)

    # 거래비용 차감: 원화 현금 외 자산의 매수+매도 체결액 합 × 편도 수수료
    traded_krw = 0.0
    for n, a in enumerate(b_assets):
        if n == cash:
            continue
        q_before = 0.0 if n >= n0 else float(a["quantity"])
        traded_krw += abs(q[n] - q_before) * unit[n]
    fee = traded_krw * one_way_fee
    if fee > 0:
        q[cash] = max(0.0, q[cash] - fee)

    new_holdings = []
    stock_w = {}
    after_vals = q * unit
    after_total = float(after_vals.sum()) or 1.0
    for n, a in enumerate(b_assets):
        if q[n] <= 0:
            continue
        if "cash_currency" in a:
            new_holdings.append({"cash_currency": a["cash_currency"], "quantity": float(q[n])})
        else:
            new_holdings.append({"market": a["market"], "symbol": a["symbol"], "asset_class": a["asset_class"],
                                 "quantity": float(q[n])})
            if asset_group(a) == "stock":
                stock_w[(a["market"], a["symbol"])] = after_vals[n] / after_total
    s_sum = sum(stock_w.values())
    new_prev = {k: v / s_sum for k, v in stock_w.items()} if s_sum > 0 else None
    return new_holdings, new_prev, traded_krw


def evaluate_path(md: MarketData, history: list[tuple[date, list[dict]]], start: date, end: date) -> dict:
    """일별 원화 평가액 시계열로 3년 수익률·연환산 변동성·최대 낙폭 계산."""
    p = md.prices_krw.loc[pd.Timestamp(start):pd.Timestamp(end)]
    days = p.index
    vals = np.zeros(len(days), dtype=float)
    # 구간별로 보유 수량 행렬 곱
    for idx, (d, hlist) in enumerate(history):
        d0 = pd.Timestamp(d)
        d1 = pd.Timestamp(history[idx + 1][0]) if idx + 1 < len(history) else pd.Timestamp(end) + pd.Timedelta(days=1)
        mask = (days >= d0) & (days < d1)
        if not np.any(mask):
            continue
        sub = p.loc[mask]
        seg = np.zeros(len(sub), dtype=float)
        for h in hlist:
            key = f"cash:{h['cash_currency']}" if "cash_currency" in h else f"{h['market']}:{h['symbol']}"
            if key in sub.columns:
                seg += sub[key].fillna(0.0).to_numpy() * float(h["quantity"])
        vals[mask] = seg

    series = pd.Series(vals, index=days)
    series = series[series > 0]
    index = series / series.iloc[0]
    st = stats(index)
    # 위험 대비 수익률 = 3년 수익률 ÷ 연환산 변동성(JMC-89과 같은 지표)
    ret, vol, mdd = st["return"], st["volatility"], st["max_drawdown"]
    ret_per_vol = (ret / vol) if (ret is not None and vol and vol > 0) else None
    n_stocks = sum(1 for h in history[-1][1] if "symbol" in h and not md.inst_meta[(h["market"], h["symbol"])]["is_etf"])
    n_total = sum(1 for h in history[-1][1] if "symbol" in h)
    return {
        "return": ret,
        "volatility": vol,
        "max_drawdown": mdd,
        "ret_per_vol": ret_per_vol,
        "n_stocks_end": n_stocks,
        "n_assets_end": n_total,
    }


def run_rolling(
    md: MarketData,
    wc: WeeklyCache,
    seed_krw: int = 10_000_000,
    check_months: int = 6,
    one_way_fee: float = ONE_WAY_FEE,
) -> pd.DataFrame:
    step_stride = check_months // 2
    n_days = len(md.days)
    max_start = n_days - HORIZON_STEPS  # 42 - 18 = 24개 시작일(2020-01-02 ~ 2023-11-02)
    rows = []
    for s_idx in range(max_start):
        start_day = md.days[s_idx].day
        end_day = md.days[s_idx + HORIZON_STEPS].day
        for profile in PROFILES_ORDER:
            for strategy in STRATEGIES:
                holdings = [{"cash_currency": "KRW", "quantity": float(seed_krw)}]
                prev = None
                history: list[tuple[date, list[dict]]] = []
                turnover = 0.0
                for k in range(0, HORIZON_STEPS, step_stride):
                    snap = md.days[s_idx + k]
                    holdings, prev, traded = _rebalance_step(
                        md, wc, snap, holdings, profile, prev, strategy, one_way_fee
                    )
                    turnover += traded
                    history.append((snap.day, holdings))
                metrics = evaluate_path(md, history, start_day, end_day)
                rows.append({
                    "start": start_day.isoformat(),
                    "end": end_day.isoformat(),
                    "profile": profile,
                    "strategy": strategy,
                    "seed_krw": seed_krw,
                    "check_months": check_months,
                    "fee_bps": round(one_way_fee * 2 * 10000, 1),
                    "turnover_ratio": round(turnover / seed_krw, 3),
                    **metrics,
                })
    return pd.DataFrame(rows)


def summarize_and_verdict(df: pd.DataFrame) -> dict:
    agg = {}
    for (profile, strategy), g in df.groupby(["profile", "strategy"]):
        agg.setdefault(profile, {})[strategy] = {
            "n_windows": int(len(g)),
            "ret_med": float(g["return"].median()),
            "ret_worst": float(g["return"].min()),
            "ret_p25": float(g["return"].quantile(0.25)),
            "vol_med": float(g["volatility"].median()),
            "mdd_med": float(g["max_drawdown"].median()),
            "mdd_worst": float(g["max_drawdown"].min()),
            "rpv_med": float(g["ret_per_vol"].median()),
            "n_stocks_med": float(g["n_stocks_end"].median()),
            "turnover_med": float(g["turnover_ratio"].median()),
        }

    # 사전 기준 판정
    verdict_a, verdict_b = {}, {}
    for p in PROFILES_ORDER:
        b, c, h, s = (agg[p][k] for k in ("baseline", "core", "hybrid", "stock"))
        verdict_a[p] = {
            "worst_better": s["ret_worst"] > b["ret_worst"],
            "rpv_ge": s["rpv_med"] >= b["rpv_med"],
            "mdd_ok": s["mdd_med"] >= b["mdd_med"] - 0.02 - 1e-12,
        }
        verdict_a[p]["pass"] = all(verdict_a[p].values())

        verdict_b[p] = {
            "mdd_ok": h["mdd_med"] >= c["mdd_med"] - 0.02 - 1e-12,
            "rpv_vs_core": h["rpv_med"] >= c["rpv_med"] * 0.95,
            "rpv_vs_base": h["rpv_med"] > b["rpv_med"],
        }
        verdict_b[p]["pass"] = all(verdict_b[p].values())

    return {
        "summary": agg,
        "criterion_a_stock": {"all_pass": all(v["pass"] for v in verdict_a.values()), "by_profile": verdict_a},
        "criterion_b_hybrid": {"all_pass": all(v["pass"] for v in verdict_b.values()), "by_profile": verdict_b},
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    md = load_all_data()
    wc = WeeklyCache(md)

    print("Running primary rolling backtest (10M, 6m, 25bps round-trip, 24 starts)...")
    primary = run_rolling(md, wc, seed_krw=10_000_000, check_months=6, one_way_fee=ONE_WAY_FEE)
    primary.to_csv(OUT_DIR / "rolling_primary.csv", index=False)
    res_primary = summarize_and_verdict(primary)

    print("Running sensitivity: 10M, 2m, 25bps...")
    sens_2m = run_rolling(md, wc, seed_krw=10_000_000, check_months=2, one_way_fee=ONE_WAY_FEE)
    sens_2m.to_csv(OUT_DIR / "rolling_2m.csv", index=False)

    print("Running sensitivity: 3M, 6m, 25bps...")
    sens_3m = run_rolling(md, wc, seed_krw=3_000_000, check_months=6, one_way_fee=ONE_WAY_FEE)
    sens_3m.to_csv(OUT_DIR / "rolling_3m.csv", index=False)

    print("Running sensitivity: 50M, 6m, 25bps...")
    sens_50m = run_rolling(md, wc, seed_krw=50_000_000, check_months=6, one_way_fee=ONE_WAY_FEE)
    sens_50m.to_csv(OUT_DIR / "rolling_50m.csv", index=False)

    print("Running sensitivity: 10M, 6m, 0bps (no fee)...")
    sens_nofee = run_rolling(md, wc, seed_krw=10_000_000, check_months=6, one_way_fee=0.0)
    sens_nofee.to_csv(OUT_DIR / "rolling_nofee.csv", index=False)

    bundle = {
        "primary_10m_6m_25bps": res_primary,
        "sens_10m_2m_25bps": summarize_and_verdict(sens_2m),
        "sens_3m_6m_25bps": summarize_and_verdict(sens_3m),
        "sens_50m_6m_25bps": summarize_and_verdict(sens_50m),
        "sens_10m_6m_0bps": summarize_and_verdict(sens_nofee),
    }
    (OUT_DIR / "rolling_summary.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res_primary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
