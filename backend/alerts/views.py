from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from alerts.deliver import serialize
from alerts.models import Alert

LIMIT = 50  # 명세서 4.3


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def alerts(request):
    # 같은 시각에 만든 알림도 순서가 흔들리지 않게 id로 한 번 더 가른다
    rows = Alert.objects.filter(user=request.user).order_by("-created_at", "-id")[:LIMIT]
    return Response([serialize(a) for a in rows])


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def alert_detail(request, pk: int):
    # 이미 읽은 건은 처음 읽은 시각을 그대로 둔다
    Alert.objects.filter(pk=pk, user=request.user, read_at__isnull=True).update(read_at=timezone.now())
    # 남의 알림도 없는 것과 같이 404로 답해 id가 있는지 알리지 않는다
    a = Alert.objects.filter(pk=pk, user=request.user).first()
    if a is None:
        raise NotFound("알림이 없습니다.")
    return Response(serialize(a))
