"""투자성향 기준선(명세서 3.6). 모두 초기값이고 이 상수 한 곳에서만 바꾼다."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    """rec_risk_cap(추천용 위험 점수 상한)과 card_cap(카드 한 장 최대 비중)은 큐레이션이 쓰는 설계 6.3의 초기값이다.
    발표용 백테스트로 확인한다."""
    target_sigma: float
    asset_limit: float
    cluster_limit: float
    rec_risk_cap: int
    card_cap: float


PROFILES = {
    "stable": Profile(0.08, 0.20, 0.40, 60, 0.10),
    "neutral": Profile(0.14, 0.30, 0.50, 70, 0.15),
    "aggressive": Profile(0.22, 0.40, 0.60, 80, 0.20),
}
