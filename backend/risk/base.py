"""요청마다 쓸 기준 비율(설계 2026-12-08 4.1). evaluate·proposal·curation과 저장 포트폴리오 평가가 같이 쓴다."""
from risk.profiles import TEMPLATES


def base_allocation(user, profile_key: str) -> dict[str, float]:
    # 요청 성향이 저장된 성향과 다르면 성향을 바꿔 미리 보는 중이라 그 성향의 템플릿을 쓴다
    if (getattr(user, "is_authenticated", False) and user.risk_profile == profile_key
            and user.stock_pct is not None):
        return {"stock": user.stock_pct / 100, "bond": user.bond_pct / 100, "cash": user.cash_pct / 100}
    return dict(TEMPLATES[profile_key])
