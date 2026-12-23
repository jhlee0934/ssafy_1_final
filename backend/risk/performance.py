"""포트폴리오 성과 계산(명세서 3.8). DB를 읽지 않고 표를 받아 숫자를 돌려준다.

JMC-76 시뮬레이션이 같은 함수로 가상 포트폴리오의 성과를 낸다.
"""
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

# (적용일, {자산 키: 수량}). 적용일 오름차순, 날짜 중복 없음
History = list[tuple[pd.Timestamp, dict[str, float]]]

# 명세서 3.8: 고점 대비 이 값보다 깊으면 하락 구간으로 칠한다
DRAWDOWN_THRESHOLD = -0.05


def asset_key(row: dict) -> str:
    if "cash_currency" in row:
        return f"cash:{row['cash_currency']}"
    return f"{row['market']}:{row['symbol']}"


@dataclass
class Valuation:
    value: pd.Series   # 그날 스냅숏을 적용한 뒤의 평가액 V⁺
    flows: pd.Series   # 적용일의 V⁺ − V⁻(입출금). 첫날은 V⁺
    index: pd.Series   # 입출금을 뺀 시간가중 지수. 첫날 1.0


def valuation(history: History, prices_krw: pd.DataFrame) -> Valuation:
    changes = dict(history)
    days = prices_krw.index[prices_krw.index >= history[0][0]]
    held: dict[str, float] = {}
    values, flows, index = [], [], []
    prev_after, level = 0.0, 1.0
    for d in days:
        row = prices_krw.loc[d]
        before = sum(q * row[k] for k, q in held.items())
        if prev_after > 0:
            level *= before / prev_after
        if d in changes:
            held = changes[d]
        after = sum(q * row[k] for k, q in held.items())
        values.append(after)
        flows.append(after - before)
        index.append(level)
        prev_after = after
    return Valuation(pd.Series(values, index=days), pd.Series(flows, index=days), pd.Series(index, index=days))


def benchmark_line(v: Valuation, bench_krw: pd.Series) -> pd.Series:
    # 명세서 3.8: 같은 날 같은 입출금을 넣었다면 벤치마크만 들고 있을 때 얼마였을지
    bench = bench_krw.reindex(v.value.index)
    out = []
    for i, d in enumerate(v.value.index):
        out.append(v.flows[d] if i == 0 else out[-1] * bench.iloc[i] / bench.iloc[i - 1] + v.flows[d])
    return pd.Series(out, index=v.value.index)


def drawdown(index: pd.Series) -> pd.Series:
    """날마다 그때까지의 고점 대비 내려간 비율(0 이하)."""
    return index / index.cummax() - 1


def drawdown_periods(index: pd.Series, threshold: float = DRAWDOWN_THRESHOLD) -> list[dict]:
    dd = drawdown(index)
    periods, start = [], None
    for d, x in dd.items():
        if x < threshold and start is None:
            start = d
        elif x >= threshold and start is not None:
            periods.append(_period(dd, start, prev))
            start = None
        prev = d
    if start is not None:
        periods.append(_period(dd, start, dd.index[-1]))
    return periods


def _period(dd: pd.Series, start, end) -> dict:
    return {"start": start, "end": end, "depth": float(dd.loc[start:end].min())}


def stats(index: pd.Series) -> dict:
    log_ret = np.log(index).diff().dropna()
    vol = float(log_ret.std() * math.sqrt(252)) if len(log_ret) >= 2 else None
    return {"return": float(index.iloc[-1] - 1), "volatility": vol,
            "max_drawdown": float(drawdown(index).min())}


# 명세서 3.8: 비교표의 최대 낙폭은 최근 252거래일, 현재 비중 고정
MDD_DAYS = 252


def compare(weights: np.ndarray, weekly: pd.DataFrame, bench_weekly: pd.Series, daily_krw: pd.DataFrame,
            bench_daily: pd.Series) -> dict:
    """벤치마크 비교표(명세서 3.8). 표의 열은 weights와 같은 순서다."""
    # 원화 현금은 수익률이 없어 열 전체가 결측이다. 0으로 채우지 않으면 공통 구간이 사라진다
    # 현금만 있으면 표에 날짜 행이 없어 벤치마크 날짜로 행을 만든 뒤 채운다
    weekly = weekly.reindex(bench_weekly.index.union(weekly.index))
    weekly = weekly.apply(lambda c: c.fillna(0.0) if c.isna().all() else c)
    joined = pd.concat([weekly, bench_weekly.rename("bench")], axis=1).dropna()
    r_p = joined.drop(columns="bench").to_numpy() @ weights
    r_b = joined["bench"].to_numpy()
    # 현금만이거나 공통 구간이 2주 미만이면 베타·상관을 정할 수 없다(NaN은 JSON으로 못 보낸다)
    defined = len(joined) >= 2 and np.std(r_p) > 0 and np.std(r_b) > 0
    beta = float(np.cov(r_p, r_b)[0, 1] / np.var(r_b, ddof=1)) if defined else None
    corr = float(np.corrcoef(r_p, r_b)[0, 1]) if defined else None
    start = joined.index[0] if len(joined) else bench_daily.index[0]

    # 가격이 0인 날(시세 없음)의 수익률은 inf가 되어 0으로 본다
    daily = pd.concat([daily_krw, bench_daily.rename("bench")], axis=1).loc[start:]
    rets = daily.pct_change().replace([np.inf, -np.inf], np.nan).fillna(0.0).iloc[1:].tail(MDD_DAYS)
    port = rets.drop(columns="bench").to_numpy() @ weights
    return {"beta": beta, "correlation": corr, "common_start": start,
            "max_drawdown": {"portfolio": _mdd(port), "benchmark": _mdd(rets["bench"].to_numpy())}}


def _mdd(returns: np.ndarray) -> float:
    level = np.cumprod(1 + returns)
    return float(min(0.0, (level / np.maximum.accumulate(level) - 1).min())) if len(level) else 0.0
