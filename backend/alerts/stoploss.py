"""손절선을 Flink 알림 잡으로 보낸다(명세서 2.6 rule.stoploss, 4.2 손절선 규칙)."""
from django.db import transaction
from django.db.models import Max

from alerts import kafka
from portfolio.models import Holding

TOPIC = "rule.stoploss"


def stop_prices(user) -> dict[tuple[str, str], float]:
    """(market, symbol) → 그 사용자의 모든 포트폴리오 손절선 중 가장 높은 값."""
    rows = (Holding.objects.filter(portfolio__user=user, stop_price__isnull=False)
            .values_list("instrument__market", "instrument__symbol").annotate(stop=Max("stop_price")))
    return {(market, symbol): stop for market, symbol, stop in rows}


def publish(user_key: str, keys, current: dict) -> None:
    for market, symbol in keys:
        # 키에 user_key를 붙여야 compact 토픽에서 사용자마다 마지막 값이 남는다
        kafka.send(TOPIC, f"{market}:{symbol}:{user_key}",
                   {"market": market, "symbol": symbol, "user_key": user_key, "stop_price": current.get((market, symbol))})


def publish_changes(user, before: dict) -> None:
    """before(저장 전 stop_prices)와 달라진 종목만 커밋 뒤에 보낸다. 롤백되면 보내지 않는다."""
    def run():
        after = stop_prices(user)
        publish(user.user_key, [k for k in before.keys() | after.keys() if before.get(k) != after.get(k)], after)
    transaction.on_commit(run)
