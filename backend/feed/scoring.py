"""피드 종목 가중치(명세서 4.4): 보유 비중 + 관심 0.1 + 누른 횟수 × 0.05(상한 0.25)."""
from datetime import date

from market.models import FxDaily
from market.queries import latest_close

WATCH_BONUS = 0.1
CLICK_STEP = 0.05
CLICK_CAP = 0.25


def key(market: str, symbol: str) -> str:
    return f"{market}:{symbol}"


def holding_weights(holdings) -> dict[str, float]:
    """보유 종목의 원화 평가액 ÷ (보유 + 현금) 합계. 현금은 분모에만 들어간다(계획서 Decisions).
    포트폴리오가 여럿이면 모두 합친 보유를 받는다. 같은 종목은 평가액을 더한다."""
    fx = FxDaily.objects.order_by("-date").values_list("usdkrw", flat=True).first()
    today = date.today()
    values, total = {}, 0.0
    for h in holdings.select_related("instrument"):
        if h.instrument is None:
            rate = 1.0 if h.cash_currency == "KRW" else fx
            total += h.quantity * rate if rate else 0.0
            continue
        price = latest_close(h.instrument, today)
        rate = 1.0 if h.instrument.currency == "KRW" else fx
        # 시세나 환율이 없는 종목은 평가액을 알 수 없어 비중에서 뺀다
        if price is None or not rate:
            continue
        v = price * h.quantity * rate
        k = key(h.instrument.market, h.instrument.symbol)
        values[k] = values.get(k, 0.0) + v
        total += v
    return {k: v / total for k, v in values.items()} if total > 0 else {}


def symbol_weights(holding: dict[str, float], watch: set[str], clicks: dict[str, int]) -> dict[str, float]:
    out = {}
    for k in set(holding) | watch | set(clicks):
        w = holding.get(k, 0.0) + (WATCH_BONUS if k in watch else 0.0) + min(clicks.get(k, 0) * CLICK_STEP, CLICK_CAP)
        if w > 0:
            out[k] = w
    return out


def dedupe(items: list[dict]) -> list[dict]:
    # 같은 기사를 여러 언론사가 그대로 받아 쓰면 제목이 같다. 점수가 가장 높은 하나만 남긴다.
    # 종목이 다르면 따로 센다: 공시 제목은 양식 이름(10-Q)이라 겹친다. 한 기사가 두 종목에 걸린 것은 merge_symbols가 합친다
    best: dict[tuple, dict] = {}
    for it in items:
        t = (it["type"], it["market"], it["symbol"], " ".join(it["title"].split()))
        if t not in best or it["score"] > best[t]["score"]:
            best[t] = it
    return sorted(best.values(), key=lambda i: -i["score"])


def merge_symbols(items: list[dict]) -> list[dict]:
    """점수순 항목에서 같은 기사(원문 링크가 같음)를 한 항목으로 합치고 걸린 종목을 symbols에 모은다(점수 높은 종목 먼저)."""
    # 한 기사가 여러 종목 검색에 걸리면 종목마다 따로 색인된다(index_es.py). 공시는 종목마다 다른 문서라 합치지 않는다
    seen: dict[str, dict] = {}
    out = []
    for it in items:
        pair = {"market": it["market"], "symbol": it["symbol"]}
        first = seen.get(it["url"]) if it["type"] == "news" else None
        if first is None:
            it = {**it, "symbols": [pair]}
            out.append(it)
            if it["type"] == "news":
                seen[it["url"]] = it
        elif pair not in first["symbols"]:
            first["symbols"].append(pair)
    return out


def cap_per_symbol(items: list[dict], n: int) -> list[dict]:
    """종목·종류마다 점수 상위 n건. 지금은 ES collapse가 색인마다 이미 잘라 걸리는 일이 없는 안전장치다.
    ES 질의가 바뀌어도 한 종목이 피드를 다 채우지 않게, 응답을 만드는 마지막 자리에서 보장한다."""
    # 뉴스와 공시를 따로 센다. 합쳐서 자르면 점수가 높은 새 뉴스가 보유 종목 공시 자리를 다 가져간다
    seen: dict[tuple, int] = {}
    out = []
    for it in items:
        k = (it["type"], it["market"], it["symbol"])
        if seen.get(k, 0) < n:
            seen[k] = seen.get(k, 0) + 1
            out.append(it)
    return out
