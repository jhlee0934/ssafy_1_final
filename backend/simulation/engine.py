"""점검일마다 서비스 조정안을 부르고 그대로 따른다(JMC-76). 계획 docs/superpowers/plans/2026-12-09-rebalance-simulation.md Task 4."""
import json
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
from django.core.serializers.json import DjangoJSONEncoder
from rest_framework.exceptions import ValidationError

from market.asof import pinned
from risk.allocation import asset_group
from risk.data import Unavailable
from risk.performance_data import BENCHMARKS, load_prices_krw
from risk.profiles import CHECK_MONTHS, TEMPLATES
from risk.views import propose_holdings

# 점검일 격자는 2개월이다(model/rebalance_sim/inputs.py STEP_MONTHS). 6·12개월 주기는 격자에서 건너뛴다
GRID_MONTHS = 2
# 지수 변형이 주식 몫을 채우는 ETF. 성과 화면의 벤치마크와 같은 둘이다
INDEX_ETF = dict(BENCHMARKS.values())


@dataclass
class State:
    profile: str
    seed_krw: int
    check_months: int
    variant: str
    # 조정안의 채우기 모드(명세서 3.6 1번). 기본 stock은 저장된 sim@1 결과를 그대로 내고, auto가 서비스 API 기본이다
    fill_mode: str = "stock"
    holdings: list[dict] = None
    prev: dict | None = None
    checks: list[dict] = field(default_factory=list)

    def __post_init__(self):
        # 설계 결정: 시작은 전액 원화 현금이다
        if self.holdings is None:
            self.holdings = [{"cash_currency": "KRW", "quantity": self.seed_krw}]


def states(profiles, seeds, variants=("managed", "hold"), fill_mode="stock", months=CHECK_MONTHS) -> list[State]:
    out = []
    for p in profiles:
        for s in seeds:
            for v in variants:
                if v == "hold":
                    # 조정 안 함: 첫 점검일에 한 번 맞춘 뒤 끝까지 그대로 둔다
                    out.append(State(p, s, 0, "hold", fill_mode))
                else:
                    # index: 카드 대신 지수 ETF로 주식 몫을 채운다. 같은 틀에서 종목 고르기의 몫을 떼어 보려는 비교다
                    out += [State(p, s, m, v, "stock" if v == "index" else fill_mode) for m in months]
    return out


def due(state: State, k: int) -> bool:
    """격자의 k번째 점검일(0부터)에 이 상태가 점검하는가."""
    if state.variant == "hold":
        return k == 0
    return k % (state.check_months // GRID_MONTHS) == 0


def apply(result: dict) -> tuple[list[dict], dict | None]:
    holdings, stock = [], {}
    for a in result["assets"]:
        if not a["quantity_after"] > 0:
            continue
        if "cash_currency" in a:
            holdings.append({"cash_currency": a["cash_currency"], "quantity": a["quantity_after"]})
            continue
        holdings.append({"market": a["market"], "symbol": a["symbol"], "asset_class": a["asset_class"],
                         "quantity": a["quantity_after"]})
        if asset_group(a) == "stock":
            stock[(a["market"], a["symbol"])] = a["weight_after"]
    total = sum(stock.values())
    # 서비스의 직전 조정 스냅숏(previous_stock_weights)처럼 주식 안 비중으로 넘긴다
    return holdings, ({k: v / total for k, v in stock.items()} if total > 0 else None)


class _Encoder(DjangoJSONEncoder):
    def default(self, o):
        if isinstance(o, np.generic):
            return o.item()
        return super().default(o)


def _plain(x):
    # JSONField에 넣을 수 있게 날짜·numpy 값을 기본형으로 바꾼다
    return json.loads(json.dumps(x, cls=_Encoder))


def record(day: date, result: dict | None, error: str | None, applied: bool, holdings: list[dict]) -> dict:
    r = result or {}
    a = r.get("allocation", {})
    return _plain({
        "date": day, "as_of": r.get("as_of"), "applied": applied, "error": error, "steps": r.get("steps", []),
        "fill_mode": r.get("fill_mode"),
        "nothing_to_do": r.get("nothing_to_do"),
        "allocation": {k: a.get(k) for k in ("base", "applied", "before", "after")},
        "sentiment": a.get("sentiment"), "market_share": a.get("market_share"), "target_sigma": r.get("target_sigma"),
        "sigma": {k: (r.get(k) or {}).get("sigma_p") for k in ("before", "after")},
        "trades": [{k: x.get(k) for k in ("market", "symbol", "name", "cash_currency", "quantity_before",
                                          "quantity_after", "diff_krw")}
                   for x in r.get("assets", []) if x.get("diff_krw")],
        "cards": [{k: c.get(k) for k in ("market", "symbol", "name")} for c in r.get("cards", [])],
        "remaining": [w["type"] for w in r.get("remaining", [])],
        "unplaced": r.get("unplaced", []),
        # 카드 규칙(JMC-89)이 한 종목에 쏠리는지 본다. 지수 ETF는 그릇이라 개별 주식만 센다
        "top_weight": max((x["weight_after"] for x in r.get("assets", [])
                           if "market" in x and not x.get("is_etf") and asset_group(x) == "stock"), default=None),
        "holdings": holdings,
    })


def buy_index(state: State, day: date) -> None:
    """지수 변형의 첫 점검: 성향 템플릿의 주식 몫을 두 시장 지수 ETF에 반씩 산다(관리 실행의 첫 시장 몫 0.5·0.5와 같다)."""
    keys = [f"{m}:{s}" for m, s in INDEX_ETF.items()]
    # 점검일이 한 시장의 휴장일이면 직전 종가로 산다
    close = load_prices_krw(keys, day - timedelta(days=10), day).ffill().iloc[-1]
    each = state.seed_krw * TEMPLATES[state.profile]["stock"] / len(keys)
    stocks = [{"market": m, "symbol": s, "quantity": int(each // close[f"{m}:{s}"])} for m, s in INDEX_ETF.items()]
    spent = sum(h["quantity"] * close[f"{h['market']}:{h['symbol']}"] for h in stocks)
    state.holdings = [*stocks, {"cash_currency": "KRW", "quantity": round(state.seed_krw - spent)}]


def run_check(state: State, day: date) -> None:
    # 지수 변형은 카드를 하나도 고르지 않는다(cards=[]). 그러면 조정안이 모자란 주식 몫을 가진 주식(지수 ETF)을
    # 같은 비율로 늘려 채운다(설계 4.4 1번). 첫 점검의 매수는 조정안 밖이라 기록의 trades에 나오지 않는다
    if state.variant == "index" and not state.checks:
        buy_index(state, day)
    mode = {} if state.fill_mode == "stock" else {"fill_mode": state.fill_mode}
    try:
        with pinned(day):
            result = propose_holdings(state.holdings, state.profile, dict(TEMPLATES[state.profile]), state.prev,
                                      cards=[] if state.variant == "index" else None, **mode)
    except (Unavailable, ValidationError) as e:
        state.checks.append(record(day, None, f"{type(e).__name__}: {e}", False, state.holdings))
        return
    # nothing_to_do는 경고(remaining)만 남아도 거짓이다. 거래가 없는데 반영으로 치면 직전 조정 비중(prev)이
    # 흘러간 비중으로 바뀌어 다음 덜기의 기준이 사라진다(설계 4.4)
    applied = any(a.get("diff_krw") for a in result["assets"])
    if applied:
        state.holdings, state.prev = apply(result)
    state.holdings = _plain(state.holdings)
    state.checks.append(record(day, result, None, applied, state.holdings))
