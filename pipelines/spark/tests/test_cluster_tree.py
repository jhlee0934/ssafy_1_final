import math

import numpy as np
import pandas as pd
import pytest

import cluster_tree
from cluster_tree import market_return, residualize, sqrt_cap_weights, weekly_returns

# 옮겨 온 공용 함수 테스트는 비교 실험의 일간 창(252)으로 짠 값이라 그대로 둔다
N = 252
WEEKS = pd.date_range("2026-01-02", periods=105, freq="W-FRI")


def test_weekly_returns_skips_gap():
    # 설계 5.1: 직전 주에 거래가 없으면 그 주 수익률은 비운다(두 주치가 한 주로 들어가지 않게)
    c = pd.DataFrame({"A": 100.0, "B": 100.0}, index=WEEKS)
    c.loc[WEEKS[50], "A"] = np.nan
    c.loc[WEEKS[51], "A"] = 110.0
    r = weekly_returns(c)
    assert len(r) == 104 and np.isnan(r.loc[WEEKS[50], "A"]) and np.isnan(r.loc[WEEKS[51], "A"])
    assert r["B"].notna().sum() == 104 and r.index[0] == WEEKS[1]


def test_weekly_returns_drops_short_history():
    # 설계 5.1: 수익률 83주 미만 종목은 대상이 아니다
    c = pd.DataFrame({"A": 100.0, "B": 100.0}, index=WEEKS)
    c.iloc[:22, 0] = np.nan  # 종가 83개 → 수익률 82개
    c.iloc[:21, 1] = np.nan  # 종가 84개 → 수익률 83개
    assert list(weekly_returns(c).columns) == ["B"]


def test_sqrt_cap_weights():
    w = sqrt_cap_weights(np.array([400.0, 100.0, np.nan, 0.0]))
    assert np.allclose(w, [2 / 3, 1 / 3, 0, 0])
    assert np.allclose(sqrt_cap_weights(np.array([np.nan, np.nan])), [0.5, 0.5])


def test_market_return_renormalizes_over_present():
    R = np.array([[0.1, np.nan], [0.0, 0.2]])
    assert np.allclose(market_return(R, np.array([0.75, 0.25])), [0.075, 0.2])


def test_residualize_zero_fills_missing():
    m = np.linspace(-0.05, 0.05, 104)
    R = np.vstack([2 * m + 0.01, m + np.sin(np.arange(104))])
    R[1, 10] = np.nan
    E = residualize(R, m)
    assert np.allclose(E[0], 0, atol=1e-12) and E[1, 10] == 0.0 and abs(E[1, 11]) > 0


def _orthonormal(k: int, t: int = N, seed: int = 0):
    # 평균 0이고 서로 직교하는 k줄: 표본 상관을 정확히 원하는 값으로 만들 수 있다
    x = np.random.default_rng(seed).standard_normal((t, k))
    q, _ = np.linalg.qr(x - x.mean(axis=0))
    return q.T


def test_insignificant_corr_is_zero():
    # n=252면 5% 임계 상관이 약 0.124다. 0.10은 0으로, 0.20은 그대로 남는다
    a, b, c = _orthonormal(3)
    x10 = 0.10 * a + math.sqrt(1 - 0.10**2) * b
    x20 = 0.20 * a + math.sqrt(1 - 0.20**2) * c
    rho = cluster_tree.partial_corr(np.vstack([a, x10, x20]), N)
    assert rho[0, 1] == 0.0 and rho[0, 2] == pytest.approx(0.20) and np.allclose(np.diag(rho), 1)


def test_zero_variance_row_has_no_nan():
    (a,) = _orthonormal(1)
    assert not np.isnan(cluster_tree.partial_corr(np.vstack([a, np.zeros(N)]), N)).any()


def test_two_blocks_cluster_apart():
    rng = np.random.default_rng(1)
    f1, f2 = rng.standard_normal((2, N))
    m = np.vstack([f + 0.3 * rng.standard_normal(N) for f in [f1] * 4 + [f2] * 4])
    lab = cluster_tree.cluster_labels(m, 2, N)
    assert len(set(lab[:4])) == 1 and len(set(lab[4:])) == 1 and lab[0] != lab[4]


def test_cohesion_separates_tight_block_from_unrelated():
    # 명세서 3.5: 군집 안 평균 잔차 상관. 촘촘한 묶음은 기준을 넘고, 서로 무관한 종목을 모은 군집과 한 종목 군집은 못 넘는다
    rng = np.random.default_rng(3)
    f = rng.standard_normal(N)
    tight = [f + 0.3 * rng.standard_normal(N) for _ in range(4)]
    m = np.vstack(tight + list(rng.standard_normal((6, N))) + [np.zeros(N)])
    coh = cluster_tree.cohesion(m, np.array([1] * 4 + [2] * 6 + [3]))
    assert coh[1] > 0.8 and abs(coh[2]) < cluster_tree.MIN_COHESION
    assert not coh[3] >= cluster_tree.MIN_COHESION


