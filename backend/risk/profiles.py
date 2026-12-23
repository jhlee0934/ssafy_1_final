"""투자성향 기준선(명세서 3.6, 설계 2026-12-08 4.1~4.3). 모두 초기값이고 이 상수 한 곳에서만 바꾼다."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    """rec_risk_cap(추천용 위험 점수 상한)과 card_cap(카드 한 장 최대 비중)은 큐레이션이 쓰는 설계 6.3의 초기값이다.
    발표용 백테스트로 확인한다. sigma_mult는 목표 변동성을 낼 때 시장 지수 σ에 곱하는 국내 배수다(설계 4.3).
    kr_sigma_cap은 국내 몫 목표의 상한이다: 국내 지수 σ가 위기 때 치솟으면 목표도 같이 올라 경고가 꺼지기 때문이다
    (2026-12-08 심리·변동성 스터디, 정훈 결정)."""
    asset_limit: float
    cluster_limit: float
    rec_risk_cap: int
    card_cap: float
    sigma_mult: float
    kr_sigma_cap: float


PROFILES = {
    "stable": Profile(0.20, 0.40, 60, 0.10, 0.6, 0.15),
    "neutral": Profile(0.30, 0.50, 70, 0.15, 1.0, 0.25),
    "aggressive": Profile(0.40, 0.60, 80, 0.20, 1.3, 0.35),
}

GROUPS = ("stock", "bond", "cash")
TEMPLATES = {
    "stable": {"stock": 0.30, "bond": 0.50, "cash": 0.20},
    "neutral": {"stock": 0.55, "bond": 0.30, "cash": 0.15},
    "aggressive": {"stock": 0.75, "bond": 0.15, "cash": 0.10},
}
# 설계 4.2: 심리 지수가 극단(0·100)일 때 주식 기준 비율을 움직이는 최대 폭
SENTIMENT_SHIFT = 0.10
# 2026-12-08 스터디: 미국 기울기를 누르는 '평소 σ'는 SPY 20일 실현 σ의 직전 252거래일 중앙값, '현재 σ'는 마지막 20일 실현 σ
CALM_WINDOW = 20
CALM_LOOKBACK = 252
# 설계 4.3·4.4: 자산군 비율이 이 폭 안이면 경고도 조정도 하지 않는다(작은 거래를 막는다)
BAND = 0.05
CHECK_MONTHS = (2, 6, 12)
DEFAULT_CHECK_MONTHS = 6
# 설계 4.3: 배수 시뮬레이션에서 같은 배수면 미국 경고 비율이 국내보다 한 단계 높게 나와 미국 배수를 키운다(정훈 확정)
US_MULT_SCALE = 1.25
INDEX_ETF = {"kr": "069500", "us": "SPY"}
# 명세서 3.6: 시장 전체 지수 ETF는 시장 전체에 나눠 담아 자산·묶음 한도를 보지 않는다(σ_p·자산군 비율에는 넣는다).
# pipelines/collect/etf_category.csv의 broad=true 중 레버리지·인버스를 뺀 목록이다. 3배 레버리지는 σ가 지수의 세 배이고
# 인버스는 하락에 거는 상품이라 '이미 분산됨'이 맞지 않는다. 운영 컨테이너에는 분류표가 없어 상수로 두고 테스트로 맞춘다
BROAD_INDEX = frozenset({
    ("kr", "069500"), ("kr", "229200"), ("kr", "360750"), ("kr", "133690"),
    ("us", "SPY"), ("us", "QQQ"), ("us", "IWM"), ("us", "EWY"), ("us", "VOO"), ("us", "VTI"), ("us", "EFA"), ("us", "EEM"),
})
INDEX_GROUP = "asset-index"
# 명세서 3.6 1번 채우기 모드. JMC-93 V4: 소액 정수 매수는 지수 ETF 100%(core)가, 넉넉하면 지수 70% + 카드 30%(hybrid)가
# 위험 대비 수익률이 가장 높았다. auto는 카드 몫으로 카드 2장 이상을 한 주씩 살 수 있으면 hybrid, 아니면 core다
FILL_MODES = ("auto", "core", "hybrid", "stock")
HYBRID_CARD_SHARE = 0.30
AUTO_MIN_CARDS = 2
# 미국 몫이 SPY 한 주 값보다 작거나 SPY를 읽을 수 없을 때 대신 담는 국내 상장 S&P 500 ETF(TIGER 미국S&P500)
US_INDEX_FALLBACK = ("kr", "360750")
# 설계 4.4: 채권이 모자란데 가진 채권 ETF가 없을 때 조정안이 새로 넣는 ETF
BOND_ETF = {"kr": "114260", "us": "AGG"}


def sigma_mult(profile: Profile, market: str) -> float:
    return profile.sigma_mult * (US_MULT_SCALE if market == "us" else 1.0)
