from channels.generic.websocket import AsyncJsonWebsocketConsumer

from alerts.deliver import group_name


class AlertConsumer(AsyncJsonWebsocketConsumer):
    """ws/alerts/ (명세서 4.5). 서버가 보내기만 한다."""

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close()
            return
        self.group = group_name(user.id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def alert_message(self, event):
        await self.send_json(event["alert"])
