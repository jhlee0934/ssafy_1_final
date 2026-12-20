"""2차 정밀 Ablation 백테스트(JMC-93): M0~M5b × 3개 비겹침 국면(2017~2025) × 소수점/정수 × 현금/편중 시작.

설계·계획서: docs/superpowers/plans/2026-12-20-multifactor-erc-backtest.md 5절.
각 단계에서 정확히 한 요소만 교체해(M0→M1→M2→M3, M4, M5a, M5b) 효과와 원인을 분리 측정한다.

사용법:
    .venv/Scripts/python.exe model/multifactor_erc/ablation_backtest.py
"""
from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from erc import erc_weights, safe_concentrate, split_by_weights, split_fractional  # noqa: E402
from pit_data import REGIMES, PitDataset, PitDaySnapshot, build_pit_dataset  # noqa: E402
from risk.allocation import (  # noqa: E402
    applied_allocation,
    asset_group,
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
    slots,
    split,
)
from risk.performance import stats  # noqa: E402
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
    select_diversified,
)
from selection_v2 import filter_long_horizon_pool  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "out"
STRATEGIES = ("M0", "M1", "M2", "M3", "M4", "M5a", "M5b")
STRATEGY_LABELS = {
    "M0": "baseline (시총1등+1/σ+기존concentrate)",
    "M1": "M0 + safe_concentrate",
    "M2": "M1 + ERC",
    "M3": "M2 + 장기우량팩터(Q45/V30/LV25)",
    "M4": "core (지수ETF 100%)",
    "M5a": "hybrid_leader (지수70 + M2위성30)",
    "M5b": "hybrid_quality (지수70 + M3위성30)",
}
PROFILES_ORDER = ("stable", "neutral", "aggressive")
ONE_WAY_FEE = 0.00125  # 왕복 0.25%
HYBRID_CORE_RATIO = 0.70
HYBRID_MAX_CARDS = 4
STOCK_MAX_CARDS = 8
WINDOW_DAYS = 160 * 7

# 편중 포트폴리오 시작 시나리오 (1,000만 원어치 초기 매수)
CONC_SCENARIOS: dict[str, list[tuple[str, str, float]]] = {
    "conc_semi": [("kr", "005930", 0.45), ("kr", "000660", 0.35), ("us", "NVDA", 0.20)],
    "conc_ustech": [("us", "AAPL", 0.40), ("us", "MSFT", 0.35), ("us", "AMZN", 0.25)],
    "conc_kr_highvol": [("kr", "005930", 0.30), ("kr", "068270", 0.35), ("kr", "035720", 0.35)],
}


def fallback_group(asset: dict) -> tuple[str, str | None]:
    if "cash_currency" not in asset and not asset["is_etf"]:
        if asset.get("sector"):
            return f"{asset['market']}-sector-{asset['sector']}", asset["sector"]
        return f"{asset['market']}-solo-{asset['symbol']}", asset.get("name")
    return f"asset-{asset.get('asset_class') or 'other'}", None


class WeeklyCache:
    """(key, as_of) 주간 로그수익률·환율 변동성·평온 지표 캐시."""

    def __init__(self, ds: PitDataset):
        self.ds = ds
        self._wret: dict[tuple[str, date], pd.Series] = {}
        self._fx: dict[date, tuple[float, pd.Series, float]] = {}
        self._calm: dict[date, float | None] = {}

    def fx(self, until: date) -> tuple[float, pd.Series, float]:
        if until not in self._fx:
            end = pd.Timestamp(until)
            s = self.ds.fx_series.loc[:end]
            last_dt = s.index[-1]
            sub = s.loc[last_dt - pd.Timedelta(days=WINDOW_DAYS) : last_dt]
            self._fx[until] = (float(s.iloc[-1]), weekly_log_returns(sub), realized_vol(sub))
        return self._fx[until]

    def weekly_krw(self, market: str, symbol: str, as_of: date) -> pd.Series:
        key = f"{market}:{symbol}"
        ck = (key, as_of)
        if ck not in self._wret:
            if key not in self.ds.prices_local.columns:
                self._wret[ck] = pd.Series(dtype=float)
            else:
                end = pd.Timestamp(as_of)
                col = self.ds.prices_local[key].loc[end - pd.Timedelta(days=WINDOW_DAYS) : end].dropna()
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
            if key not in self.ds.prices_local.columns:
                self._wret[ck] = pd.Series(dtype=float)
            else:
                end = pd.Timestamp(as_of)
                col = self.ds.prices_local[key].loc[end - pd.Timedelta(days=WINDOW_DAYS) : end].dropna()
                self._wret[ck] = weekly_log_returns(col) if len(col) else pd.Series(dtype=float)
        return self._wret[ck]

    def calm_us(self, us_as_of: date) -> float | None:
        if us_as_of not in self._calm:
            key = f"us:{INDEX_ETF['us']}"
            s = self.ds.prices_local[key].loc[: pd.Timestamp(us_as_of)].dropna()
            need = CALM_LOOKBACK + CALM_WINDOW + 1
            if len(s) < need:
                self._calm[us_as_of] = None
            else:
                vol = np.log(s.iloc[-need:]).diff().rolling(CALM_WINDOW).std().dropna()
                cur, normal = float(vol.iloc[-1]), float(vol.iloc[-CALM_LOOKBACK - 1 : -1].median())
                self._calm[us_as_of] = (normal / cur) if cur > 0 else None
        return self._calm[us_as_of]