def test_k_capped_by_n():
    m3 = np.random.default_rng(2).standard_normal((3, N))
    assert sorted(cluster_tree.cluster_labels(m3, 25, N)) == [1, 2, 3]


def test_inherit_ids_follows_overlap():
    prev = {"A": 7, "B": 7, "C": 3, "D": 3}
    new = {"A": 1, "B": 1, "C": 2, "D": 2, "E": 3}
    assert cluster_tree.inherit_ids(new, prev) == {1: 7, 2: 3, 3: 1}


def test_inherit_ids_unique():
    # 새 두 군집이 모두 직전 7번과 가장 많이 겹쳐도 7번은 한 번만 간다
    assert cluster_tree.inherit_ids({"A": 1, "B": 1, "C": 2}, {"A": 7, "B": 7, "C": 7}) == {1: 7, 2: 1}


def test_inherit_ids_without_prev():
    assert cluster_tree.inherit_ids({"A": 2, "B": 1}, {}) == {1: 1, 2: 2}


def test_adjusted_rand_known_values():
    assert cluster_tree.adjusted_rand([0, 0, 1, 1], [1, 1, 0, 0]) == pytest.approx(1.0)
    # scikit-learn 문서의 예: 4/7
    assert cluster_tree.adjusted_rand([0, 0, 1, 1], [0, 0, 1, 2]) == pytest.approx(4 / 7)
    assert cluster_tree.adjusted_rand([0, 0, 0], [5, 5, 5]) == 1.0


def test_tight_blocks_stay_apart_among_unrelated_stocks():
    # 명세서 3.5의 4번: 유의하지 않은 상관을 0으로 두면 무관한 종목끼리 거리가 모두 같아진다.
    # 평균 연결은 이들을 묶음에 이어 붙이다 서로 다른 묶음을 합쳤다(실데이터에선 국내 95%가 한 군집). Ward는 묶음을 지킨다
    rng = np.random.default_rng(5)
    f = rng.standard_normal((3, N))
    blocks = [f[i] + 0.5 * rng.standard_normal(N) for i in range(3) for _ in range(4)]
    lab = cluster_tree.cluster_labels(np.vstack(blocks + list(rng.standard_normal((30, N)))), 4, N)
    groups = [set(lab[i:i + 4]) for i in (0, 4, 8)]
    assert all(len(g) == 1 for g in groups) and len(set.union(*groups)) == 3


# ---- 군집 트리(설계 5.3·5.4) ----

def _block(rng, size: int, rho: float, n: int = 104, factor=None):
    """서로 상관이 약 rho인 size줄. factor를 주면 그 공통 요인을 쓴다."""
    f = rng.standard_normal(n) if factor is None else factor
    return [np.sqrt(rho) * f + np.sqrt(1 - rho) * rng.standard_normal(n) for _ in range(size)]


def _universe(n_kr: int, n_us: int = 0, sector=None, code3=None, cap=None):
    n = n_kr + n_us
    return cluster_tree.Universe(
        symbol=np.array([f"K{i:03d}" for i in range(n_kr)] + [f"U{i:03d}" for i in range(n_us)]),
        market=np.array(["kr"] * n_kr + ["us"] * n_us),
        name=np.array([f"종목{i}" for i in range(n)], dtype=object),
        sector=np.array(sector if sector is not None else [None] * n, dtype=object),
        code3=np.array(code3 if code3 is not None else [None] * n, dtype=object),
        cap_krw=np.array(cap if cap is not None else [np.nan] * n, dtype=float),
    )


def test_candidate_labels_resplits_loose_cluster(monkeypatch):
    # 설계 5.3의 2번: 응집도 미달인 큰 덩어리(무관한 60종목)는 다시 나누고, 촘촘한 묶음은 그대로 둔다
    monkeypatch.setattr(cluster_tree, "K", 4)
    rng = np.random.default_rng(0)
    E = np.vstack(_block(rng, 30, .6) + _block(rng, 30, .6) + _block(rng, 30, .6) + list(rng.standard_normal((60, 104))))
    labels, n_split = cluster_tree.candidate_labels(E)
    assert n_split >= 1 and labels.min() == 1
    assert all(len(set(labels[i:i + 30])) == 1 for i in (0, 30, 60)) and len(set(labels[:90])) == 3


def test_industry_lift():
    lift = cluster_tree.industry_lift(np.array([1, 1, 2, 2]), np.array(["kr"] * 4), np.array(["A", "A", "B", "B"], dtype=object))
    assert lift[1] == pytest.approx(3.0) and lift[2] == pytest.approx(3.0)


def test_industry_lift_ignores_cross_market_pairs():
    # 시장 사이 쌍은 코드 체계가 달라 세지 않는다: 군집 1의 같은 시장 쌍은 kr A–A 하나
    lift = cluster_tree.industry_lift(np.array([1, 1, 1, 2, 2, 2]), np.array(["kr", "kr", "us", "kr", "kr", "us"]),
                                      np.array(["A", "A", "A", "A", "B", "C"], dtype=object))
    # 기준: 국내 6쌍 중 A–A 3쌍 + 미국 1쌍 중 0쌍 = 3/7. 군집 1은 국내 A–A 1쌍뿐이라 1 ÷ 3/7
    assert lift[1] == pytest.approx(7 / 3) and lift[2] == 0.0


