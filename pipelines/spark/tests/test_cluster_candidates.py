from datetime import date

import cluster_candidates

CLUSTER_SCHEMA = ("market string, symbol string, as_of date, cluster_id string, cluster_name string, method string, "
                  "role string")
SCORE_SCHEMA = ("market string, symbol string, as_of date, total double, s_liquidity double, insufficient boolean, "
                "suspended boolean")
CLUSTER_AS_OF = date(2026, 12, 1)
SCORE_AS_OF = date(2026, 12, 2)


def _run(spark, members: dict, scores: list, roles: dict | None = None, markets: dict | None = None):
    """members: 종목 → 군집 ID. scores: (종목, total, s_liquidity[, suspended]). roles·markets: 종목 → 값(없으면 core·kr)."""
    roles, markets = roles or {}, markets or {}
    clusters = spark.createDataFrame(
        [(markets.get(s, "kr"), s, CLUSTER_AS_OF, c, "이름", "cluster@2", roles.get(s, "core")) for s, c in members.items()],
        CLUSTER_SCHEMA)
    risk = spark.createDataFrame([(markets.get(s, "kr"), s, SCORE_AS_OF, t, liq, t is None, *(rest or [False]))
                                 for s, t, liq, *rest in scores], SCORE_SCHEMA)
    return cluster_candidates.candidates(clusters, risk).orderBy("cluster_id", "rank").collect()


def test_keeps_all_liquid_members(spark):
    syms = [f"S{i:02d}" for i in range(1, 13)]
    # 설계 6.3 거르기 1번: 10개로 자르지 않는다. S12는 점수가 가장 낮지만 거래대금 하위(s_liquidity 60)라 빠진다
    scores = [(s, float(i), 10.0) for i, s in enumerate(syms[:11], start=10)] + [("S12", 1.0, 60.0)]
    rows = _run(spark, {s: "kr-1" for s in syms}, scores)
    assert [r.symbol for r in rows] == syms[:11] and [r.rank for r in rows] == list(range(1, 12))


def test_boundary_liquidity_50_kept(spark):
    rows = _run(spark, {"EDGE": "kr-1"}, [("EDGE", 30.0, 50.0)])
    assert [r.symbol for r in rows] == ["EDGE"]


def test_null_total_excluded(spark):
    rows = _run(spark, {"A": "kr-1", "NOSCORE": "kr-1"}, [("A", 30.0, 10.0), ("NOSCORE", None, None)])
    assert [r.symbol for r in rows] == ["A"]


def test_tie_broken_by_symbol(spark):
    rows = _run(spark, {"B": "kr-1", "A": "kr-1"}, [("B", 30.0, 10.0), ("A", 30.0, 10.0)])
    assert [r.symbol for r in rows] == ["A", "B"]


def test_rank_restarts_per_cluster(spark):
    rows = _run(spark, {"A": "kr-1", "B": "kr-2", "C": "kr-2"}, [("A", 5.0, 0.0), ("B", 9.0, 0.0), ("C", 1.0, 0.0)])
    assert [(r.cluster_id, r.symbol, r.rank) for r in rows] == [("kr-1", "A", 1), ("kr-2", "C", 1), ("kr-2", "B", 2)]


def test_as_of_is_cluster_as_of(spark):
    # 위험 점수가 하루 뒤 as_of여도 출력은 batch_cluster와 짝이 맞게 군집 as_of다
    rows = _run(spark, {"A": "kr-1"}, [("A", 5.0, 0.0)])
    assert {r.as_of for r in rows} == {CLUSTER_AS_OF} and rows[0].market == "kr"


def test_suspended_excluded(spark):
    # 정지 전 거래대금으로 유동성 조건을 통과하고 점수도 낮지만, 지금 살 수 없는 종목은 후보가 아니다
    rows = _run(spark, {"HALT": "kr-1", "A": "kr-1"}, [("HALT", 1.0, 10.0, True), ("A", 30.0, 10.0)])
    assert [r.symbol for r in rows] == ["A"]


def test_candidates_exclude_weak(spark):
    # 설계 5.5: 후보는 핵심 소속(hub·core)만. 약한 소속은 군집과 느슨하게 엮여 "이 군집의 대표"로 보이면 안 된다
    rows = _run(spark, {"W": "g-1", "H": "g-1", "C": "g-1"}, [("W", 1.0, 10.0), ("H", 30.0, 10.0), ("C", 20.0, 10.0)],
                roles={"W": "weak", "H": "hub"})
    assert [r.symbol for r in rows] == ["C", "H"]


def test_candidates_exclude_etf_role(spark):
    # 군집에 붙은 ETF는 이번 범위에서 카드 후보가 아니다(결정 2026-12-08). 추천 점수(3.9)에 ETF 갈래가 없다
    rows = _run(spark, {"SOXX": "g-1", "H": "g-1", "C": "g-1"},
                [("SOXX", 1.0, 10.0), ("H", 30.0, 10.0), ("C", 20.0, 10.0)], roles={"SOXX": "etf", "H": "hub"})
    assert [r.symbol for r in rows] == ["C", "H"]


def test_candidates_rank_across_markets(spark):
    # 설계 5.5: 위험 점수는 시장마다 백분위라 두 시장을 함께 줄 세운다
    rows = _run(spark, {"005930": "g-1", "MU": "g-1"}, [("005930", 30.0, 10.0), ("MU", 20.0, 10.0)],
                markets={"MU": "us"})
    assert [(r.market, r.symbol, r.rank) for r in rows] == [("us", "MU", 1), ("kr", "005930", 2)]
