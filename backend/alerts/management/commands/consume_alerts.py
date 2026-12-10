import signal

from django.conf import settings
from django.core.management.base import BaseCommand

from alerts.consume import TOPICS, commit_start, run


class Command(BaseCommand):
    help = "alert.event와 disclosure.new를 읽어 알림을 저장하고 WebSocket으로 보낸다(명세서 4.5). 상시 실행."

    def handle(self, *args, **options):
        from confluent_kafka import Consumer

        consumer = Consumer({
            "bootstrap.servers": settings.KAFKA_BOOTSTRAP,
            "group.id": "django-alerts",
            # 처음 뜰 때 일주일 치 지난 공시를 한꺼번에 알리지 않는다. 그 자리는 commit_start가 바로 커밋해 두어,
            # 그 뒤로는 메시지를 하나도 처리하기 전에 다시 떠도 커밋한 자리부터 읽는다
            "auto.offset.reset": "latest",
            # 처리한 뒤에만 커밋한다. 죽었다 뜨면 다시 읽고 중복은 alert_id가 거른다
            "enable.auto.commit": False,
        })
        stopping = []
        signal.signal(signal.SIGTERM, lambda *_: stopping.append(True))
        consumer.subscribe(TOPICS, on_assign=commit_start)
        self.stdout.write(f"consume_alerts: {settings.KAFKA_BOOTSTRAP} {TOPICS}")
        try:
            run(consumer, stop=lambda: bool(stopping))
        except KeyboardInterrupt:
            pass
        finally:
            consumer.close()
