"""적립식 시뮬레이션(JMC-90, 명세서 3.8). 매월 매수를 수량 이력으로 만들어 성과 함수(risk/performance.py)에 넣는다.

매수 하나를 스냅숏 하나로 두면 valuation의 flows가 그달 낸 돈, index가 입출금을 뺀 시간가중 지수가 된다.
"""
import math

import pandas as pd

from risk.performance import History

MODES = ("share", "amount")


def buy_days(close_krw: pd.Series, start: pd.Timestamp) -> pd.DatetimeIndex:
    # 가격표는 시세가 없는 날을 0으로 채운다. 그날 사면 0원에 산 셈이 되어 다음 거래일로 미룬다
    traded = close_krw[(close_krw.index >= start) & (close_krw > 0)]
    return pd.DatetimeIndex(traded.groupby(traded.index.to_period("M")).head(1).index)


def dca_history(close_krw: pd.Series, start: pd.Timestamp, mode: str, key: str,
                amount_krw: int | None = None) -> History:
    if mode not in MODES:
        raise ValueError(mode)
    shares, cash, out = 0, 0.0, []
    for d in buy_days(close_krw, start):
        price = float(close_krw[d])
        if mode == "share":
            shares += 1
        else:
            # 국내 주식은 소수점 매수가 안 돼 정수 주만 사고 남은 돈은 다음 달로 넘긴다(사용자 결정 2026-12-16)
            cash += amount_krw
            n = math.floor(cash / price)
            shares += n
            cash -= n * price
        # share 모드도 cash:KRW 열을 두어 두 모드가 같은 가격표를 쓴다
        out.append((d, {key: shares, "cash:KRW": cash}))
    return out
