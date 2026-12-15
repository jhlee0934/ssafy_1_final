"""군집 계산(명세서 3.5, 설계 docs/superpowers/specs/2026-12-04-joint-cluster-design.md).

Spark 없이 numpy·scipy만 쓴다. 서비스 배치 cluster.py와 실험 model/cluster_eval이 같은 함수를 써서
실험에서 고른 값이 서비스에 그대로 옮겨진다.
"""
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

# 설계 5.1: 완결된 105주 종가 → 주간 수익률 104개, 대상은 그중 83주(80%) 이상
WEEKS = 104
MIN_WEEKS = 83
METHOD = "cluster@2"
# 설계 5.3의 1·2번 시작값: 초기 K = 지금 국내 25 + 미국 30. 응집도 미달·20종목 이상 군집을 40종목당 1개로 최대 2번 다시 나눈다
K = 55
SPLIT_MIN = 20
SPLIT_PER = 40
SPLIT_ROUNDS = 2
# 설계 5.3의 6·8번, 5.6 트리 API: 중심 종목 후보 수, 상위 군집 수, 트리에 싣는 종목 수
HUB_TOP = 5
# 명세서 3.5의 5번: 상위 군집은 Ward 20개. 2018~2026 월별 검증에서 평균 연결 12개는 가장 큰 상위 군집이 30%를 넘은 달이
# 108개월 중 62개월(최고 58%), Ward 16개는 2개월, Ward 20개는 0개월(최고 30%)이었다
K_TOP = 20
PARENT_LINKAGE = "ward"
# 명세서 3.5의 5번 최상위(스타일) 묶음 수. 지도의 첫 화면이 이만큼만 보인다
K_STYLE = 4
MEMBERS_TOP = 20
SECTOR_TOP = 5
# 군집 지도(명세서 5.2 /clusters)가 확대했을 때 종목끼리 잇는 선: 종목마다 잔차 상관이 가장 큰 상대 LINK_PER개 중 LINK_MIN 이상.
# 0.3은 핵심 종목 평균 대표성(군집 평균과의 상관, 2026-12-04 0.32)쯤이라 군집 안에서도 유난히 같이 움직이는 쌍만 남는다
LINK_PER = 2
LINK_MIN = 0.3
# 지도가 비슷한 군집끼리 가까이 놓으려고 군집마다 평균 상관이 큰 다른 군집 NEAR_TOP개를 남긴다
NEAR_TOP = 5
# batch_cluster.cluster_name·parent_name이 varchar(100)이다
NAME_MAX = 100
# 명세서 3.5의 4번: 평균 연결은 무관한 종목(유의하지 않아 상관 0, 거리가 모두 같다)을 사슬처럼 이어 붙여
# 2026-12-01에 한 군집에 국내 95%·미국 50%가 몰렸다. ward는 15%·34%였다(complete는 국내가 16개로만 나뉘었다)
LINKAGE = "ward"
# 명세서 3.5의 5번: 군집 안 평균 잔차 상관이 이보다 낮으면 묶음으로 쓰지 않는다. 2026-12-01 ward에서 국내 359종목(0.061),
# 미국 1,718종목(0.016)·597종목(0.057) 군집은 서로 무관한 종목이 남아 모인 것인데 대형주 이름이 붙었다. 그다음으로 낮은 군집은 국내 0.179, 미국 0.141이었다
MIN_COHESION = 0.1
# 명세서 3.5 ETF 배정: 업종·테마 ETF를 붙일 핵심 소속 평균 상관 하한.
# 0.15에서 XLY(경기소비재)가 소재·화학 군집에 0.24로 붙어 그것만 빠지는 0.25로 올렸다(2026-12-04 군집, 나머지 최저 0.27)
MIN_ETF_CORR = 0.25


def weekly_returns(close: pd.DataFrame) -> pd.DataFrame:
    """주(오름차순 105개) × 종목 종가 → 뒤 104주 로그수익률. 직전 주 종가가 없으면 NaN, MIN_WEEKS 미만 종목은 뺀다."""
    # shift는 바로 앞 주만 본다: 한 주를 건너뛴 종가로 수익률을 만들면 두 주치가 한 주로 들어간다(설계 5.1)
    r = np.log(close / close.shift(1)).iloc[1:]
    return r.loc[:, r.notna().sum() >= MIN_WEEKS]


def sqrt_cap_weights(cap: np.ndarray) -> np.ndarray:
    """시장 수익률 비중 ∝ √시가총액(설계 5.2). 모르는 종목은 0. 모두 모르면 동일가중."""
    w = np.sqrt(np.where(np.isfinite(cap) & (cap > 0), cap, 0.0))
    return w / w.sum() if w.sum() > 0 else np.full(len(cap), 1.0 / len(cap))