def test_industry_lift_nan_when_codes_missing():
    lift = cluster_tree.industry_lift(np.array([1, 1, 1, 2, 2]), np.array(["kr"] * 5),
                                      np.array(["A", None, None, "A", "B"], dtype=object))
    assert np.isnan(lift[1]) and lift[2] == 0.0


def test_meaning_kind_industry_theme_none():
    p = cluster_tree.MeaningParams()
    kind = cluster_tree.meaning_kind(
        {1: p.c_ind + .01, 2: p.c_theme + .05, 3: p.c_theme + .05, 4: .3, 5: p.c_theme + .05},
        {1: p.l_ind + .5, 2: 1.0, 3: 1.0, 4: np.nan, 5: np.nan},
        {1: 0, 2: p.n_big, 3: p.n_big - 1, 4: 2, 5: p.n_big},
        {1: 5, 2: 5, 3: 5, 4: 1, 5: 5}, p)
    assert kind == {1: "industry", 2: "theme", 3: None, 4: None, 5: "theme"}


def test_big_flags_rank_within_market():
    flags = cluster_tree.big_flags(np.array(["kr", "kr", "kr", "us", "us", "us"]),
                                   np.array([5.0, 4.0, 3.0, 9.0, 1.0, np.nan]), 2)
    assert flags.tolist() == [True, True, False, True, True, False]


def test_attach_weak_threshold():
    # 설계 5.3의 5번: 핵심 종목과 평균 상관이 min_weak 이상이면 약한 소속, 아니면 0
    rng = np.random.default_rng(1)
    f = rng.standard_normal(104)
    core_rows = _block(rng, 10, .6, factor=f)
    near = .5 * f + np.sqrt(1 - .25) * rng.standard_normal(104)   # 핵심 종목과 상관 약 .39
    far = rng.standard_normal(104)
    E = np.vstack(core_rows + [near, far])
    core = np.array([3] * 10 + [0, 0])
    weak = cluster_tree.attach_weak(E, core, cluster_tree.MeaningParams().min_weak)
    assert weak.tolist() == [0] * 10 + [3, 0]


def test_member_fit_core_and_weak():
    # 대표성: 핵심 종목은 같은 군집 다른 핵심 종목과의 평균 상관, 약한 소속은 그 군집 핵심 종목과의 평균 상관
    rng = np.random.default_rng(1)
    f = rng.standard_normal(104)
    rows = [a * f + np.sqrt(1 - a * a) * rng.standard_normal(104) for a in (.9, .6, .3)]
    near = .5 * f + np.sqrt(1 - .25) * rng.standard_normal(104)
    E = np.vstack(rows + [near, rng.standard_normal(104)])
    core = np.array([3, 3, 3, 0, 0])
    group = np.array([3, 3, 3, 3, 0])
    fit = cluster_tree.member_fit(E, core, group)
    Z = cluster_tree._unit_rows(E)
    C = Z @ Z.T
    assert fit[0] == pytest.approx((C[0, 1] + C[0, 2]) / 2)
    assert fit[3] == pytest.approx(float(Z[3] @ Z[:3].mean(axis=0)))
    assert np.isnan(fit[4])
    # 공통 요인에 더 실린 종목이 그 군집을 더 잘 대표한다
    assert fit[0] > fit[1] > fit[2]


def test_member_links_keeps_strongest_partners_above_floor():
    # 종목마다 잔차 상관이 가장 큰 상대 2개 중 0.3 이상만 잇고, 같은 쌍은 한 번만 쓴다. 번호는 idx 안의 순서다
    rng = np.random.default_rng(3)
    f, g = rng.standard_normal(104), rng.standard_normal(104)
    rows = [.8 * f + .6 * rng.standard_normal(104) for _ in range(3)] + [.8 * g + .6 * rng.standard_normal(104) for _ in range(2)]
    E = np.vstack(rows + [rng.standard_normal(104)])
    links = cluster_tree.member_links(cluster_tree._unit_rows(E), np.array([5, 0, 1, 2, 3, 4]))
    pairs = {tuple(map(int, x.split(":")[0].split("-"))) for x in links.split(",")}
    assert pairs == {(1, 2), (1, 3), (2, 3), (4, 5)}
    assert all(0.3 <= float(x.split(":")[1]) <= 1 for x in links.split(","))


def test_member_links_none_when_nothing_correlated():
    # 서로 무관한 종목끼리는 상관이 0.3 하한에 못 미쳐 잇지 않는다. 종목이 하나뿐이어도 없다
    Z = cluster_tree._unit_rows(np.random.default_rng(4).standard_normal((6, 104)))
    C = Z @ Z.T
    assert (C[~np.eye(6, dtype=bool)] < 0.3).all()
    assert cluster_tree.member_links(Z, np.arange(6)) is None
    assert cluster_tree.member_links(Z, np.arange(1)) is None


