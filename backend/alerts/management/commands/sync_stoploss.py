from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from alerts import kafka
from alerts.stoploss import publish, stop_prices


class Command(BaseCommand):
    help = "지금 DB의 손절선을 rule.stoploss로 전부 다시 보낸다(Kafka를 새로 만들었거나 꺼진 동안 저장이 있었을 때)."

    def handle(self, *args, **options):
        sent = 0
        users = get_user_model().objects.filter(portfolios__holdings__stop_price__isnull=False).distinct()
        for user in users:
            current = stop_prices(user)
            publish(user.user_key, current, current)
            sent += len(current)
        kafka.flush()
        self.stdout.write(f"rule.stoploss {sent}건")