def _eval_asset(ds: PitDataset, wc: WeeklyCache, snap: PitDaySnapshot, h: dict) -> tuple[dict, pd.Series] | None:
    if "cash_currency" in h:
        ccy = h["cash_currency"]
        if ccy == "KRW":
            a = {
                "cash_currency": "KRW",
                "currency": "KRW",
                "asset_class": "cash",
                "is_etf": False,
                "sector": None,
                "quantity": float(h["quantity"]),
                "value_krw": float(h["quantity"]),
                "sigma": 0.0,
            }
            return a, pd.Series(dtype=float)
        usdkrw, fx_ret, fx_vol = wc.fx(snap.as_of["us"])
        a = {
            "cash_currency": "USD",
            "currency": "USD",
            "asset_class": "cash",
            "is_etf": False,
            "sector": None,
            "quantity": float(h["quantity"]),
            "value_krw": float(h["quantity"]) * usdkrw,
            "sigma": fx_vol,
        }
        return a, fx_ret

    m, sym = h["market"], h["symbol"]
    meta = ds.inst_meta.get((m, sym))
    key = f"{m}:{sym}"
    if meta is None or key not in ds.prices_local.columns:
        return None
    end = pd.Timestamp(snap.as_of[m])
    s = ds.prices_local[key].loc[end - pd.Timedelta(days=365) : end].dropna()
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
        **meta,
        "price": price,
        "quantity": float(h["quantity"]),
        "value_krw": val,
        "sigma": float(sigma),
    }
    return a, krw_ret


def _group_id(snap: PitDaySnapshot, asset: dict) -> str:
    if "cash_currency" in asset:
        return fallback_group(asset)[0]
    cl = snap.cluster.get((asset["market"], asset["symbol"]))
    if cl:
        return cl["cluster_id"]
    return fallback_group(asset)[0]


def _is_risky(snap: PitDaySnapshot, asset: dict, profile: Profile, clean: bool) -> bool:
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
        from selection import rec_risk_clean

        rr = rec_risk_clean(r["s_drawdown"], r["s_financial"], r["s_event"])
    else:
        rr = rec_risk_score(r["s_drawdown"], r["s_liquidity"], r["s_financial"], r["s_event"])
    return rr is not None and rr > profile.rec_risk_cap


@dataclass(frozen=True)
class _SlotCand:
    market: str
    symbol: str
    cluster_id: str
    branch: str
    cap_krw: float | None
    held: bool


def _leader_ranked(snap: PitDaySnapshot, profile: Profile, held_groups: set[str], held_assets: set[tuple[str, str]]):
    """M0/M1/M2/M5a: (시장, 스타일) 칸별 시총 1등(거르기 통과) 순위."""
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
        if bool(r.suspended) or bool(r.insufficient) or pd.isna(r.risk_total):
            continue
        if bool(getattr(r, "ma_breakdown", False)):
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
    for k in held_assets - seen:
        cl = snap.cluster.get(k)
        if cl:
            branch = cl["style_id"] or cl["parent_id"] or cl["cluster_id"]
            pool.append(_SlotCand(k[0], k[1], cl["cluster_id"], branch, None, True))
    return slots(pool)


def _max_limit_excess(weights: np.ndarray, sigmas: np.ndarray, corr: np.ndarray, ids: list[str], profile: Profile, check_assets: bool) -> float:
    if weights.sum() <= TOL:
        return 0.0
    w = weights / weights.sum()
    shares = portfolio_risk(w, sigmas, corr, 1.0).risk_share
    ex = 0.0
    if check_assets:
        for s in shares:
            ex = max(ex, float(s - profile.asset_limit))
    for s in group_risk_share(shares, ids).values():
        ex = max(ex, float(s - profile.cluster_limit))
    return ex


