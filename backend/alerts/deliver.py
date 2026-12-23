"""알림 한 건을 저장하고 접속 중인 브라우저로 보낸다(명세서 4.5). 컨슈머와 일별 명령이 같이 쓴다."""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from rest_framework.fields import DateTimeField

from alerts.models import Alert

logger = logging.getLogger(__name__)
# REST 응답과 WebSocket 메시지의 시각 문자열이 같아야 프론트가 두 곳에서 받은 한 건을 같게 다룬다
_iso = DateTimeField().to_representation


def group_name(user_id: int) -> str:
    return f"user_{user_id}"


def serialize(a: Alert) -> dict:
    return {"id": a.id, "type": a.type, "payload": a.payload, "created_at": _iso(a.created_at),
            "read_at": _iso(a.read_at) if a.read_at else None}


def _send(user_id: int, message: dict) -> None:
    try:
        async_to_sync(get_channel_layer().group_send)(group_name(user_id), {"type": "alert.message", "alert": message})
    except Exception:
        # Redis가 꺼져도 저장은 남는다. 접속해 있지 않던 사용자처럼 다음 GET /alerts로 받는다
        logger.warning("alert push failed: user=%s id=%s", user_id, message["id"], exc_info=True)


def deliver(user_id: int, type: str, alert_id: str, payload: dict, instrument=None) -> Alert | None:
    """새로 저장했으면 그 행을, 이미 있던 alert_id면 None을 돌려준다."""
    a, created = Alert.objects.get_or_create(
        user_id=user_id, alert_id=alert_id, defaults={"type": type, "payload": payload, "instrument": instrument})
    if not created:
        return None
    # 커밋 전에 보내면 브라우저가 받은 id로 PATCH했을 때 행이 아직 없을 수 있다
    transaction.on_commit(lambda: _send(user_id, serialize(a)))
    return a
