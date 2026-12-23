"""서비스가 '최신 as_of'로 읽는 날짜를 과거 날짜로 고정한다(주기별 시뮬레이션 JMC-76).

시뮬레이션은 점검일마다 서비스 조정안 함수를 그대로 부른다. 그 함수들은 시장별 최신 배치 결과를 읽으므로,
고정 중에는 고정한 날 이하에서 가장 늦은 날을 최신으로 본다.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date

_DAY: ContextVar[date | None] = ContextVar("pinned_day", default=None)


def pinned_day() -> date | None:
    return _DAY.get()


@contextmanager
def pinned(day: date):
    token = _DAY.set(day)
    try:
        yield
    finally:
        _DAY.reset(token)