@dataclass
class StepAudit:
    step2_ran: bool = False
    step2_risky_increased: bool = False
    step2_post_excess: float = 0.0
    post_rebal_excess: float = 0.0


def _rebalance_step(
    ds: PitDataset,
    wc: WeeklyCache,
    snap: PitDaySnapshot,
    holdings: list[dict],
    profile_key: str,
    prev: dict[tuple[str, str], float] | None,
    strategy: str,
    fractional: bool,
    one_way_fee: float,
) -> tuple[list[dict], dict[tuple[str, str], float] | None, float, StepAudit]:
    """한 점검일의 리밸런싱 + 감사 지표(V1 검증) + 거래비용 차감."""
    profile = PROFILES[profile_key]
    base = dict(TEMPLATES[profile_key])
    evaled = [_eval_asset(ds, wc, snap, h) for h in holdings]
    evaled = [x for x in evaled if x is not None]
    assets = [a for a, _ in evaled]
    rets_list = [r for _, r in evaled]

    values = np.array([a["value_krw"] for a in assets], dtype=float)
    total = float(values.sum())
    if total <= TOL:
        return holdings, prev, 0.0, StepAudit()

    cash = next((n for n, a in enumerate(assets) if a.get("cash_currency") == "KRW"), None)
    if cash is None:
        virtual = {
            "cash_currency": "KRW",
            "currency": "KRW",
            "asset_class": "cash",
            "is_etf": False,
            "sector": None,
            "quantity": 0.0,
            "value_krw": 0.0,
            "sigma": 0.0,
        }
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

    use_safe_conc = strategy != "M0"
    use_erc = strategy in ("M2", "M3", "M5a", "M5b")
    use_clean_risk = strategy in ("M3", "M5b")
    risky_idx = [n for n, a in enumerate(assets) if _is_risky(snap, a, profile, clean=use_clean_risk)]
    growable = [n for n in range(len(assets)) if n not in set(risky_idx)]
    prev_cells = (
        None
        if prev is None
        else {
            n: prev[(a["market"], a["symbol"])]
            for n, a in enumerate(assets)
            if "market" in a and (a["market"], a["symbol"]) in prev
        }
    )

    # Step 1: trim (현행 production proposal.py와 동일한 순서: trim → 채우기 → grow → 집중완화)
    t = trim(values, groups, cash, applied, prev_cells, before.risk_share)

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
        b_sigmas = np.append(b_sigmas, float(asset_dict["sigma"]))
        b_corr = jc
        b_ids.append(cid)
        b_groups.append(grp)
        b_assets.append(asset_dict)
        b_returns = pd.concat([b_returns, ret_s.rename(idx).to_frame()], axis=1)
        return idx

    def fill_index_etfs(budget: float) -> float:
        """시장 몫 비례(없으면 50:50)로 지수 ETF 채우기."""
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
                got = _eval_asset(ds, wc, snap, {"market": m, "symbol": sym, "quantity": 1.0})
                if got is None:
                    continue
                a_etf, r_etf = got
                jc = joint_corr(b_corr, b_returns, r_etf)
                if jc is None:
                    continue
                add_cell(a_etf, r_etf, jc, fallback_group(a_etf)[0], "stock", amt)
                left -= amt
        return max(0.0, left)

    def fill_cards(budget: float, max_cards: int, use_v2_factor: bool) -> float:
        if budget <= TOL:
            return 0.0
        held = {(a["market"], a["symbol"]) for a in b_assets if "market" in a}
        excl = held_exclusions(ids, before.risk_share, profile.cluster_limit)
        cap = profile.card_cap * total
        room = budget
        picked_meta: list[tuple[str, dict, pd.Series]] = []

        if use_v2_factor:
            pool = filter_long_horizon_pool(snap.cand_df, profile.rec_risk_cap, excl, held)
            per_m = max(1, max_cards // 2)
            ranked = select_diversified(pool, per_market=per_m, tries_per_slot=3)
            used_cl: set[str] = set()
            used_m: dict[str, int] = {}
            for r in ranked:
                if len(picked_meta) >= max_cards:
                    break
                if r.cluster_id in used_cl or used_m.get(r.market, 0) >= per_m:
                    continue
                got = _eval_asset(ds, wc, snap, {"market": r.market, "symbol": r.symbol, "quantity": 1.0})
                if got is None or got[0]["sigma"] <= TOL:
                    continue
                a, rets = got
                probe_px = 1.0 if fractional else a["value_krw"]
                if not fractional and a["value_krw"] > min(room, cap):
                    continue
                jc = joint_corr(b_corr, b_returns, rets)
                if jc is None:
                    continue
                if (
                    bundle_card(
                        b_values,
                        cash,
                        np.append(b_sigmas, a["sigma"]),
                        jc,
                        [*b_ids, r.cluster_id],
                        probe_px,
                        profile,
                        check_assets,
                        budget,
                    )
                    is None
                ):
                    continue
                used_cl.add(r.cluster_id)
                used_m[r.market] = used_m.get(r.market, 0) + 1
                if not fractional:
                    room -= a["value_krw"]
                picked_meta.append((r.cluster_id, a, rets))
        else:
            ranked = _leader_ranked(snap, profile, excl, held)
            closed: set[tuple[str, str]] = set()
            for r in ranked:
                if len(picked_meta) >= max_cards:
                    break
                if (r.market, r.branch) in closed:
                    continue
                got = _eval_asset(ds, wc, snap, {"market": r.market, "symbol": r.symbol, "quantity": 1.0})
                if got is None or got[0]["sigma"] <= TOL:
                    continue
                a, rets = got
                probe_px = 1.0 if fractional else a["value_krw"]
                if not fractional and a["value_krw"] > min(room, cap):
                    continue
                jc = joint_corr(b_corr, b_returns, rets)
                if jc is None:
                    continue
                if (
                    bundle_card(
                        b_values,
                        cash,
                        np.append(b_sigmas, a["sigma"]),
                        jc,
                        [*b_ids, r.cluster_id],
                        probe_px,
                        profile,
                        check_assets,
                        budget,
                    )
                    is None
                ):
                    continue
                closed.add((r.market, r.branch))
                if not fractional:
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
        else:
            inv = [1.0 / max(s, TOL) for s in card_sigmas]
            s_inv = sum(inv) or 1.0
            target_w = [x / s_inv for x in inv]

        if fractional:
            allocs = split_fractional(budget, target_w, caps)
        elif use_erc and len(picked_meta) >= 2:
            qs = split_by_weights(budget, target_w, card_prices, caps)
            allocs = [q * p for q, p in zip(qs, card_prices)]
        else:
            qs = split(budget, [1.0 / s for s in card_sigmas], card_prices, caps)
            allocs = [q * p for q, p in zip(qs, card_prices)]

        left = budget
        for (cid, a, rets), amt in zip(picked_meta, allocs):
            if amt <= TOL:
                continue
            jc = joint_corr(b_corr, b_returns, rets)
            if jc is None:
                continue
            probe_px = 1.0 if fractional else a["value_krw"]
            got = bundle_card(
                b_values,
                cash,
                np.append(b_sigmas, a["sigma"]),
                jc,
                [*b_ids, cid],
                probe_px,
                profile,
                check_assets,
                amt,
            )
            if got is None:
                continue
            left -= got.amount
            add_cell(a, rets, jc, cid, "stock", got.amount)
        return max(0.0, left)

    # 1단계: 주식 부족분 채우기
    stock_need = t.fill.get("stock", 0.0)
    if stock_need > TOL:
        if strategy == "M4":
            stock_need = fill_index_etfs(stock_need)
        elif strategy in ("M5a", "M5b"):
            core_budget = stock_need * HYBRID_CORE_RATIO
            sat_budget = stock_need - core_budget
            rem_sat = fill_cards(sat_budget, max_cards=HYBRID_MAX_CARDS, use_v2_factor=(strategy == "M5b"))
            stock_need = fill_index_etfs(core_budget + rem_sat)
        else:
            stock_need = fill_cards(stock_need, max_cards=STOCK_MAX_CARDS, use_v2_factor=(strategy == "M3"))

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
                got = _eval_asset(ds, wc, snap, {"market": m, "symbol": BOND_ETF[m], "quantity": 1.0})
                if got is None:
                    continue
                a_b, r_b = got
                jc = joint_corr(b_corr, b_returns, r_b)
                if jc is None:
                    continue
                add_cell(a_b, r_b, jc, fallback_group(a_b)[0], "bond", bond_need * shares.get(m, 0.5) / wsum)

    start_vals = np.pad(values, (0, len(b_values) - len(values)))
    ran_alloc = float(np.abs(b_values - start_vals).sum()) > 0.5

    # 2단계: 집중 완화 (M0=기존 concentrate, M1~M5b=safe_concentrate)
    risky_groups = {g for g, x in zip(b_ids, b_values) if x > 0 and g != "asset-cash"}
    w_before_s2 = b_values / total
    b_risky = [n for n, a in enumerate(b_assets) if _is_risky(snap, a, profile, clean=use_clean_risk)]
    if len(risky_groups) > 2:
        if not use_safe_conc:
            step = concentrate(w_before_s2, b_sigmas, b_corr, b_ids, cash, profile, check_assets, b_groups)
        else:
            fb_idx = (
                [
                    n
                    for n, a in enumerate(b_assets)
                    if a.get("is_etf") and a.get("symbol") in (INDEX_ETF["kr"], INDEX_ETF["us"])
                ]
                if strategy in ("M4", "M5a", "M5b")
                else []
            )
            step = safe_concentrate(
                w_before_s2,
                b_sigmas,
                b_corr,
                b_ids,
                cash,
                profile,
                check_assets,
                b_groups,
                risky_idx=b_risky,
                fallback_idx=fb_idx,
            )
    else:
        step = Step(w_before_s2, False)

    final_w = step.weights if step.ran else w_before_s2
    audit = StepAudit(
        step2_ran=bool(step.ran),
        step2_risky_increased=any(final_w[n] > w_before_s2[n] + 1e-6 for n in b_risky),
        step2_post_excess=_max_limit_excess(final_w, b_sigmas, b_corr, b_ids, profile, check_assets),
    )

    if not ran_alloc and not step.ran:
        audit.post_rebal_excess = _max_limit_excess(w_before_s2, b_sigmas, b_corr, b_ids, profile, check_assets)
        return holdings, prev, 0.0, audit

    unit = np.array([1.0 if n == cash else a["value_krw"] / a["quantity"] for n, a in enumerate(b_assets)], dtype=float)
    if fractional:
        q = (final_w * total) / unit
    else:
        trade_step = np.array(
            [0.0 if a.get("cash_currency") == "KRW" else (0.01 if "cash_currency" in a else 1.0) for a in b_assets],
            dtype=float,
        )
        q = to_quantities(unit, final_w, total, cash, trade_step)

    after_vals_pre_fee = q * unit
    audit.post_rebal_excess = _max_limit_excess(
        after_vals_pre_fee, b_sigmas, b_corr, b_ids, profile, check_assets
    )

    # 거래비용 차감
    traded_krw = 0.0
    for n, a in enumerate(b_assets):
        if n == cash:
            continue
        q_before = 0.0 if n >= n0 else float(a["quantity"])
        traded_krw += abs(float(q[n]) - q_before) * unit[n]
    fee = traded_krw * one_way_fee
    if fee > 0:
        q[cash] = max(0.0, float(q[cash]) - fee)

    new_holdings: list[dict] = []
    stock_w: dict[tuple[str, str], float] = {}
    after_vals = q * unit
    after_total = float(after_vals.sum()) or 1.0
    for n, a in enumerate(b_assets):
        if q[n] <= 1e-9:
            continue
        if "cash_currency" in a:
            new_holdings.append({"cash_currency": a["cash_currency"], "quantity": float(q[n])})
        else:
            new_holdings.append(
                {
                    "market": a["market"],
                    "symbol": a["symbol"],
                    "asset_class": a["asset_class"],
                    "quantity": float(q[n]),
                }
            )
            if asset_group(a) == "stock":
                stock_w[(a["market"], a["symbol"])] = float(after_vals[n] / after_total)
    s_sum = sum(stock_w.values())
    new_prev = {k: v / s_sum for k, v in stock_w.items()} if s_sum > 0 else None
    return new_holdings, new_prev, traded_krw, audit


def _make_initial_holdings(
    ds: PitDataset,
    wc: WeeklyCache,
    snap: PitDaySnapshot,
    scenario: str,
    seed: float,
    fractional: bool,
) -> list[dict]:
    if scenario == "cash":
        return [{"cash_currency": "KRW", "quantity": float(seed)}]

    usdkrw, _, _ = wc.fx(snap.as_of["us"])
    out: list[dict] = []
    spent = 0.0
    for m, sym, w in CONC_SCENARIOS[scenario]:
        ev = _eval_asset(ds, wc, snap, {"market": m, "symbol": sym, "quantity": 1.0})
        assert ev is not None, f"Missing price for {m}:{sym} on {snap.day}"
        unit_krw = ev[0]["price"] * (usdkrw if m == "us" else 1.0)
        budget = seed * w
        qty = (budget / unit_krw) if fractional else float(math.floor(budget / unit_krw))
        if qty > 0:
            out.append({"market": m, "symbol": sym, "quantity": qty})
            spent += qty * unit_krw
    left = max(0.0, seed - spent)
    if left > 1e-6:
        out.append({"cash_currency": "KRW", "quantity": left})
    return out


def _simulate_regime(
    ds: PitDataset,
    wc: WeeklyCache,
    regime_name: str,
    profile_key: str,
    strategy: str,
    scenario: str,
    seed: float,
    fractional: bool,
) -> dict:
    check_days, end_day = REGIMES[regime_name]
    snap0 = ds.snapshots[check_days[0]]
    holdings = _make_initial_holdings(ds, wc, snap0, scenario, seed, fractional)
    prev: dict[tuple[str, str], float] | None = None

    px = ds.prices_krw
    segments: list[pd.Series] = []
    total_traded = 0.0
    step2_runs = 0
    step2_risky_inc = 0
    step2_post_viol = 0
    post_rebal_viol = 0

    for i, chk_day in enumerate(check_days):
        snap = ds.snapshots[chk_day]
        holdings, prev, traded, audit = _rebalance_step(
            ds, wc, snap, holdings, profile_key, prev, strategy, fractional, ONE_WAY_FEE
        )
        total_traded += traded
        if audit.step2_ran:
            step2_runs += 1
        if audit.step2_risky_increased:
            step2_risky_inc += 1
        if audit.step2_post_excess > 1e-3:
            step2_post_viol += 1
        if audit.post_rebal_excess > 1e-3:
            post_rebal_viol += 1

        seg_start = pd.Timestamp(chk_day)
        seg_end = pd.Timestamp(check_days[i + 1]) if i + 1 < len(check_days) else pd.Timestamp(end_day)
        sub_px = px.loc[seg_start:seg_end]
        if i > 0 and len(sub_px) > 1:
            sub_px = sub_px.iloc[1:]
        if sub_px.empty:
            continue
        nav = pd.Series(0.0, index=sub_px.index, dtype=float)
        for h in holdings:
            col = f"cash:{h['cash_currency']}" if "cash_currency" in h else f"{h['market']}:{h['symbol']}"
            if col in sub_px.columns:
                nav = nav + sub_px[col].to_numpy(dtype=float) * float(h["quantity"])
        segments.append(nav)

    series = pd.concat(segments)
    series = series[~series.index.duplicated(keep="last")].sort_index()
    # 시드 기준 정규화(시작일 거래비용 차감분도 수익률에 반영)
    ret_total = float(series.iloc[-1] / seed - 1.0)
    st = stats(series / seed)
    vol = float(st["volatility"]) if st["volatility"] is not None else np.nan
    mdd = float(st["max_drawdown"]) if st["max_drawdown"] is not None else np.nan
    rpv = (ret_total / vol) if (np.isfinite(vol) and vol > 1e-9) else np.nan
    cagr = (1.0 + ret_total) ** (1.0 / 3.0) - 1.0

    return {
        "regime": regime_name,
        "scenario": scenario,
        "mode": "frac" if fractional else f"int_{int(seed // 10_000)}w",
        "seed": seed,
        "fractional": fractional,
        "profile": profile_key,
        "strategy": strategy,
        "ret_3y": ret_total,
        "cagr": cagr,
        "vol_ann": vol,
        "mdd": mdd,
        "rpv": rpv,
        "turnover": total_traded / seed,
        "step2_runs": step2_runs,
        "step2_risky_inc": step2_risky_inc,
        "step2_post_viol": step2_post_viol,
        "post_rebal_viol": post_rebal_viol,
    }


def run_all() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ds = build_pit_dataset(rebuild=False)
    wc = WeeklyCache(ds)

    rows: list[dict] = []

    # 1) 현금 100% 시작: frac + int(300만 / 1,000만 / 5,000만)
    print("Running Cash-100% Start ablation (frac + int 3M/10M/50M)...")
    cash_configs = [
        (10_000_000.0, True),
        (3_000_000.0, False),
        (10_000_000.0, False),
        (50_000_000.0, False),
    ]
    for regime in REGIMES:
        for seed, frac in cash_configs:
            for prof in PROFILES_ORDER:
                for strat in STRATEGIES:
                    rows.append(_simulate_regime(ds, wc, regime, prof, strat, "cash", seed, frac))

    # 2) 편중 보유 시작(3종 × 1,000만 원 × frac & int)
    print("Running Concentrated-Portfolio Start ablation (3 scenarios × frac & int)...")
    for regime in REGIMES:
        for scen in CONC_SCENARIOS:
            for frac in (True, False):
                for prof in PROFILES_ORDER:
                    for strat in STRATEGIES:
                        rows.append(_simulate_regime(ds, wc, regime, prof, strat, scen, 10_000_000.0, frac))

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "v2_ablation_all.csv", index=False)
    print(f"Saved {len(df)} runs to {OUT_DIR / 'v2_ablation_all.csv'}")

    # 요약 집계 생성 및 출력
    summary = _build_summary(df)
    (OUT_DIR / "v2_ablation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _print_console_report(df, summary)


def _build_summary(df: pd.DataFrame) -> dict:
    out: dict = {}

    # A. Cash-Start 소수점(frac) 3국면 평균 & 최악 국면
    cash_frac = df[(df["scenario"] == "cash") & (df["fractional"])]
    out["cash_frac_by_profile_strategy"] = {}
    for prof in PROFILES_ORDER:
        sub_p = cash_frac[cash_frac["profile"] == prof]
        out["cash_frac_by_profile_strategy"][prof] = {}
        for strat in STRATEGIES:
            g = sub_p[sub_p["strategy"] == strat]
            out["cash_frac_by_profile_strategy"][prof][strat] = {
                "ret_mean": float(g["ret_3y"].mean()),
                "ret_worst": float(g["ret_3y"].min()),
                "vol_mean": float(g["vol_ann"].mean()),
                "mdd_mean": float(g["mdd"].mean()),
                "mdd_worst": float(g["mdd"].min()),
                "rpv_mean": float(g["rpv"].mean()),
                "turnover_mean": float(g["turnover"].mean()),
                "by_regime": {
                    r.regime: {
                        "ret": float(r.ret_3y),
                        "vol": float(r.vol_ann),
                        "mdd": float(r.mdd),
                        "rpv": float(r.rpv),
                    }
                    for r in g.itertuples(index=False)
                },
            }

    # B. 소수점 vs 정수(3M / 10M / 50M) 격차
    cash_df = df[df["scenario"] == "cash"]
    out["cash_mode_comparison"] = {}
    for mode in ("frac", "int_300w", "int_1000w", "int_5000w"):
        sub_m = cash_df[cash_df["mode"] == mode]
        out["cash_mode_comparison"][mode] = {}
        for prof in PROFILES_ORDER:
            out["cash_mode_comparison"][mode][prof] = {}
            for strat in STRATEGIES:
                g = sub_m[(sub_m["profile"] == prof) & (sub_m["strategy"] == strat)]
                out["cash_mode_comparison"][mode][prof][strat] = {
                    "ret_mean": float(g["ret_3y"].mean()),
                    "ret_worst": float(g["ret_3y"].min()),
                    "mdd_mean": float(g["mdd"].mean()),
                    "rpv_mean": float(g["rpv"].mean()),
                }

    # C. 편중 시작(conc) 안전성 감사 & 성과 (M0 vs M1 vs M2 vs M3 vs M4 vs M5a vs M5b)
    conc_df = df[df["scenario"] != "cash"]
    out["conc_summary"] = {}
    for mode in ("frac", "int_1000w"):
        sub_m = conc_df[conc_df["mode"] == mode]
        out["conc_summary"][mode] = {}
        for strat in STRATEGIES:
            g = sub_m[sub_m["strategy"] == strat]
            out["conc_summary"][mode][strat] = {
                "ret_mean": float(g["ret_3y"].mean()),
                "ret_worst": float(g["ret_3y"].min()),
                "vol_mean": float(g["vol_ann"].mean()),
                "mdd_mean": float(g["mdd"].mean()),
                "mdd_worst": float(g["mdd"].min()),
                "rpv_mean": float(g["rpv"].mean()),
                "step2_runs": int(g["step2_runs"].sum()),
                "step2_risky_inc": int(g["step2_risky_inc"].sum()),
                "step2_post_viol": int(g["step2_post_viol"].sum()),
                "post_rebal_viol": int(g["post_rebal_viol"].sum()),
            }

    # D. 사전 고정 기준 V1~V3 자동 판정
    # V1: M1 vs M0 on conc (frac & int combined)
    c_m0 = conc_df[conc_df["strategy"] == "M0"]
    c_m1 = conc_df[conc_df["strategy"] == "M1"]
    v1_viol_ok = (int(c_m1["step2_risky_inc"].sum()) <= int(c_m0["step2_risky_inc"].sum())) and (
        int(c_m1["step2_post_viol"].sum()) <= int(c_m0["step2_post_viol"].sum())
    )
    v1_mdd_ok = float(c_m1["mdd"].mean()) >= float(c_m0["mdd"].mean()) - 0.005
    out["verdicts"] = {
        "V1_safe_concentrate": {
            "pass": bool(v1_viol_ok and v1_mdd_ok),
            "m0_risky_inc": int(c_m0["step2_risky_inc"].sum()),
            "m1_risky_inc": int(c_m1["step2_risky_inc"].sum()),
            "m0_step2_viol": int(c_m0["step2_post_viol"].sum()),
            "m1_step2_viol": int(c_m1["step2_post_viol"].sum()),
            "m0_post_rebal_viol": int(c_m0["post_rebal_viol"].sum()),
            "m1_post_rebal_viol": int(c_m1["post_rebal_viol"].sum()),
            "m0_mdd_mean": float(c_m0["mdd"].mean()),
            "m1_mdd_mean": float(c_m1["mdd"].mean()),
        }
    }

    # V2: M2 vs M1 on cash_frac (9 cells)
    m1_cf = cash_frac[cash_frac["strategy"] == "M1"].set_index(["regime", "profile"])
    m2_cf = cash_frac[cash_frac["strategy"] == "M2"].set_index(["regime", "profile"])
    better_risk_cells = int(((m2_cf["vol_ann"] < m1_cf["vol_ann"]) | (m2_cf["mdd"] > m1_cf["mdd"])).sum())
    out["verdicts"]["V2_erc"] = {
        "pass": bool(better_risk_cells >= 6 and float(m2_cf["rpv"].mean()) >= float(m1_cf["rpv"].mean())),
        "better_vol_or_mdd_cells_of_9": better_risk_cells,
        "m1_rpv_mean": float(m1_cf["rpv"].mean()),
        "m2_rpv_mean": float(m2_cf["rpv"].mean()),
        "m1_vol_mean": float(m1_cf["vol_ann"].mean()),
        "m2_vol_mean": float(m2_cf["vol_ann"].mean()),
        "m1_mdd_mean": float(m1_cf["mdd"].mean()),
        "m2_mdd_mean": float(m2_cf["mdd"].mean()),
    }

    # V3: M3 vs M2 on cash_frac (all 3 profiles)
    v3_per_prof = {}
    for prof in PROFILES_ORDER:
        g2 = cash_frac[(cash_frac["profile"] == prof) & (cash_frac["strategy"] == "M2")]
        g3 = cash_frac[(cash_frac["profile"] == prof) & (cash_frac["strategy"] == "M3")]
        ok_p = (
            float(g3["rpv"].mean()) > float(g2["rpv"].mean())
            and float(g3["ret_3y"].min()) > float(g2["ret_3y"].min())
            and float(g3["mdd"].mean()) >= float(g2["mdd"].mean()) - 0.015
        )
        v3_per_prof[prof] = {
            "pass": bool(ok_p),
            "m2_rpv": float(g2["rpv"].mean()),
            "m3_rpv": float(g3["rpv"].mean()),
            "m2_worst_ret": float(g2["ret_3y"].min()),
            "m3_worst_ret": float(g3["ret_3y"].min()),
            "m2_mdd": float(g2["mdd"].mean()),
            "m3_mdd": float(g3["mdd"].mean()),
        }
    out["verdicts"]["V3_long_horizon_factor"] = {
        "pass": all(v["pass"] for v in v3_per_prof.values()),
        "by_profile": v3_per_prof,
    }
    return out


def _print_console_report(df: pd.DataFrame, summary: dict) -> None:
    print("\n=== [CASH-START FRACTIONAL] 3-Regime Mean (2017-19 / 2020-22 / 2023-25) ===")
    for prof in PROFILES_ORDER:
        print(f"\n[{prof}]")
        print(f"{'strat':6s} {'ret_avg':>8s} {'ret_min':>8s} {'vol_avg':>8s} {'mdd_avg':>8s} {'rpv_avg':>8s} | {'17-19':>7s} {'20-22':>7s} {'23-25':>7s}")
        for strat in STRATEGIES:
            d = summary["cash_frac_by_profile_strategy"][prof][strat]
            br = d["by_regime"]
            print(
                f"{strat:6s} {d['ret_mean']*100:7.1f}% {d['ret_worst']*100:7.1f}% "
                f"{d['vol_mean']*100:7.1f}% {d['mdd_mean']*100:7.1f}% {d['rpv_mean']:8.2f} | "
                f"{br['2017-2019']['ret']*100:6.1f}% {br['2020-2022']['ret']*100:6.1f}% {br['2023-2025']['ret']*100:6.1f}%"
            )

    print("\n=== [CONCENTRATED-START SUMMARY (int_1000w)] ===")
    print(f"{'strat':6s} {'ret_avg':>8s} {'mdd_avg':>8s} {'rpv_avg':>8s} {'s2_run':>6s} {'risky+':>6s} {'s2_vio':>6s} {'fin_vio':>7s}")
    for strat in STRATEGIES:
        d = summary["conc_summary"]["int_1000w"][strat]
        print(
            f"{strat:6s} {d['ret_mean']*100:7.1f}% {d['mdd_mean']*100:7.1f}% {d['rpv_mean']:8.2f} "
            f"{d['step2_runs']:6d} {d['step2_risky_inc']:6d} {d['step2_post_viol']:6d} {d['post_rebal_viol']:7d}"
        )

    print("\n=== VERDICTS ===")
    print(json.dumps(summary["verdicts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_all()
