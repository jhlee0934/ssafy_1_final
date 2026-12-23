import sys
from pathlib import Path

import pytest

STREAM = Path(__file__).resolve().parents[1]
# 프로듀서는 수집 쪽 common·kis·kr_dart를 같은 방식으로 가져온다(streamlib.py 머리말)
sys.path.insert(0, str(STREAM.parent / "collect"))
sys.path.insert(0, str(STREAM))


class FakeProducer:
    """confluent_kafka.Producer 대신 보낸 것을 모은다."""

    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, **kw):
        self.sent.append((topic, key, value))

    def poll(self, timeout=0):
        return 0

    def flush(self, timeout=10):
        return 0


# 테스트 모듈이 `from conftest import ...`로 가져오면 pipelines/collect/tests/conftest와 모듈 이름이 겹쳐
# 두 폴더를 함께 돌릴 때 먼저 올라온 쪽이 이긴다. 그래서 fixture로 넘긴다
@pytest.fixture
def producer():
    return FakeProducer()
