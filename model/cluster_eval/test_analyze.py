import numpy as np
import pandas as pd
import pytest

import analyze as A


def test_formation_points_first_index_date_of_month():
    dates = np.array(["2017-12-28", "2017-12-29", "2018-01-02", "2018-01-03", "2018-02-01"], dtype="datetime64[D]")
    assert A.formation_points(dates, "2018-01", window=2) == [2, 4]


def test_log_returns_nan_when_either_day_missing():
    lr = A.log_returns(np.array([[1.0], [np.nan], [2.0], [4.0]]))
    assert np.isnan(lr[:3, 0]).all()
    assert lr[3, 0] == pytest.approx(np.log(2.0))


def test_window_mask_counts_returns_in_window():
    lr = np.array([[np.nan, np.nan], [0.1, np.nan], [0.1, 0.1], [0.1, 0.1]])
    assert A.window_mask(lr, t=3, window=3, min_ret=3).tolist() == [True, False]


def test_residualize_matches_ols_on_present_days():
    rng = np.random.default_rng(0)
    m = rng.normal(size=30)
    r = 0.01 + 1.5 * m + rng.normal(scale=0.1, size=30)
    r[[3, 7]] = np.nan
    e = A.residualize(r[None, :], m)[0]
    ok = np.isfinite(r)
    b, a = np.polyfit(m[ok], r[ok], 1)
    assert e[ok] == pytest.approx(r[ok] - a - b * m[ok])
    assert (e[~ok] == 0).all()


def test_sample_distinct_uses_each_group_once():
    groups = np.array(["a", "a", "b", "c"])
    ports = A.sample(groups, 3, 50, np.random.default_rng(1), distinct=True)
    assert ports.shape == (50, 3)
    assert all(len(set(groups[row])) == 3 for row in ports)


def test_sample_random_has_no_repeats():
    ports = A.sample(np.array(list("abcdef")), 4, 50, np.random.default_rng(2), distinct=False)
    assert all(len(set(row)) == 4 for row in ports)


def test_sample_distinct_raises_when_too_few_groups():
    with pytest.raises(ValueError):
        A.sample(np.array(["a", "b"]), 3, 5, np.random.default_rng(0), distinct=True)


def test_holding_metrics_suspended_stock_is_flat():
    close = np.array([[10, 10], [np.nan, 11], [10, 12.1]])
    m = A.holding_metrics(close, np.array([[0, 1]]), np.array([True, False]))
    assert m["vol"][0] == pytest.approx(0.0)
    assert m["crash_ret"][0] == pytest.approx(0.05)
    assert not np.isnan(m["mdd"]).any()


def test_holding_metrics_mdd_and_vol():
    m = A.holding_metrics(np.array([[100.0], [110.0], [99.0]]), np.array([[0]]), np.array([False, True]))
    assert m["mdd"][0] == pytest.approx(0.1)
    assert m["vol"][0] == pytest.approx(np.std([0.1, -0.1], ddof=1) * np.sqrt(252))
    assert m["crash_ret"][0] == pytest.approx(-0.1)


def test_holding_metrics_no_crash_day_is_nan():
    m = A.holding_metrics(np.array([[1.0], [1.1]]), np.array([[0]]), np.array([False]))
    assert np.isnan(m["crash_ret"][0])


def test_crash_days_lowest_quantile_after_start():
    lr = np.array([-0.5, np.nan, 0.01, -0.03, 0.02, 0.0])
    # start_pos 이전(-0.5)은 기준에도 결과에도 들지 않는다
    assert A.crash_days(lr, start_pos=2, q=0.25).tolist() == [False, False, False, True, False, False]


def test_service_groups_cluster_else_sector():
    sector = np.array(["반도체", "금융", "금융"], dtype=object)
    assert A.service_groups(np.array([0, 1, 2]), {0: 3}, sector).tolist() == ["c3", "s:금융", "s:금융"]


def test_service_groups_all_fallback():
    sector = np.array(["반도체", "금융"], dtype=object)
    assert A.service_groups(np.array([0, 1]), {}, sector).tolist() == ["s:반도체", "s:금융"]


def test_cluster_groups_top_limits_targets():
    rng = np.random.default_rng(4)
    T, W = 260, 252
    common = rng.normal(size=T)
    lr = np.column_stack([common + rng.normal(scale=0.8, size=T) for _ in range(6)])
    lr[0] = np.nan
    value = np.tile(np.arange(1.0, 7.0), (T, 1))
    cfg = {"market": "index", "top": 3, "window": W, "k_scale": 1 / 25}
    kept = A.cluster_groups(lr, value, rng.normal(size=T), T - 1, cfg, "kr")
    assert sorted(kept) == [3, 4, 5]


def _panel(T=260, sectors=("가", "가", "가", "나", "나", "나")):
    rng = np.random.default_rng(5)
    N = len(sectors)
    close = 100 * np.exp(np.cumsum(rng.normal(scale=0.01, size=(T, N)), axis=0))
    return {
        "dates": np.arange("2017-01-02", T, dtype="datetime64[D]"),
        "close": close,
        "value": np.tile(np.arange(1.0, N + 1), (T, 1)),
        "sector": np.array(sectors, dtype=object),
        "lr": A.log_returns(close),
        "crash": np.zeros(T, dtype=bool),
    }


def test_run_month_skips_short_groups():
    rows = A.run_month(_panel(), 0, 253, 259, {"x": {}}, n=3, draws=20)
    by = {r["method"]: r for r in rows}
    assert by["sector"]["skipped"] and by["x"]["skipped"]
    assert not by["random"]["skipped"] and by["random"]["vol"] > 0


