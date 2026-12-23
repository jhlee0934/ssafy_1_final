"""alert.event·disclosure.new를 받는 사람별 알림으로 바꾼다(명세서 4.5)."""
import json
import logging
from datetime import datetime

from django.contrib.auth import get_user_model
from django.db import DataError, close_old_connections, transaction

from alerts.deliver import deliver
from market.models import Disclosure, Instrument, Watchlist
from portfolio.models import Holding

logger = logging.getLogger(__name__)
TOPICS = ["alert.event", "disclosure.new"]
# 명세서 4.5의 type별 payload. name은 alert.event에 없어 Instrument에서 채운다
EVENT_FIELDS = {"surge": ("price", "day_return", "multiple"), "stoploss": ("price", "stop_price")}


def _instrument(msg: dict) -> Instrument | None:
    return Instrument.objects.filter(market=msg.get("market"), symbol=msg.get("symbol")).first()


def display_name(inst: Instrument) -> str | None:
    # DART 법인명 원문은 뒤에 공백이 붙어 온다(JMC-46 리뷰)
    return (inst.name or "").strip() or None


def _holders(inst: Instrument) -> set[int]:
    return set(Holding.objects.filter(instrument=inst).values_list("portfolio__user_id", flat=True))


def _skip(reason: str, msg) -> int:
    # 메시지를 통째로 남기지 않는다. 손절선 알림은 값과 alert_id 끝에 user_key가 있고, 이 값은 밖으로 내지 않는다(명세서 4.2)
    seen = {k: msg.get(k) for k in ("type", "market", "symbol", "source_id")} if isinstance(msg, dict) else type(msg).__name__
    logger.warning("alert skipped (%s): %s", reason, seen)
    return 0


def _send_all(users, type: str, alert_id: str, payload: dict, inst: Instrument) -> int:
    return sum(deliver(u, type, alert_id, payload, inst) is not None for u in users)


def handle_event(msg: dict) -> int:
    kind, alert_id = msg.get("type"), msg.get("alert_id")
    if not isinstance(kind, str) or kind not in EVENT_FIELDS or not alert_id:
        return _skip("bad alert.event", msg)
    inst = _instrument(msg)
    if inst is None:
        return _skip("unknown instrument", msg)
    payload = {"market": inst.market, "symbol": inst.symbol, "name": display_name(inst), "currency": inst.currency,
               **{f: msg.get(f) for f in EVENT_FIELDS[kind]}}
    if kind == "surge":
        return _send_all(_holders(inst), kind, alert_id, payload, inst)
    user = get_user_model().objects.filter(user_key=msg.get("user_key")).first()
    # Kafka가 꺼진 동안 지운 손절선은 해제가 Flink에 못 가 알림이 계속 올 수 있다(설계 6절). 지금 손절선이 없으면 버린다
    if user is None or not Holding.objects.filter(portfolio__user=user, instrument=inst, stop_price__isnull=False).exists():
        return _skip("no such stoploss", msg)
    return _send_all([user.id], kind, alert_id, payload, inst)


def handle_disclosure(msg: dict) -> int:
    source_id, title = msg.get("source_id"), msg.get("title")
    if not source_id or not title:
        return _skip("bad disclosure.new", msg)
    inst = _instrument(msg)
    if inst is None:
        return _skip("unknown instrument", msg)
    try:
        filed_at = datetime.fromisoformat(msg["filed_at"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        return _skip("bad filed_at", msg)
    Disclosure.objects.get_or_create(instrument=inst, source_id=source_id, defaults={
        "filed_at": filed_at, "form": msg.get("form") or "", "title": title,
        "event_type": msg.get("event_type"), "url": msg.get("url")})
    users = _holders(inst) | set(Watchlist.objects.filter(instrument=inst).values_list("user_id", flat=True))
    payload = {"market": inst.market, "symbol": inst.symbol, "name": display_name(inst), "title": title,
               "url": msg.get("url"), "form": msg.get("form")}
    # 행이 새것인지로 거르지 않는다(명세서 4.5): 배치가 먼저 넣은 공시도 알려야 한다. 중복은 alert_id가 거른다
    return _send_all(users, "disclosure", f"disclosure:{inst.market}:{source_id}", payload, inst)


def handle(topic: str, msg: dict) -> int:
    if not isinstance(msg, dict):
        return _skip("not an object", msg)
    return handle_disclosure(msg) if topic == "disclosure.new" else handle_event(msg)


def commit_start(consumer, partitions) -> None:
    """커밋한 자리가 없는 파티션에 지금의 끝을 커밋해 둔다. subscribe의 on_assign으로 쓴다."""
    # auto.offset.reset=latest는 커밋이 생기기 전까지 뜰 때마다 '그때의 끝'에서 시작한다. 조용한 토픽의 첫 메시지가
    # 컨슈머가 내려가 있는 사이에 오면 그 메시지를 건너뛴다. 처음 배정받을 때 자리를 정해 두면 다시 떠도 거기서 읽는다
    # 조회에 실패한 파티션도 offset이 음수로 온다. 그것까지 끝으로 커밋하면 밀린 메시지를 건너뛴다
    fresh = [p for p in consumer.committed(partitions, timeout=10) if p.offset < 0 and p.error is None]
    for p in fresh:
        p.offset = consumer.get_watermark_offsets(p, timeout=10)[1]
    if fresh:
        consumer.commit(offsets=fresh, asynchronous=False)


def run(consumer, stop=lambda: False) -> None:
    """메시지마다 처리한 뒤 커밋한다. 처리 중 DB 장애 같은 예외는 커밋하지 않고 올려 프로세스를 끝낸다(다시 뜨면 그 메시지부터 읽는다)."""
    while not stop():
        m = consumer.poll(1.0)
        # 오래 조용하다 온 메시지가 끊긴 DB 연결을 쓰지 않게 한다
        close_old_connections()
        if m is None:
            continue
        if m.error():
            logger.warning("kafka error: %s", m.error())
            continue
        try:
            msg = json.loads(m.value())
        except (TypeError, ValueError):
            logger.warning("alert skipped (bad json): topic=%s offset=%s", m.topic(), m.offset())
        else:
            try:
                # 한 메시지의 알림은 모두 저장되거나 모두 안 된다. 전송(on_commit)도 그 뒤에 나간다
                with transaction.atomic():
                    sent = handle(m.topic(), msg)
            except (DataError, UnicodeError):
                # 열 길이를 넘는 값이나 DB로 보낼 수 없는 글자(짝 없는 서로게이트)처럼 다시 읽어도 똑같이 실패하는 메시지다.
                # 올리면 그 자리에서 되풀이해 죽어 뒤의 알림이 모두 막히므로 건너뛴다. DB 장애(OperationalError 등)는 올려 다시 읽게 한다.
                # TypeError·ValueError 전체를 잡지는 않는다: 코드 버그라면 멈춰야 알림이 조용히 사라지지 않는다
                logger.warning("alert skipped (rejected): topic=%s offset=%s", m.topic(), m.offset(), exc_info=True)
            else:
                if sent:
                    logger.info("%s → 알림 %d건", m.topic(), sent)
        consumer.commit(message=m, asynchronous=False)