def test_cluster_near_ranks_other_clusters_by_mean_corr():
    # 두 군집 평균 상관(상위 군집 거리와 같은 값)이 큰 순, 음수는 뺀다
    rng = np.random.default_rng(5)
    f = rng.standard_normal(104)
    a = [.7 * f + .7 * rng.standard_normal(104) for _ in range(3)]
    b = [.5 * f + .85 * rng.standard_normal(104) for _ in range(3)]
    c = [-.7 * f + .7 * rng.standard_normal(104) for _ in range(3)]
    core = np.array([1] * 3 + [2] * 3 + [3] * 3)
    near = cluster_tree.cluster_near(cluster_tree._unit_rows(np.vstack(a + b + c)), core)
    assert [k for k, _ in near[1]] == [2] and [k for k, _ in near[2]] == [1] and near[3] == []
    assert near[1][0][1] > 0


def test_pick_hub_prefers_big_then_corr():
    # 설계 5.3의 6번: 원화 시가총액 상위 5개 안에서만 평균 상관 최대를 고른다
    rng = np.random.default_rng(2)
    f = rng.standard_normal(104)
    load = [.95, .3, .4, .5, .6, .9, .2]         # 0번이 가장 촘촘하지만 시가총액이 가장 작다
    E = np.vstack([a * f + np.sqrt(1 - a * a) * rng.standard_normal(104) for a in load])
    cap = np.array([1.0, 70, 60, 50, 40, 30, 20])
    sym = np.array([f"S{i}" for i in range(7)])
    assert cluster_tree.pick_hub(E, np.arange(7), cap, sym) == 5


def test_pick_hub_without_caps():
    rng = np.random.default_rng(2)
    f = rng.standard_normal(104)
    E = np.vstack([a * f + np.sqrt(1 - a * a) * rng.standard_normal(104) for a in [.5, .9, .6]])
    assert cluster_tree.pick_hub(E, np.arange(3), np.full(3, np.nan), np.array(["A", "B", "C"])) == 1


def test_pick_hub_tie_prefers_bigger_cap():
    # 두 종목 군집은 평균 상관이 같다. 시가총액이 큰 쪽이 중심이다
    rng = np.random.default_rng(3)
    E = np.vstack(_block(rng, 2, .6))
    assert cluster_tree.pick_hub(E, np.arange(2), np.array([1.0, 5.0]), np.array(["000660", "005930"])) == 1


def test_parent_of_groups_correlated_children():
    rng = np.random.default_rng(4)
    g = rng.standard_normal(104)
    k1 = _block(rng, 5, .5, factor=.7 * g + .71 * rng.standard_normal(104))
    k2 = _block(rng, 5, .5, factor=.7 * g + .71 * rng.standard_normal(104))
    k3 = _block(rng, 5, .5)
    parents = cluster_tree.parent_of(np.vstack(k1 + k2 + k3), np.array([1] * 5 + [2] * 5 + [3] * 5), 2)
    assert parents[1] == parents[2] != parents[3]


def test_parent_of_single_child():
    rng = np.random.default_rng(4)
    assert cluster_tree.parent_of(np.vstack(_block(rng, 3, .5)), np.array([4, 4, 4]), 12) == {4: 1}


def _two_blocks_and_noise(monkeypatch, seed=5):
    """국내 반도체 블록 25(같은 세부 업종), 미국 블록 25(같은 세부 업종), 무관한 국내 40종목(업종 '반도체', 코드 제각각)."""
    monkeypatch.setattr(cluster_tree, "K", 3)
    rng = np.random.default_rng(seed)
    E = np.vstack(_block(rng, 25, .6) + _block(rng, 25, .6) + list(rng.standard_normal((40, 104))))
    u = _universe(65, 25,
                  sector=["반도체"] * 25 + ["반도체"] * 40 + ["소프트웨어"] * 25,
                  code3=["261"] * 25 + [f"{i:03d}" for i in range(40)] + ["367"] * 25,
                  cap=list(np.arange(25, 0, -1.0)) + [np.nan] * 40 + list(np.arange(25, 0, -1.0)))
    # 줄 순서를 Universe에 맞춘다: 국내 블록, 국내 잡음, 미국 블록
    E = np.vstack([E[:25], E[50:], E[25:50]])
    return E, u


MEMBERS = cluster_tree.MEMBERS_TOP


