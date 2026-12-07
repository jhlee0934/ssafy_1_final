"""추천 점수 가치 갈래 실험 (설계 docs/superpowers/specs/2026-12-05-recommend-value-flow-design.md 6.1).

값·점수 함수는 국내 채택(2026-12-07)으로 서비스 배치(recommend_score.py)로 옮겼고 실험도 같은 함수를 쓴다.
"""
import pandas as pd

from recommend_score import lagged_fin, score_value, total_score, value_values  # noqa: F401  experiment·테스트가 이 이름으로 쓴다


def total4(pdf: pd.DataFrame) -> pd.Series:
    """네 갈래 균등 평균(서비스 국내 총점과 같다)."""
    return total_score(pdf, value=True)