def test_random_and_sector_same_across_configs():
    p = _panel(sectors=("가", "나", "다", "라", "마", "바"))
    one = {r["method"]: r for r in A.run_month(p, 3, 253, 259, {"a": {}}, n=2, draws=20)}
    two = {r["method"]: r for r in A.run_month(p, 3, 253, 259, {"a": {}, "b": {}}, n=2, draws=20)}
    for m in ("random", "sector"):
        assert one[m]["vol"] == two[m]["vol"]


def _months(crisis_d):
    rows = []
    for i in range(20):
        month = f"2019-{i % 12 + 1:02d}" if i < 12 else f"2020-{i - 11:02d}"
        d = (crisis_d if i < 2 else -0.01) + (0.001 if i % 2 else -0.001)
        for method, vol in (("random", 0.25), ("sector", 0.2), ("cfg", 0.2 + d)):
            rows.append({"month": month, "method": method, "n": 10, "vol": vol, "mdd": 0.1, "crash_ret": -0.02, "avg_vol": 0.4, "div_ratio": vol / 0.4,
                         "skipped": False, "ari": 0.5 if method == "cfg" else np.nan,
                         "coverage": 0.8 if method == "cfg" else np.nan})
    return pd.DataFrame(rows), {"2019-01", "2019-02"}


def test_summarize_adopts_only_significant_and_crisis_safe():
    months, crisis = _months(+0.02)
    s = A.summarize(months, crisis).set_index("config")
    assert s.loc["cfg", "p_value"] < 0.05 and s.loc["cfg", "crisis_vol_diff"] > 0
    assert not s.loc["cfg", "adopt"]
    months, crisis = _months(-0.01)
    assert A.summarize(months, crisis).set_index("config").loc["cfg", "adopt"]


def test_holding_metrics_div_ratio_separates_correlation_from_level():
    up = [100.0, 110.0, 99.0, 108.9]
    down = [100.0, 90.0, 99.0, 89.1]
    same = A.holding_metrics(np.array([up, up]).T, np.array([[0, 1]]), np.zeros(3, dtype=bool))
    opposite = A.holding_metrics(np.array([up, down]).T, np.array([[0, 1]]), np.zeros(3, dtype=bool))
    assert same["div_ratio"][0] == pytest.approx(1.0)
    assert opposite["div_ratio"][0] == pytest.approx(0.0, abs=1e-12)
    assert same["avg_vol"][0] == pytest.approx(opposite["avg_vol"][0])


def test_summarize_rejects_when_div_ratio_worse():
    months, crisis = _months(-0.01)
    months.loc[months["method"] == "cfg", "div_ratio"] += 0.05
    assert not A.summarize(months, crisis).set_index("config").loc["cfg", "adopt"]


def test_mean_pair_corr_matches_corrcoef():
    rng = np.random.default_rng(6)
    E = rng.normal(size=(7, 40)) + rng.normal(size=40)
    E[3] = 0.0  # 분산 0인 줄은 상관 0으로 친다(cluster.cohesion과 같게)
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = np.nan_to_num(np.corrcoef(E), nan=0.0)
    assert A.mean_pair_corr(E) == pytest.approx(rho[~np.eye(7, dtype=bool)].mean())


def test_cluster_groups_relative_threshold_drops_market_level_cluster():
    rng = np.random.default_rng(7)
    T, W = 260, 252
    common = rng.normal(size=T)
    # 모든 종목이 같은 정도로 함께 움직이면(시장 평균 상관 ≈ 군집 응집도) 상대 기준에서는 남지 않는다
    lr = np.column_stack([common + rng.normal(scale=1.0, size=T) for _ in range(6)])
    lr[0] = np.nan
    value = np.tile(np.arange(1.0, 7.0), (T, 1))
    base = {"market": "index", "top": None, "window": W, "k_scale": 1 / 25}
    assert A.cluster_groups(lr, value, rng.normal(size=T), T - 1, base, "kr")
    assert A.cluster_groups(lr, value, rng.normal(size=T), T - 1, {**base, "rel": True}, "kr") == {}


def test_cap_weights_capped_redistributes_until_no_excess():
    w = A.cap_weights(np.array([90.0, 5, 3, 2]), "capped", limit=0.3)
    # 처음 나눈 뒤 두 번째 종목(0.35)이 다시 상한을 넘는다
    assert w == pytest.approx([0.3, 0.3, 0.24, 0.16])


def test_cap_weights_sqrt_and_missing_cap_is_zero():
    assert A.cap_weights(np.array([4.0, 1.0, np.nan]), "sqrtcap") == pytest.approx([2 / 3, 1 / 3, 0.0])


def test_weighted_market_renormalizes_over_present_stocks():
    R = np.array([[0.1, np.nan], [0.3, 0.4]])
    assert A.weighted_market(R, np.array([0.75, 0.25])) == pytest.approx([0.15, 0.4])


def test_load_panel_keeps_na_ticker(tmp_path, monkeypatch):
    # 미국 티커 "NA"(Nano Labs)를 pandas 기본값이 결측으로 읽어 업종이 사라졌다
    monkeypatch.setattr(A, "OUT", tmp_path)
    np.savez(tmp_path / "panel_us.npz", symbols=np.array(["NA", "B"]), close=np.ones((3, 2)), index_close=np.ones(3),
             dates=np.array(["2026-01-02", "2026-01-05", "2026-01-06"]))
    pd.DataFrame({"symbol": ["NA", "B"], "name": ["Nano", "Bee"], "sector": ["IT", ""]}).to_csv(
        tmp_path / "meta_us.csv", index=False)
    panel = A.load_panel("us")
    assert panel["sector"][0] == "IT"
    assert pd.isna(panel["sector"][1])