def test_build_tree_children_inside_one_parent(monkeypatch):
    E, u = _two_blocks_and_noise(monkeypatch)
    # 장난감 블록의 lift는 기본값(4) 아래라 업종형 판정이 기본값에 휘둘리지 않게 기준값을 정해 준다
    p = cluster_tree.MeaningParams(l_ind=3.0, c_ind=0.15, c_theme=0.2, n_big=2, top_big=200)
    t = cluster_tree.build_tree(E, u, {}, {}, p)
    m = t.members
    assert set(m.cluster_id) == {"g-1", "g-2"} and m.groupby("cluster_id").parent_id.nunique().max() == 1
    assert (m.role == "hub").sum() == 2 and t.stats["n_industry"] == 2 and t.stats["n_dissolved"] >= 1
    kr = m[m.market == "kr"]
    # 국내 블록의 중심은 시가총액 상위 5(K000~K004) 중 하나이고, 이름은 "업종 · 중심, 나머지 시가총액 상위 2"
    hub = kr[kr.role == "hub"].symbol.iloc[0]
    rest = [s for s in ("K000", "K001", "K002") if s != hub][:2]
    assert hub in {f"K{i:03d}" for i in range(5)}
    # 소속표의 모든 행에 대표성이 있다(핵심·약한 소속 모두 군집 평균과의 상관)
    assert m.fit.notna().all() and m.fit.between(-1, 1).all()
    # 화면이 점 크기로 쓰는 원화 시가총액을 그대로 싣는다(국내 블록 K000이 25)
    assert m.set_index("symbol").loc["K000", "cap_krw"] == 25.0
    # 하위 노드는 소속 종목 연결(top 순서 번호)과 비슷한 다른 하위 군집을 싣는다
    nodes = t.nodes.set_index("node_id")
    kid = nodes.loc[kr.cluster_id.iloc[0]]
    assert kid["links"] and all(int(i) < MEMBERS for pair in kid["links"].split(",") for i in pair.split(":")[0].split("-"))
    assert kid["near"] is None or all(x.split(":")[0].startswith("g-") for x in kid["near"].split(","))
    assert kr.cluster_name.iloc[0] == "반도체 · " + ", ".join(f"종목{int(s[1:])}" for s in [hub, *rest])
    child = t.nodes[t.nodes.kind == "industry"].set_index("node_id")
    assert child.loc[kr.cluster_id.iloc[0], "top"].startswith("kr:K000,kr:K001")


def test_build_tree_inherits_numbers(monkeypatch):
    E, u = _two_blocks_and_noise(monkeypatch)
    prev = {f"us:U{i:03d}": 7 for i in range(25)}
    t = cluster_tree.build_tree(E, u, prev, {f"us:U{i:03d}": 4 for i in range(25)})
    us = t.members[t.members.market == "us"]
    assert set(us.cluster_id) == {"g-7"} and set(us.parent_id) == {"gp-4"}
    assert t.stats["ari"] == pytest.approx(1.0) and t.stats["n_common"] == 25


def test_build_tree_raises_when_nothing_passes(monkeypatch):
    monkeypatch.setattr(cluster_tree, "K", 3)
    E = np.random.default_rng(6).standard_normal((30, 104))
    with pytest.raises(RuntimeError):
        cluster_tree.build_tree(E, _universe(30), {}, {})


def test_build_tree_sector_nodes_for_unclustered(monkeypatch):
    E, u = _two_blocks_and_noise(monkeypatch)
    t = cluster_tree.build_tree(E, u, {}, {})
    sec = t.nodes[t.nodes.kind == "sector"].set_index("node_id")
    n_un = 40 - (t.members.symbol.str.startswith("K0") & ~t.members.symbol.isin([f"K{i:03d}" for i in range(25)])).sum()
    assert sec.loc["kr-sector-반도체", "size_kr"] == n_un and sec.loc["kr-sector-반도체", "parent_id"] is None


def test_short_name_strips_trailing_ampersand():
    assert cluster_tree.short_name("Deere & Company") == "Deere"


def test_short_name():
    # 군집 이름은 화면에 그대로 나간다. 증권 종류·법인 꼬리를 떼어 "NVIDIA, 삼성전자"처럼 짧게 쓴다
    assert cluster_tree.short_name("NVIDIA Corporation - Common Stock") == "NVIDIA"
    assert cluster_tree.short_name("Micron Technology, Inc. - Common Stock") == "Micron Technology"
    assert cluster_tree.short_name("Procter & Gamble Company (The) Common Stock") == "Procter & Gamble"
    assert cluster_tree.short_name("Taiwan Semiconductor Manufacturing Company Ltd.") == "Taiwan Semiconductor Manufacturing"
    assert cluster_tree.short_name("Alphabet Inc. - Class A Common Stock") == "Alphabet"
    assert cluster_tree.short_name("Agnico Eagle Mines Limited Common Stock") == "Agnico Eagle Mines"
    assert cluster_tree.short_name("삼성전자(주)") == "삼성전자" and cluster_tree.short_name("(주)LG화학") == "LG화학"
    assert cluster_tree.short_name("엘에스일렉트릭 주식회사") == "엘에스일렉트릭"
    assert cluster_tree.short_name("Inc.") == "Inc."     # 다 떼면 빈 이름이 되는 경우는 원래 이름


