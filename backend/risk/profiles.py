"""투자성향 기준선(명세서 3.6). 모두 초기값이고 이 상수 한 곳에서만 바꾼다."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    target_sigma: float
    asset_limit: float
    cluster_limit: float
    score_cap: int


PROFILES = {
    "stable": Profile(0.08, 0.20, 0.40, 40),
    "neutral": Profile(0.14, 0.30, 0.50, 60),
    "aggressive": Profile(0.22, 0.40, 0.60, 80),
}