def market_return(R: np.ndarray, w: np.ndarray) -> np.ndarray:
    """종목 × 주 수익률(NaN 허용)의 주별 가중평균. 그 주에 수익률이 없는 종목은 빼고 남은 비중으로 나눈다."""
    has = np.isfinite(R)
    ww = has * w[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(has, R, 0.0).T @ w / ww.sum(axis=0)


def residualize(R: np.ndarray, m: np.ndarray) -> np.ndarray:
    """종목 × 주 수익률을 시장 수익률에 회귀한 잔차. 계수는 종목마다 수익률이 있는 주로, 빈 주는 0(설계 5.2)."""
    has = np.isfinite(R) & np.isfinite(m)[None, :]
    n = has.sum(axis=1)
    mm = np.where(has, m[None, :], 0.0)
    rr = np.where(has, R, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_m, mean_r = mm.sum(1) / n, rr.sum(1) / n
        dm = np.where(has, mm - mean_m[:, None], 0.0)
        beta = (dm * (rr - mean_r[:, None])).sum(1) / (dm**2).sum(1)
    beta = np.nan_to_num(beta)
    e = rr - mean_r[:, None] - beta[:, None] * dm
    return np.where(has, e, 0.0)


def market_residuals(close: pd.DataFrame, cap: pd.Series) -> tuple[pd.Index, np.ndarray, np.ndarray]:
    """한 시장의 주말 종가(105주 × 종목)와 시가총액 → (남은 종목, 종목 × 104주 잔차, 그 종목의 시가총액).

    서비스 배치(cluster.py)와 실험(model/cluster_eval/joint.py)이 같은 계산을 쓰게 한곳에 둔다(설계 5.7 마지막 줄).
    """
    R, Rm, m, c = _with_market(close, cap)
    return R.columns, residualize(Rm, m), c


def _with_market(close: pd.DataFrame, cap: pd.Series):
    """주말 종가 → (주간 수익률 표, 종목 × 주 배열, 시장 수익률, 그 종목의 시가총액)."""
    R = weekly_returns(close)
    c = cap.reindex(R.columns).to_numpy(dtype=float)
    Rm = R.to_numpy().T
    return R, Rm, market_return(Rm, sqrt_cap_weights(c)), c


def annual_vol(close: pd.DataFrame, cols: pd.Index) -> np.ndarray:
    """주말 종가 → cols 종목의 104주 주간 로그수익률 표준편차(연환산, √52). market_residuals와 같은 수익률을 쓴다."""
    return weekly_returns(close)[cols].std(ddof=1).to_numpy(dtype=float) * np.sqrt(52)


def etf_residuals(close_etf: pd.DataFrame, close: pd.DataFrame, cap: pd.Series) -> tuple[pd.Index, np.ndarray]:
    """ETF 주말 종가 → (남은 ETF, ETF × 104주 잔차). 주식 군집과 같은 시장 수익률에 회귀해야 잔차끼리 상관을 비교할 수 있다."""
    m = _with_market(close, cap)[2]
    R = weekly_returns(close_etf)
    return R.columns, residualize(R.to_numpy().T, m)


def partial_corr(resid: np.ndarray, n: int) -> np.ndarray:
    """종목 × 날짜 잔차(결측 0)의 상관. 지수 하나를 통제한 편상관과 같고, 5%에서 유의하지 않은 계수는 0이다(명세서 3.5의 3번)."""
    # 분산 0인 줄(창 안 수익률이 모두 같은 종목)의 상관은 NaN이다. 아무 종목과도 묶이지 않게 0으로 둔다
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = np.nan_to_num(np.corrcoef(resid), nan=0.0)
    # t = ρ√(n−3)/√(1−ρ²)는 |ρ|에 단조라 임계 t를 임계 상관으로 바꿔 한 번에 비교한다.
    # 결측을 0으로 채운 쌍도 n을 창 길이로 둔다: 대상이 창의 80% 이상이라 차이가 작고, 쌍마다 n을 세면 N² 반복이 된다
    tc = stats.t.ppf(0.975, n - 3)
    rho[np.abs(rho) < tc / np.sqrt(n - 3 + tc**2)] = 0.0
    np.fill_diagonal(rho, 1.0)
    return rho


def cluster_labels(resid: np.ndarray, k: int, n: int) -> np.ndarray:
    """LINKAGE 계층 군집을 k개(종목이 더 적으면 종목 수)로 자른 라벨, 1부터(명세서 3.5의 3·4번)."""
    if len(resid) < 2:
        return np.ones(len(resid), dtype=int)
    # 부동소수 오차로 1 − ρ가 음수가 되면 sqrt가 NaN이다
    d = np.sqrt(np.clip(2 * (1 - partial_corr(resid, n)), 0.0, None))
    np.fill_diagonal(d, 0.0)
    # ward는 유클리드 거리를 전제한다. √(2(1−ρ))는 표준화한 잔차 사이의 유클리드 거리지만,
    # 유의하지 않은 ρ를 0으로 바꾼 뒤에는 그 보장이 없다. 군집 크기와 실험(3.5의 7번)으로 판단한다
    z = linkage(squareform(d, checks=False), method=LINKAGE)
    return fcluster(z, t=min(k, len(resid)), criterion="maxclust")


def cohesion(resid: np.ndarray, labels: np.ndarray) -> dict[int, float]:
    """군집 라벨마다 서로 다른 두 종목 잔차 상관의 평균(명세서 3.5의 5번). 한 종목 군집은 NaN."""
    # 유의성으로 0으로 바꾸기 전 상관을 쓴다: 바꾼 값은 약한 상관이 많은 군집을 실제보다 0에 가깝게 만든다.
    # 군집마다 따로 구해 시장 전체 N×N 행렬을 한 번 더 만들지 않는다
    out = {}
    for k in np.unique(labels):
        sub = resid[labels == k]
        if len(sub) < 2:
            out[int(k)] = float("nan")
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            rho = np.nan_to_num(np.corrcoef(sub), nan=0.0)
        out[int(k)] = float(rho[~np.eye(len(sub), dtype=bool)].mean())
    return out


def inherit_ids(new: dict[str, int], prev: dict[str, int]) -> dict[int, int]:
    """새 라벨 → 군집 번호. 직전 군집과 가장 많이 겹치는 번호를 물려받는다(명세서 3.5의 8번)."""
    overlap = Counter((n, prev[s]) for s, n in new.items() if s in prev)
    ids: dict[int, int] = {}
    used: set[int] = set()
    # 겹침이 큰 짝부터 정한다. 같으면 번호가 작은 쪽이 먼저라 결과가 실행마다 같다
    for (n, p), _ in sorted(overlap.items(), key=lambda kv: (-kv[1], kv[0])):
        if n not in ids and p not in used:
            ids[n] = p
            used.add(p)
    free = 1
    for n in sorted(set(new.values())):
        if n not in ids:
            while free in used:
                free += 1
            ids[n] = free
            used.add(free)
    return ids


def adjusted_rand(a: list, b: list) -> float:
    """두 분할의 Adjusted Rand Index. scikit-learn을 이 함수 하나 때문에 이미지에 넣지 않는다."""
    _, ai = np.unique(a, return_inverse=True)
    _, bi = np.unique(b, return_inverse=True)
    table = np.zeros((ai.max() + 1, bi.max() + 1))
    np.add.at(table, (ai, bi), 1)

    def pairs(x):
        return (x * (x - 1) / 2).sum()

    index, sa, sb = pairs(table), pairs(table.sum(axis=1)), pairs(table.sum(axis=0))
    expected = sa * sb / pairs(np.array([len(a)]))
    top = (sa + sb) / 2
    # 두 분할이 모두 한 덩어리(또는 모두 한 종목씩)면 분모가 0이다. 같은 분할이므로 1로 둔다
    return 1.0 if top == expected else float((index - expected) / (top - expected))


@dataclass(frozen=True)
class MeaningParams:
    """설계 5.3의 3·5번 기준값. 2026-11-27 사람 판정 격자(model/cluster_eval/calibrate.py)로 골랐다.

    시작값(3, 0.15, 0.2, 2, 200)은 잡음 군집 15%가 통과했다. 이 값은 9%(33개 중 3개), 의미 군집 보존 76%(46개 중 35개)로
    두 목표(5% 이하·85% 이상)를 다 넘는 칸이 격자에 없어 모자란 정도가 가장 작은 칸이다(설계 5.7).
    """
    l_ind: float = 4.0      # 업종형: 세부 업종 lift 하한
    c_ind: float = 0.2      # 업종형: 응집도 하한
    c_theme: float = 0.18   # 테마형: 응집도 하한
    n_big: int = 3          # 테마형: 대형주 수 하한
    top_big: int = 300      # 대형주 = 자기 시장 원화 시가총액 상위 top_big위
    min_weak: float = 0.15  # 약한 소속: 핵심 종목과의 평균 상관 하한


@dataclass
class Universe:
    """군집 대상. 배열은 모두 E의 줄 순서."""
    symbol: np.ndarray
    market: np.ndarray
    name: np.ndarray
    sector: np.ndarray
    code3: np.ndarray       # 세부 업종 앞 3자리(국내 KSIC, 미국 SIC). 없으면 None
    cap_krw: np.ndarray     # 원화 시가총액. 모르면 NaN
    # 104주 연환산 변동성(annual_vol). 없으면 상위 이름에서 변동성 말을 뺀다(비교 실험은 넘기지 않는다)
    vol: np.ndarray | None = None


@dataclass
class Tree:
    members: pd.DataFrame   # market, symbol, cluster_id, cluster_name, role, parent_id, parent_name, fit, cap_krw
    nodes: pd.DataFrame     # node_id, kind, parent_id, name, hub, cohesion, lift, size_kr, size_us, top, links, near
    stats: dict


def _unit_rows(E: np.ndarray) -> np.ndarray:
    """줄마다 평균 0·길이 1로 맞춘 행렬. 두 줄의 내적이 상관이다. 분산 0인 줄은 0(누구와도 상관 0)."""
    Z = E - E.mean(axis=1, keepdims=True)
    norm = np.linalg.norm(Z, axis=1, keepdims=True)
    return np.divide(Z, norm, out=np.zeros_like(Z), where=norm > 0)


def candidate_labels(E: np.ndarray) -> tuple[np.ndarray, int]:
    """Ward K개 + 응집도 미달 큰 군집 재분할(설계 5.3의 1·2번). (라벨 1부터, 나눈 군집 수)."""
    labels = cluster_labels(E, K, WEEKS)
    n_split = 0
    for _ in range(SPLIT_ROUNDS):
        coh = cohesion(E, labels)
        loose = [k for k, c in coh.items() if not c >= MIN_COHESION and (labels == k).sum() >= SPLIT_MIN]
        if not loose:
            break
        new, nxt = labels.copy(), labels.max() + 1
        for k in loose:
            idx = labels == k
            sub = cluster_labels(E[idx], max(2, round(idx.sum() / SPLIT_PER)), WEEKS)
            new[idx] = sub + nxt - 1
            nxt += sub.max()
            n_split += 1
        labels = np.unique(new, return_inverse=True)[1] + 1
    return labels, n_split


def _pairs(n):
    return n * (n - 1) / 2


def industry_lift(labels: np.ndarray, market: np.ndarray, code3: np.ndarray) -> dict[int, float]:
    """군집마다 같은 시장 두 종목이 세부 업종을 공유하는 비율 ÷ 대상 전체 비율(설계 5.3의 3번). 판단할 수 없으면 NaN."""
    has = np.array([c is not None for c in code3])

    def share(idx):
        same = total = 0.0
        # 시장 사이 쌍은 코드 체계(KSIC·SIC)가 달라 세지 않는다
        for m in np.unique(market[idx]):
            codes = code3[idx][(market[idx] == m) & has[idx]]
            total += _pairs(len(codes))
            same += sum(_pairs(c) for c in Counter(codes).values())
        return same, total

    same, total = share(np.arange(len(labels)))
    base = same / total if total else 0.0
    out = {}
    for k in np.unique(labels):
        idx = np.flatnonzero(labels == k)
        s, t = share(idx)
        # 세부 업종이 없는 종목(폐쇄형 펀드 등)이 절반을 넘으면 업종형으로 판단하지 않는다
        out[int(k)] = float("nan") if (~has[idx]).sum() * 2 > len(idx) or not t or not base else (s / t) / base
    return out


def big_flags(market: np.ndarray, cap_krw: np.ndarray, top: int) -> np.ndarray:
    """자기 시장 원화 시가총액 상위 top위 안이면 True. 시가총액을 모르면 False."""
    out = np.zeros(len(market), dtype=bool)
    for m in np.unique(market):
        idx = np.flatnonzero((market == m) & np.isfinite(cap_krw))
        out[idx[np.argsort(-cap_krw[idx], kind="stable")[:top]]] = True
    return out


def meaning_kind(coh: dict, lift: dict, n_big: dict, size: dict, p: MeaningParams) -> dict[int, str | None]:
    """군집마다 업종형·테마형·탈락(None)(설계 5.3의 3번). 업종형을 먼저 본다."""
    out = {}
    for k in coh:
        if size[k] < 2:
            out[k] = None
        elif np.isfinite(lift[k]) and lift[k] >= p.l_ind and coh[k] >= p.c_ind:
            out[k] = "industry"
        # 시제품의 잡음 군집은 거의 소형주로만 이루어졌고, 업종을 가로지르는 의미 있는 테마는 대형주를 끼고 있었다(설계 4장)
        elif coh[k] >= p.c_theme and n_big[k] >= p.n_big:
            out[k] = "theme"
        else:
            out[k] = None
    return out


def _cluster_means(Z: np.ndarray, core: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """남은 군집 라벨들과 라벨별 단위 줄 평균. 종목 i와 군집 k 종목들의 평균 상관 = Z[i] · 평균[k]."""
    kept = np.unique(core[core > 0])
    return kept, np.vstack([Z[core == k].mean(axis=0) for k in kept])


def attach_weak(E: np.ndarray, core: np.ndarray, min_weak: float) -> np.ndarray:
    """핵심 소속이 없는 종목(core 0)을 핵심 종목과의 평균 상관이 가장 높은 군집에 약한 소속으로 붙인다(설계 5.3의 5번)."""
    # 유의성으로 0으로 바꾸기 전 상관을 쓴다. N×N 상관을 다시 만들지 않고 군집 평균 줄과의 내적으로 구한다
    Z = _unit_rows(E)
    kept, M = _cluster_means(Z, core)
    out = np.zeros(len(core), dtype=int)
    rest = np.flatnonzero(core == 0)
    if len(rest) and len(kept):
        score = Z[rest] @ M.T
        best = score.argmax(axis=1)
        ok = score[np.arange(len(rest)), best] >= min_weak
        out[rest[ok]] = kept[best[ok]]
    return out


def member_fit(E: np.ndarray, core: np.ndarray, group: np.ndarray) -> np.ndarray:
    """종목마다 붙은 군집을 얼마나 대표하는지(fit). 군집에 없는 종목은 NaN.

    핵심 종목은 같은 군집 다른 핵심 종목과의 평균 상관(중심 종목을 고르는 값), 약한 소속은 그 군집 핵심 종목과의
    평균 상관(붙을 때 잰 값)이다. 화면은 군집 지도 종목 점의 설명(툴팁)에 적는다(명세서 3.5·5.2).
    """
    Z = _unit_rows(E)
    out = np.full(len(group), np.nan)
    for k in np.unique(core[core > 0]):
        idx = np.flatnonzero(core == k)
        total = Z[idx].sum(axis=0)
        # 분산 0인 줄은 단위 줄이 0이라 자기 몫(Z·Z)이 1이 아니다
        out[idx] = (Z[idx] @ total - (Z[idx] ** 2).sum(axis=1)) / max(len(idx) - 1, 1)
        weak = np.flatnonzero((core == 0) & (group == k))
        out[weak] = Z[weak] @ (total / len(idx))
    return out


def member_links(Z: np.ndarray, idx: np.ndarray, per: int = LINK_PER, min_corr: float = LINK_MIN) -> str | None:
    """idx 종목끼리 같이 움직이는 쌍 "i-j:상관"(i < j는 idx 안의 순서)을 쉼표로 잇는다. 없으면 None. Z는 _unit_rows."""
    C = Z[idx] @ Z[idx].T
    np.fill_diagonal(C, -np.inf)
    pairs = {}
    for i in range(len(idx)):
        for j in np.argsort(-C[i], kind="stable")[:per]:
            if C[i, j] >= min_corr:
                pairs[(min(i, int(j)), max(i, int(j)))] = float(C[i, j])
    return ",".join(f"{a}-{b}:{c:.3f}" for (a, b), c in sorted(pairs.items())) or None


def cluster_near(Z: np.ndarray, core: np.ndarray, top: int = NEAR_TOP) -> dict[int, list[tuple[int, float]]]:
    """군집 → 핵심 종목 평균 상관이 큰 다른 군집 (라벨, 상관) 최대 top개. 상관이 0 이하인 군집은 비슷하지 않으므로 뺀다."""
    kept, M = _cluster_means(Z, core)
    S = M @ M.T
    out = {}
    for a, k in enumerate(kept):
        order = [b for b in np.argsort(-S[a], kind="stable") if b != a and S[a, b] > 0][:top]
        out[int(k)] = [(int(kept[b]), float(S[a, b])) for b in order]
    return out


def etf_best_clusters(E_etf: np.ndarray, etf_market: np.ndarray, etf_symbol: np.ndarray, E: np.ndarray, u: Universe,
                      members: pd.DataFrame) -> pd.DataFrame:
    """ETF마다 핵심 소속과의 평균 상관이 가장 큰 하위 군집(market, symbol, cluster_id, rho). 문턱 아래도 남긴다."""
    core = members[members.role.isin(["hub", "core"])]
    cid = dict(zip(zip(core.market, core.symbol), core.cluster_id))
    ids = sorted(set(cid.values()))
    label = np.array([ids.index(cid[k]) + 1 if k in cid else 0 for k in zip(u.market, u.symbol)])
    out = pd.DataFrame({"market": etf_market, "symbol": etf_symbol, "cluster_id": None, "rho": np.nan})
    if len(E_etf) and ids:
        kept, M = _cluster_means(_unit_rows(E), label)
        # 인버스 ETF는 군집과 반대로 움직이는 헤지라 집중 위험이 아니다. 절댓값을 쓰지 않아 음수 상관은 max에서 진다
        score = _unit_rows(E_etf) @ M.T
        best = score.argmax(axis=1)
        out["cluster_id"] = [ids[kept[b] - 1] for b in best]
        out["rho"] = score[np.arange(len(best)), best]
    return out


def assign_etfs(best: pd.DataFrame, members: pd.DataFrame, min_corr: float = MIN_ETF_CORR) -> pd.DataFrame:
    """etf_best_clusters 중 rho ≥ min_corr인 ETF를 그 하위 군집의 role "etf" 행으로(members와 같은 열)."""
    names = members.drop_duplicates("cluster_id").set_index("cluster_id")[["cluster_name", "parent_id", "parent_name"]]
    hit = best[best["rho"] >= min_corr].rename(columns={"rho": "fit"})
    # ETF는 시가총액(순자산)을 받지 않아 비운다
    rows = hit[["market", "symbol", "cluster_id", "fit"]].join(names, on="cluster_id").assign(role="etf", cap_krw=None)
    return rows[list(members.columns)].reset_index(drop=True)


def _cap_key(cap: float) -> float:
    return -cap if np.isfinite(cap) else np.inf


def pick_hub(E: np.ndarray, idx: np.ndarray, cap_krw: np.ndarray, symbol: np.ndarray,
             cand_idx: np.ndarray | None = None) -> int:
    """중심 종목 위치: cand_idx(없으면 idx)의 원화 시가총액 상위 HUB_TOP 중 다른 핵심 종목(idx 전체)과의 평균 상관 최대
    (설계 5.3의 6번, 명세서 3.5의 5번)."""
    pool = list(idx) if cand_idx is None else list(cand_idx)
    known = [i for i in pool if np.isfinite(cap_krw[i])]
    cand = sorted(known, key=lambda i: (_cap_key(cap_krw[i]), symbol[i]))[:HUB_TOP] or pool
    Z = _unit_rows(E[idx])
    total = Z.sum(axis=0)
    pos = {i: j for j, i in enumerate(idx)}
    n = max(len(idx) - 1, 1)
    mean = {i: float(Z[pos[i]] @ (total - Z[pos[i]])) / n for i in cand}
    # 두 종목 군집은 평균 상관이 같다. 그때는 대장주처럼 보이는 시가총액이 큰 쪽, 그다음 종목 코드 순이다
    return min(cand, key=lambda i: (-round(mean[i], 12), _cap_key(cap_krw[i]), symbol[i]))


def parent_of(E: np.ndarray, core: np.ndarray, k_top: int) -> dict[int, int]:
    """하위 군집 라벨 → 상위 군집 라벨(설계 5.3의 8번). 거리 = 1 − 두 군집 핵심 종목 쌍의 평균 상관, PARENT_LINKAGE 연결."""
    kept, M = _cluster_means(_unit_rows(E), core)
    if len(kept) == 1:
        return {int(kept[0]): 1}
    d = np.clip(1 - M @ M.T, 0.0, None)
    np.fill_diagonal(d, 0.0)
    # 종목 단위 Ward 나무를 위에서 자르면 상관 약한 덩어리가 한 가지로 쏠렸다(시제품: 상위 하나에 45%). 의미 있는 하위끼리 다시 묶는다.
    # 이 거리는 유클리드가 아니라 Ward 갱신식은 근사지만, 평균 연결의 사슬 쏠림을 막는 쪽을 월별 검증으로 골랐다
    top = fcluster(linkage(squareform(d, checks=False), method=PARENT_LINKAGE), t=min(k_top, len(kept)), criterion="maxclust")
    return {int(k): int(t) for k, t in zip(kept, top)}


def _numbering(new: dict[str, int], prev: dict[str, int]) -> tuple[dict[int, int], float | None, int]:
    """라벨 → 번호(직전 번호 물려받기), 직전과의 ARI, 공통 종목 수. 핵심 소속만 넣는다(설계 5.3의 7번)."""
    both = [s for s in new if s in prev]
    ari = adjusted_rand([new[s] for s in both], [prev[s] for s in both]) if len(both) >= 2 else None
    return inherit_ids(new, prev), ari, len(both)


# 미국 종목 이름은 Nasdaq Trader 표기("… - Common Stock")라 군집 이름에 그대로 쓰면 100자를 금방 넘는다
# 2026-12-04 이름에 "Banco Santander, S.A. Sponsored ADR (Spain)"처럼 ADR 꼬리가 남았다. 꼬리를 떼면 법인 꼬리(", S.A.")가 끝에 와서 아래에서 떨어진다
_SECURITY = re.compile(r"\s*(-\s.*|(Class [A-Z] )?(Common Stock|Common Shares|Ordinary Shares|American Depositary Shares|Sponsored ADR|ADR).*)$")
_LEGAL = re.compile(r"[,\s]+(Inc\.?|Corporation|Corp\.?|Company|Co\.?|Ltd\.?|Limited|plc|PLC|N\.V\.|S\.A\.|AG|\(The\))$")


def short_name(name: str) -> str:
    """군집 이름용 짧은 종목 이름. 증권 종류와 법인 꼬리('(주)', 'Inc.' 등)를 뗀다. 다 떼어 비면 원래 이름."""
    s = _SECURITY.sub("", name).strip()
    while True:
        # "Deere & Company"처럼 법인 꼬리를 떼면 '&'가 남는다
        t = re.sub(r"\s*&$", "", _LEGAL.sub("", s).strip())
        if t == s:
            break
        s = t
    s = re.sub(r"\(주\)|주식회사", "", s).strip()
    return s or name


def cap_sectors(sectors: list, caps: list[float], loose: bool = False) -> list[str]:
    """원화 시가총액 합이 가장 큰 업종, 그리고 그 합의 절반 이상인 2위 업종(명세서 3.5의 5번). 같으면 이름순.

    loose면 절반 조건 없이 모든 업종을 합 순서로 준다(상위 이름이 겹칠 때 업종을 더 붙이려고).
    """
    # 종목 수로 세면 국내 '산업재'처럼 넓은 업종이 자주 이겨, 2026-12-04 하위 49개 중 16개가 중심 종목 업종과 어긋났다
    total, count = Counter(), Counter()
    for s, c in zip(sectors, caps):
        if s is not None:
            total[s] += c if np.isfinite(c) and c > 0 else 0.0
            count[s] += 1
    # 시가총액을 하나도 모르면(실험 데이터 등) 종목 수로 센다
    w = total if sum(total.values()) > 0 else count
    order = sorted(w.items(), key=lambda kv: (-kv[1], kv[0]))
    if loose:
        return [s for s, _ in order]
    return [s for n, (s, v) in enumerate(order[:2]) if n == 0 or v * 2 >= order[0][1]]


# 명세서 3.5의 5번 상위 이름. 변동성은 대상 전체 분위와 비교한다: 묶음끼리만 줄 세우면 대형주 묶음끼리도 고·저로 갈린다
VOL_Q = (1 / 3, 2 / 3)
ONE_MARKET = 0.8
BIG_SHARE = 0.5
SMALL_SHARE = 0.1


def _vol_word(idx: np.ndarray, u: Universe, vol_cut: tuple[float, float] | None) -> str:
    vols = u.vol[idx][np.isfinite(u.vol[idx])] if u.vol is not None and vol_cut is not None else []
    if not len(vols):
        return ""
    med = float(np.median(vols))
    return "고변동" if med > vol_cut[1] else "저변동" if med < vol_cut[0] else ""


def parent_label(idx: np.ndarray, u: Universe, big: np.ndarray, vol_cut: tuple[float, float] | None,
                 fuller: bool = False) -> str:
    """상위 이름 "{변동성} {시장} {업종1[/업종2]} {규모}"(명세서 3.5의 5번). fuller면 업종을 3개까지 붙인다(겹침 풀기용)."""
    words = [_vol_word(idx, u, vol_cut)]
    kr = float((u.market[idx] == "kr").mean())
    words.append("국내" if kr >= ONE_MARKET else "미국" if 1 - kr >= ONE_MARKET else "")
    secs, caps = list(u.sector[idx]), list(u.cap_krw[idx])
    # 업종 이름에 '·'가 들어 있어("반도체·전자") 두 업종은 '/'로 잇는다
    words.append("/".join(cap_sectors(secs, caps, loose=True)[:3] if fuller else cap_sectors(secs, caps)))
    share = float(big[idx].mean())
    words.append("대형주" if share >= BIG_SHARE else "중소형주" if share <= SMALL_SHARE else "")
    # 명세서 4.2: 이름을 비우지 않는다
    return (" ".join(w for w in words if w) or "여러 업종")[:NAME_MAX]


# 명세서 3.5의 5번 스타일 표. 가치·배당·고성장은 쓰지 않는다: 배당 데이터가 없고 가치·성장은 저평가·고평가 판정으로 읽힌다(CLAUDE.md)
STYLE_OF = {
    **dict.fromkeys(["반도체·전자", "IT·소프트웨어"], "growth"),
    **dict.fromkeys(["필수소비재", "헬스케어", "통신·미디어"], "defensive"),
    **dict.fromkeys(["부동산", "유틸리티"], "rate"),
    **dict.fromkeys(["산업재", "소재·화학", "에너지", "금융", "경기소비재", "자동차·운송장비", "건설", "운송"], "cyclical"),
}
STYLE_NAMES = {"growth": "성장·기술", "cyclical": "경기 민감", "defensive": "경기 방어", "rate": "금리 민감"}


# 스타일 이름에 넣는 기준: 그 묶음의 비율이 핵심 종목 전체 비율의 이 배수 이상인 스타일(두드러진 스타일)
STYLE_LIFT = 1.2


def style_names(groups: dict[int, np.ndarray], u: Universe, vol_cut: tuple[float, float] | None) -> dict[int, str]:
    """스타일 묶음 라벨 → 이름(명세서 3.5의 5번). 원화 시가총액 비율이 전체의 STYLE_LIFT배 이상인 스타일을 lift 순으로
    2개까지 '·'로 잇고(없으면 비율 1위 하나), 앞에 상위와 같은 변동성 말을 붙인다. 이름이 겹치면 그 스타일 lift가 가장 큰
    묶음만 두고 나머지는 이름에 없는 스타일 중 비율 1위를 " + "로 더한다."""
    # 스타일을 겹치지 않게 하나씩 나눠 주면 2026-12-04에 반도체·에너지 묶음이 남은 '금리 민감'을 받았다
    every = np.concatenate(list(groups.values()))
    cap = np.where(np.isfinite(u.cap_krw) & (u.cap_krw > 0), u.cap_krw, 0.0)
    w = cap if cap[every].sum() > 0 else np.ones(len(cap))
    order = list(STYLE_NAMES)

    def shares(idx):
        tot = w[idx].sum()
        return {b: (w[idx][[STYLE_OF.get(s) == b for s in u.sector[idx]]].sum() / tot if tot else 0.0) for b in order}

    base = shares(every)
    share = {g: shares(idx) for g, idx in groups.items()}
    lift = {g: {b: sh[b] / base[b] if base[b] else 0.0 for b in order} for g, sh in share.items()}
    words = {}
    for g in groups:
        strong = sorted((b for b in order if lift[g][b] >= STYLE_LIFT), key=lambda b: (-lift[g][b], order.index(b)))[:2]
        words[g] = strong or [max(order, key=lambda b: (share[g][b], -order.index(b)))]
    names = {g: "·".join(STYLE_NAMES[b] for b in words[g]) for g in groups}
    for name in {n for n in names.values() if list(names.values()).count(n) > 1}:
        same = sorted((g for g in groups if names[g] == name), key=lambda g: (-lift[g][words[g][0]], g))
        for g in same[1:]:
            rest = [b for b in order if b not in words[g]]
            extra = max(rest, key=lambda b: (share[g][b], -order.index(b)))
            names[g] = f"{name} + {STYLE_NAMES[extra]}"
    return {g: " ".join(x for x in (_vol_word(idx, u, vol_cut), names[g]) if x) for g, idx in groups.items()}


def unique_names(names: dict[int, str], fuller: dict[int, str], order: list[int]) -> dict[int, str]:
    """겹치는 이름은 fuller로 바꾸고, 그래도 겹치면 order 순서대로 " 1", " 2"를 붙인다(NAME_MAX 안에서)."""
    def dups(d):
        seen = Counter(d.values())
        return [t for t in order if seen[d[t]] > 1]

    out = dict(names)
    for t in dups(out):
        out[t] = fuller[t]
    n = Counter()
    for t in dups(out):
        n[out[t]] += 1
        suffix = f" {n[out[t]]}"
        out[t] = out[t][:NAME_MAX - len(suffix)] + suffix
    return out


def _label(sectors: list[str], names: list[str]) -> str:
    # 명세서 4.2: 이름을 비우지 않는다. 업종이 없으면 종목 이름만
    text = ", ".join(names)
    return (f"{'·'.join(sectors)} · {text}" if sectors else text)[:NAME_MAX]


def finish_tree(E: np.ndarray, u: Universe, labels: np.ndarray, n_split: int, p: MeaningParams,
                prev_child: dict[str, int], prev_parent: dict[str, int]) -> Tree:
    """후보 군집에 의미 검사·약한 소속·번호·상위 군집·중심 종목·이름을 붙인다(설계 5.3의 3~8번, 5.4)."""
    key = np.array([f"{m}:{s}" for m, s in zip(u.market, u.symbol)])
    nm = np.array([short_name(n) if isinstance(n, str) and n else s for n, s in zip(u.name, u.symbol)], dtype=object)

    def by_cap(idx):
        return sorted(idx, key=lambda i: (_cap_key(u.cap_krw[i]), u.symbol[i]))

    coh = cohesion(E, labels)
    lift = industry_lift(labels, u.market, u.code3)
    big = big_flags(u.market, u.cap_krw, p.top_big)
    ks = [int(k) for k in np.unique(labels)]
    size = {k: int((labels == k).sum()) for k in ks}
    kind = meaning_kind(coh, lift, {k: int(big[labels == k].sum()) for k in ks}, size, p)
    passed = [k for k in ks if kind[k]]
    if not passed:
        # 빈 채로 성공하면 적재가 그날 행을 지우고 Django가 지난 군집을 최신으로 읽는다
        raise RuntimeError(f"의미 검사를 통과한 군집이 없다(대상 {len(labels)}종목, 후보 {len(ks)}개)")
    core = np.where(np.isin(labels, passed), labels, 0)
    weak = attach_weak(E, core, p.min_weak)
    group = np.where(core > 0, core, weak)

    child_no, ari, n_common = _numbering({key[i]: int(core[i]) for i in np.flatnonzero(core)}, prev_child)
    parent = parent_of(E, core, K_TOP)
    parent_no, ari_parent, _ = _numbering({key[i]: parent[int(core[i])] for i in np.flatnonzero(core)}, prev_parent)

    hub, child_name = {}, {}
    for k in passed:
        idx = np.flatnonzero(core == k)
        sec = cap_sectors(list(u.sector[idx]), list(u.cap_krw[idx]))[:1]
        # 이름의 업종과 종목이 어긋나지 않게 중심 종목·나머지 2개를 그 업종 안에서 고른다(명세서 3.5의 5번)
        pool = [i for i in idx if u.sector[i] in sec]
        hub[k] = pick_hub(E, idx, u.cap_krw, u.symbol, np.array(pool) if pool else None)
        others = [i for i in by_cap(pool or idx) if i != hub[k]][:2]
        child_name[k] = _label(sec, [nm[hub[k]], *nm[others]])
    vol_cut = tuple(float(q) for q in np.nanquantile(u.vol, VOL_Q)) if u.vol is not None and np.isfinite(u.vol).any() else None
    parent_hub, base, fuller = {}, {}, {}
    for t in sorted(set(parent.values())):
        kids = [k for k in passed if parent[k] == t]
        # 상위 중심 종목은 이름에 쓰지 않지만 트리 API의 hub로 남긴다
        parent_hub[t] = by_cap([hub[k] for k in kids])[0]
        idx = np.flatnonzero(np.isin(core, kids))
        # 종목명을 넣으면 "금융 · Coca-Cola"처럼 업종과 어긋나 상위는 성격으로 짓는다(2026-12-14 결정)
        base[t] = parent_label(idx, u, big, vol_cut)
        fuller[t] = parent_label(idx, u, big, vol_cut, fuller=True)
    parent_name = unique_names(base, fuller, sorted(base, key=lambda t: parent_no[t]))

    cid = {k: f"g-{child_no[k]}" for k in passed}
    pid = {t: f"gp-{parent_no[t]}" for t in parent_name}
    # 최상위(스타일) 묶음: 상위를 같은 상관 거리로 다시 묶는다. 고정 업종표로 상위를 나누면 2026-12-04에 15·3·2·0개로 쏠렸다
    style = parent_of(E, np.array([parent[int(c)] if c > 0 else 0 for c in core]), K_STYLE)
    style_kids = {s: [k for k in passed if style[parent[k]] == s] for s in set(style.values())}
    style_name = style_names({s: np.flatnonzero(np.isin(core, kids)) for s, kids in style_kids.items()}, u, vol_cut)
    # 화면 표시용이고 다른 계산이 ID를 쓰지 않아 번호를 물려받지 않고 크기 순으로 매긴다
    by_size = sorted(style_kids, key=lambda s: (-int(np.isin(group, style_kids[s]).sum()), s))
    sid = {s: f"gs-{n}" for n, s in enumerate(by_size, 1)}
    fit = member_fit(E, core, group)
    rows = []
    for i in np.flatnonzero(group):
        k = int(group[i])
        role = "weak" if core[i] == 0 else "hub" if i == hub[k] else "core"
        rows.append((u.market[i], u.symbol[i], cid[k], child_name[k], role, pid[parent[k]], parent_name[parent[k]],
                     float(fit[i]), float(u.cap_krw[i])))
    members = pd.DataFrame(rows, columns=["market", "symbol", "cluster_id", "cluster_name", "role", "parent_id",
                                          "parent_name", "fit", "cap_krw"])

    def sizes(mask):
        return int((mask & (u.market == "kr")).sum()), int((mask & (u.market == "us")).sum())

    def top(idx, n):
        return ",".join(key[i] for i in by_cap(idx)[:n])

    Z = _unit_rows(E)
    near = cluster_near(Z, core)
    nodes = []
    for s in by_size:
        hubs = by_cap([parent_hub[t] for t in parent_name if style[t] == s])
        nodes.append((sid[s], "style", None, style_name[s], key[hubs[0]], None, None,
                      *sizes(np.isin(group, style_kids[s])), ",".join(key[i] for i in hubs), None, None))
    for t in parent_name:
        kids = [k for k in passed if parent[k] == t]
        nodes.append((pid[t], "parent", sid[style[t]], parent_name[t], key[parent_hub[t]], None, None,
                      *sizes(np.isin(group, kids)), top([hub[k] for k in kids], len(kids)), None, None))
    for k in passed:
        shown = np.array(by_cap(np.flatnonzero(core == k))[:MEMBERS_TOP])
        nodes.append((cid[k], kind[k], pid[parent[k]], child_name[k], key[hub[k]], float(coh[k]),
                      None if np.isnan(lift[k]) else float(lift[k]), *sizes(group == k),
                      ",".join(key[i] for i in shown), member_links(Z, shown),
                      ",".join(f"{cid[o]}:{c:.3f}" for o, c in near[k]) or None))
    # 설계 5.6: 군집에 못 든 종목은 Django 대체 묶음과 같은 ID("{market}-sector-{업종}")의 업종 기준 가지로 따로 둔다
    rest = (group == 0) & np.array([s is not None for s in u.sector])
    for m, sec in sorted({(u.market[i], u.sector[i]) for i in np.flatnonzero(rest)}):
        mask = rest & (u.market == m) & (u.sector == sec)
        nodes.append((f"{m}-sector-{sec}", "sector", None, sec, None, None, None, *sizes(mask),
                      top(np.flatnonzero(mask), SECTOR_TOP), None, None))
    nodes = pd.DataFrame(nodes, columns=["node_id", "kind", "parent_id", "name", "hub", "cohesion", "lift",
                                         "size_kr", "size_us", "top", "links", "near"])

    kr, us = u.market == "kr", u.market == "us"
    stats = {
        "n_target": len(labels), "core_kr": int((core > 0)[kr].sum()), "core_us": int((core > 0)[us].sum()),
        "weak_kr": int((weak > 0)[kr].sum()), "weak_us": int((weak > 0)[us].sum()),
        "n_clusters": len(passed), "n_parents": len(parent_name), "n_split": n_split,
        "n_industry": sum(kind[k] == "industry" for k in passed), "n_theme": sum(kind[k] == "theme" for k in passed),
        "n_dissolved": sum(1 for k in ks if size[k] >= 2 and not kind[k]),
        # 설계 5.7: 두 시장 핵심 종목이 각각 2개 이상인 군집만 "시장을 넘는 군집"으로 센다
        "n_cross": sum(1 for k in passed if ((core == k) & kr).sum() >= 2 and ((core == k) & us).sum() >= 2),
        "ari": ari, "ari_parent": ari_parent, "n_common": n_common,
    }
    return Tree(members, nodes, stats)


def build_tree(E: np.ndarray, u: Universe, prev_child: dict[str, int], prev_parent: dict[str, int],
               p: MeaningParams = MeaningParams()) -> Tree:
    """잔차 E(종목 × 주, 결측 0)와 대상 → 군집 트리. prev_*의 키는 "{market}:{symbol}"."""
    labels, n_split = candidate_labels(E)
    return finish_tree(E, u, labels, n_split, p, prev_child, prev_parent)