def test_market_residuals_drops_short_and_aligns_cap():
    rng = np.random.default_rng(0)
    close = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, 0.03, (105, 3)), axis=0)), columns=["A", "B", "C"])
    close.loc[:30, "B"] = np.nan  # 74주뿐이라 빠진다
    cols, E, cap = cluster_tree.market_residuals(close, pd.Series({"C": 4.0, "A": 1.0, "B": 9.0}))
    assert list(cols) == ["A", "C"] and E.shape == (2, 104) and list(cap) == [1.0, 4.0]


def _etf_world(seed: int = 7):
    """g-1(요인 f1) core 3종목, g-2(요인 f2) core 3종목과 요인 f3을 따르는 weak 1종목."""
    rng = np.random.default_rng(seed)
    f1, f2, f3 = (rng.standard_normal(104) for _ in range(3))
    E = np.vstack(_block(rng, 3, .5, factor=f1) + _block(rng, 3, .5, factor=f2) + _block(rng, 1, .8, factor=f3))
    syms = ["A", "B", "C", "D", "E", "F", "W"]
    u = _universe(0, 7)
    u = cluster_tree.Universe(symbol=np.array(syms), market=u.market, name=u.name, sector=u.sector, code3=u.code3,
                              cap_krw=u.cap_krw)
    rows = [("us", s, "g-1", "반도체 · A, B", "hub" if s == "A" else "core", "gp-1", "반도체 · A") for s in "ABC"]
    rows += [("us", s, "g-2", "에너지 · D", "hub" if s == "D" else "core", "gp-2", "에너지 · D") for s in "DEF"]
    rows += [("us", "W", "g-2", "에너지 · D", "weak", "gp-2", "에너지 · D")]
    members = pd.DataFrame(rows, columns=["market", "symbol", "cluster_id", "cluster_name", "role", "parent_id",
                                          "parent_name"]).assign(fit=0.5, cap_krw=1.0)
    return rng, (f1, f2, f3), E, u, members


def _best(E_etf, E, u, members, sym="SOXX"):
    return cluster_tree.etf_best_clusters(np.atleast_2d(E_etf), np.array(["us"]), np.array([sym]), E, u, members)


def test_assign_etfs_joins_most_correlated_cluster():
    # 업종 ETF는 같이 움직이는 하위 군집에 role "etf"로 붙고, 이름·상위 군집은 그 군집 것을 쓴다
    rng, (f1, _, _), E, u, members = _etf_world()
    best = _best(f1 + 0.3 * rng.standard_normal(104), E, u, members)
    assert best.cluster_id.tolist() == ["g-1"] and best.rho[0] > cluster_tree.MIN_ETF_CORR
    got = cluster_tree.assign_etfs(best, members)
    # ETF의 대표성은 붙을 때 잰 핵심 소속과의 평균 상관(rho)이다
    assert got.to_dict("records") == [{"market": "us", "symbol": "SOXX", "cluster_id": "g-1",
                                       "cluster_name": "반도체 · A, B", "role": "etf", "parent_id": "gp-1",
                                       "parent_name": "반도체 · A", "fit": best.rho[0], "cap_krw": None}]


def test_assign_etfs_below_threshold_left_out():
    rng, _, E, u, members = _etf_world()
    best = _best(rng.standard_normal(104), E, u, members)
    assert len(best) == 1 and best.rho[0] < cluster_tree.MIN_ETF_CORR
    got = cluster_tree.assign_etfs(best, members)
    assert got.empty and list(got.columns) == list(members.columns)


def test_assign_etfs_inverse_not_attached():
    # 인버스 ETF는 군집과 반대로 움직이는 헤지라 집중 위험이 아니다. 절댓값으로 비교하면 붙어 버린다
    rng, (f1, _, _), E, u, members = _etf_world()
    best = _best(-(f1 + 0.3 * rng.standard_normal(104)), E, u, members)
    assert best.rho[0] < 0 and cluster_tree.assign_etfs(best, members).empty


def test_assign_etfs_uses_core_not_weak():
    # 군집과의 상관은 핵심 소속으로만 잰다. 약한 소속 한 종목과만 같이 움직이는 ETF는 그 군집에 붙지 않는다
    rng, (_, _, f3), E, u, members = _etf_world()
    best = _best(f3 + 0.3 * rng.standard_normal(104), E, u, members)
    assert best.rho[0] < cluster_tree.MIN_ETF_CORR and cluster_tree.assign_etfs(best, members).empty


def test_etf_residuals_removes_stock_market():
    # ETF 잔차는 주식과 같은 시장 수익률(√시가총액 가중)에 회귀한 나머지다. 시장 수익률을 그대로 따르면 0
    rng = np.random.default_rng(0)
    close = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, 0.03, (105, 3)), axis=0)), columns=["A", "B", "C"])
    cap = pd.Series({"A": 1.0, "B": 4.0, "C": 9.0})
    m = market_return(weekly_returns(close).to_numpy().T, sqrt_cap_weights(cap.to_numpy()))
    index = pd.DataFrame({"IDX": 100 * np.exp(np.concatenate([[0.0], np.cumsum(m)]))}, index=close.index)
    cols, E = cluster_tree.etf_residuals(index, close, cap)
    assert list(cols) == ["IDX"] and E.shape == (1, 104) and np.abs(E).max() < 1e-9


