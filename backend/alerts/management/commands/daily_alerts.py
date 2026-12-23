from django.core.management.base import BaseCommand

from alerts.daily import run


class Command(BaseCommand):
    help = "점검일·급한 변화·심리 전환 알림을 만든다. 일별 배치 뒤, 주말에도 날마다 돌린다(설계 2026-12-10 7절)."

    def handle(self, *args, **options):
        sent = run()
        self.stdout.write("daily_alerts: " + ", ".join(
            f"{k} {sent[k]}건" for k in ("checkup", "urgent", "sentiment", "skipped")))