def test_etf_residuals_drops_short_history():
    rng = np.random.default_rng(0)
    close = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, 0.03, (105, 3)), axis=0)), columns=["A", "B", "C"])
    etf = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, 0.02, (105, 2)), axis=0)), columns=["OLD", "NEW"])
    etf.iloc[:22, 1] = np.nan  # 수익률 82주
    cols, E = cluster_tree.etf_residuals(etf, close, pd.Series({"A": 1.0, "B": 1.0, "C": 1.0}))
    assert list(cols) == ["OLD"] and E.shape == (1, 104)


# ---- 묶음 이름(JMC-91) ----

def test_cap_sectors_by_cap_sum_not_count():
    # 산업재 5종목(합 5)보다 금융 2종목(합 30)이 앞이고, 산업재는 30의 절반 미만이라 빠진다
    assert cluster_tree.cap_sectors(["산업재"] * 5 + ["금융"] * 2, [1.0] * 5 + [10.0, 20.0]) == ["금융"]


def test_cap_sectors_second_when_half_and_count_fallback():
    assert cluster_tree.cap_sectors(["A", "A", "B"], [10.0, 0.0, 6.0]) == ["A", "B"]
    # 시가총액을 모르면 종목 수로 센다. 업종 None은 세지 않는다
    assert cluster_tree.cap_sectors(["A", "B", "B", "B", None], [np.nan] * 5) == ["B"]


def _big_finance_block(monkeypatch, kr_sector):
    """국내 블록 25: 큰 금융 3종목 + 작은 산업재 22종목(kr_sector로 바꿀 수 있다). 무관한 국내 40, 미국 블록 25."""
    monkeypatch.setattr(cluster_tree, "K", 3)
    rng = np.random.default_rng(5)
    E = np.vstack(_block(rng, 25, .6) + _block(rng, 25, .6) + list(rng.standard_normal((40, 104))))
    E = np.vstack([E[:25], E[50:], E[25:50]])
    u = _universe(65, 25, sector=kr_sector + ["반도체"] * 40 + ["소프트웨어"] * 25,
                  code3=["261"] * 25 + [f"{i:03d}" for i in range(40)] + ["367"] * 25,
                  cap=[100.0, 90.0, 80.0] + list(np.arange(22, 0, -1.0)) + [np.nan] * 40 + list(np.arange(25, 0, -1.0)))
    p = cluster_tree.MeaningParams(l_ind=3.0, c_ind=0.15, c_theme=0.2, n_big=2, top_big=200)
    m = cluster_tree.build_tree(E, u, {}, {}, p).members
    kr = m[m.symbol.isin([f"K{i:03d}" for i in range(25)])]
    return kr.cluster_name.iloc[0], kr[kr.role == "hub"].symbol.iloc[0]


def test_child_name_uses_cap_weighted_sector(monkeypatch):
    name, hub = _big_finance_block(monkeypatch, ["금융"] * 3 + ["산업재"] * 22)
    finance = {"K000": "종목0", "K001": "종목1", "K002": "종목2"}
    assert name.startswith("금융 · ")
    assert hub in finance and set(name.split(" · ")[1].split(", ")) == set(finance.values())


def test_child_name_without_sectors(monkeypatch):
    name, hub = _big_finance_block(monkeypatch, [None] * 25)
    assert name and " · " not in name and hub in {f"K{i:03d}" for i in range(5)}


def test_short_name_strips_adr_tail():
    assert cluster_tree.short_name("Banco Santander, S.A. Sponsored ADR (Spain)") == "Banco Santander"


def test_annual_vol_weekly_std_times_sqrt52():
    r = np.tile([0.02, -0.01], 52)
    close = pd.DataFrame({"A": np.exp(np.concatenate([[0], np.cumsum(r)])), "B": np.linspace(1, 2, 105)}, index=WEEKS)
    v = cluster_tree.annual_vol(close, pd.Index(["B", "A"]))
    assert v[1] == pytest.approx(np.std(r, ddof=1) * math.sqrt(52))
    assert v[0] == pytest.approx(np.std(np.diff(np.log(np.linspace(1, 2, 105))), ddof=1) * math.sqrt(52))


def _traits(market, sector, cap, vol=None):
    n = len(market)
    return cluster_tree.Universe(symbol=np.array([f"S{i}" for i in range(n)]), market=np.array(market),
                                 name=np.array([f"종목{i}" for i in range(n)], dtype=object),
                                 sector=np.array(sector, dtype=object), code3=np.array([None] * n, dtype=object),
                                 cap_krw=np.array(cap, dtype=float), vol=None if vol is None else np.array(vol, dtype=float))


def test_parent_label_words():
    u = _traits(["kr"] * 3, ["반도체"] * 3, [3.0, 2.0, 1.0], [0.5] * 3)
    assert cluster_tree.parent_label(np.arange(3), u, np.ones(3, bool), (0.2, 0.4)) == "고변동 국내 반도체 대형주"
    u = _traits(["us"] * 3, ["금융"] * 3, [3.0, 2.0, 1.0], [0.1] * 3)
    assert cluster_tree.parent_label(np.arange(3), u, np.zeros(3, bool), (0.2, 0.4)) == "저변동 미국 금융 중소형주"


def test_parent_label_mixed_market_two_sectors():
    u = _traits(["kr", "kr", "us", "us", "us"], ["반도체·전자", "반도체·전자", "IT·소프트웨어", "IT·소프트웨어", "반도체·전자"],
                [10.0, 10.0, 8.0, 8.0, 0.1], [0.3] * 5)
    big = np.array([True, False, False, False, False])
    assert cluster_tree.parent_label(np.arange(5), u, big, (0.2, 0.4)) == "반도체·전자/IT·소프트웨어"


def test_parent_label_never_empty():
    u = _traits(["kr", "kr", "us", "us"], [None] * 4, [1.0] * 4)
    assert cluster_tree.parent_label(np.arange(4), u, np.array([True, False, False, False]), None) == "여러 업종"


def test_unique_names_adds_sector_then_number():
    out = cluster_tree.unique_names({1: "금융", 2: "금융", 3: "x" * 100, 4: "운송", 5: "운송", 6: "y" * 100, 7: "y" * 100},
                                    {1: "금융/산업재", 2: "금융/산업재", 3: "x" * 100, 4: "운송/건설", 5: "운송/금융",
                                     6: "y" * 100, 7: "y" * 100}, [2, 1, 3, 4, 5, 6, 7])
    assert out[2] == "금융/산업재 1" and out[1] == "금융/산업재 2" and out[3] == "x" * 100
    assert out[4] == "운송/건설" and out[5] == "운송/금융"
    assert out[6] == "y" * 98 + " 1" and len(out[7]) == cluster_tree.NAME_MAX


def test_build_tree_parent_name_has_no_stock_name(monkeypatch):
    E, u = _two_blocks_and_noise(monkeypatch)
    m = cluster_tree.build_tree(E, u, {}, {}).members
    assert m.parent_name.notna().all() and not m.parent_name.str.contains("종목").any()


def test_style_names_from_overweight_sectors():
    # 금융은 어디에나 있어(전체 40%) 비율이 커도 이름이 되지 않고, 유난히 몰린 업종이 이름이 된다
    u = _traits(["us", "kr"] * 4, ["반도체·전자", "금융", "에너지", "금융", "헬스케어", "필수소비재", "금융", "운송"],
                [6.0, 4.0, 6.0, 4.0, 4.0, 1.9, 4.0, 0.1], [0.3] * 8)
    groups = {1: np.array([0, 1]), 2: np.array([2, 3]), 3: np.array([4, 5, 6, 7])}
    # 운송은 묶음 안 비율이 1%라 뺀다
    assert cluster_tree.style_names(groups, u, None) == {1: "반도체·전자", 2: "에너지", 3: "헬스케어/필수소비재"}
    assert cluster_tree.style_names(groups, u, (0.1, 0.2))[1] == "고변동 반도체·전자"


def test_style_names_market_fallback_and_collision():
    # 두 묶음의 구성이 같으면 두드러진 업종이 없어 비율 1위를 쓰고, 겹친 이름은 번호로 나눈다
    u = _traits(["kr", "kr", "us", "us", "us"], ["금융", "운송", "금융", "운송", None], [2.0, 1.0, 2.0, 1.0, 1.0])
    assert cluster_tree.style_names({1: np.array([0, 1]), 2: np.array([2, 3])}, u, None) == {1: "국내 금융", 2: "미국 금융"}
    same = _traits(["kr", "us", "kr", "us"], ["금융"] * 4, [1.0] * 4)
    assert cluster_tree.style_names({1: np.array([0, 1]), 2: np.array([2, 3])}, same, None) == {1: "금융 1", 2: "금융 2"}
    assert cluster_tree.style_names({1: np.array([4])}, u, None) == {1: "미국 여러 업종"}


def test_build_tree_style_nodes(monkeypatch):
    E, u = _two_blocks_and_noise(monkeypatch)
    t = cluster_tree.build_tree(E, u, {}, {})
    styles = t.nodes[t.nodes.kind == "style"]
    parents = t.nodes[t.nodes.kind == "parent"]
    assert 1 <= len(styles) <= cluster_tree.K_STYLE and styles.node_id.str.startswith("gs-").all()
    assert parents.parent_id.isin(styles.node_id).all() and styles.parent_id.isna().all()
    assert styles.name.str.len().gt(0).all() and (styles.size_kr + styles.size_us).sum() == len(t.members)
    assert not t.members.parent_id.str.startswith("gs-").any()
