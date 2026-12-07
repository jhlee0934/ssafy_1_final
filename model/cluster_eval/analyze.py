"""군집·업종 분산 비교 실험 (JMC-49, 명세서 3.5의 7번).

    docker compose -f infra/docker-compose.yml --env-file .env exec -w /opt/project/model/cluster_eval \
        airflow-scheduler python analyze.py --market kr --configs index_all ew_top1000 ew_top50

export.py가 만든 out/panel_{market}.npz를 읽는다. 매월 첫 지수 날짜에 설정별로 군집을 다시 만들고, 같은 후보 풀에서
(a) 무작위 (b) 업종 분산 (c) 서비스 묶음 분산 포트폴리오를 뽑아 다음 시점까지의 위험을 잰다.
설계와 판정 기준은 docs/superpowers/plans/2026-12-04-cluster-eval.md '내가 정한 것', 결과는 RESULT.md.
"""
import argparse
import json
import sys
import warnings
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
# 서비스 군집과 같은 편상관·계층 군집·응집도를 쓰려고 pipelines/spark의 함수를 그대로 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))
OUT = HERE / "out"
ANNUAL = np.sqrt(252)
START = "2018-01"
POOL_WINDOW, POOL_MIN_RET, POOL_TOP = 252, 200, 0.5
# 비교 실험의 일간 군집 설정(옛 서비스 방식 cluster@1의 값). 서비스 배치(cluster.py)는 주간 합동 군집이라 쓰지 않는다
DAILY_WINDOW, DAILY_MIN_RETURNS = 252, 200
N_CLUSTERS = {"kr": 25, "us": 30}
CRISIS_Q = 0.1
METRICS = ("vol", "mdd", "crash_ret", "avg_vol", "div_ratio")
# 마지막 시점에 어느 묶음에 들었는지 보는 대형주(JMC-48 셀프리뷰에서 미국 대형주가 군집 밖이었다)
MEGA = {"kr": ["005930", "000660", "005380", "035420", "035720", "207940"],
        "us": ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO"]}


def formation_points(dates: np.ndarray, start: str, window: int) -> list[int]:
    """start 이후 매월 첫 지수 날짜의 위치. 앞에 수익률 window개가 없는 위치는 뺀다."""
    months = dates.astype("datetime64[M]")
    first = np.r_[True, months[1:] != months[:-1]]
    ok = first & (months >= np.datetime64(start, "M")) & (np.arange(len(dates)) >= window)
    return [int(i) for i in np.flatnonzero(ok)]


def log_returns(close: np.ndarray) -> np.ndarray:
    """지수 날짜 × 종목 로그수익률. 그날이나 바로 앞 지수 날짜에 거래가 없으면 NaN(명세서 3.5의 1번)."""
    with np.errstate(invalid="ignore", divide="ignore"):
        lr = np.log(close[1:] / close[:-1])
    return np.vstack([np.full((1, close.shape[1]), np.nan), lr])


def window_mask(lr: np.ndarray, t: int, window: int, min_ret: int) -> np.ndarray:
    """t에서 끝나는 window일 창에 수익률이 min_ret개 이상인 종목."""
    return np.isfinite(lr[t - window + 1: t + 1]).sum(axis=0) >= min_ret


def residualize(R: np.ndarray, m: np.ndarray) -> np.ndarray:
    """종목 × 날짜 수익률을 시장 수익률에 회귀한 잔차. 계수는 종목마다 수익률이 있는 날로, 빈 날은 0(명세서 3.5의 2번)."""
    mk = np.isfinite(R) & np.isfinite(m)[None, :]
    k = mk.sum(axis=1, keepdims=True)
    mm = np.where(mk, m[None, :], 0.0)
    rr = np.where(mk, R, 0.0)
    m_bar = mm.sum(axis=1, keepdims=True) / k
    r_bar = rr.sum(axis=1, keepdims=True) / k
    dm = np.where(mk, mm - m_bar, 0.0)
    beta = (dm * (rr - r_bar)).sum(axis=1, keepdims=True) / (dm ** 2).sum(axis=1, keepdims=True)
    return np.where(mk, rr - r_bar - beta * dm, 0.0)


def sample(groups: np.ndarray, n: int, draws: int, rng: np.random.Generator, distinct: bool) -> np.ndarray:
    """풀 안 위치 (draws, n). distinct면 서로 다른 묶음 n개를 고르고 묶음마다 1종목."""
    if not distinct:
        return np.argsort(rng.random((draws, len(groups))), axis=1)[:, :n]
    uniq, inv = np.unique(groups, return_inverse=True)
    if len(uniq) < n:
        raise ValueError(f"묶음이 {len(uniq)}개뿐이라 {n}종목을 서로 다른 묶음에서 고를 수 없다")
    order = np.argsort(inv, kind="stable")
    sizes = np.bincount(inv)
    starts = np.r_[0, np.cumsum(sizes)[:-1]]
    g = np.argsort(rng.random((draws, len(uniq))), axis=1)[:, :n]
    # 묶음 크기와 상관없이 묶음을 고르는 확률이 같다(업종 분산·군집 분산 모두 '묶음마다 하나')
    pick = starts[g] + np.floor(rng.random((draws, n)) * sizes[g]).astype(int)
    return order[pick]


def holding_metrics(close_hold: np.ndarray, ports: np.ndarray, crash: np.ndarray) -> dict[str, np.ndarray]:
    """보유 기간 종가(시점 t부터 다음 시점까지, H+1행) × 풀 종목으로 포트폴리오마다 실현 변동성·최대 낙폭·급락일 수익률."""
    # 거래정지 동안은 값이 그대로이고 재개일에 몰아서 반영한다. 보유 첫날 전부터 값이 없으면 0
    c = pd.DataFrame(close_hold).ffill().to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.nan_to_num(c[1:] / c[:-1] - 1.0, nan=0.0, posinf=0.0, neginf=0.0)
    port = r[:, ports].mean(axis=2)  # H × draws, 매일 동일가중
    value = np.vstack([np.ones((1, port.shape[1])), np.cumprod(1.0 + port, axis=0)])
    mdd = (1.0 - value / np.maximum.accumulate(value, axis=0)).max(axis=0)
    vol = port.std(axis=0, ddof=1) * ANNUAL if len(port) > 1 else np.full(port.shape[1], np.nan)
    crash_ret = port[crash].mean(axis=0) if crash.any() else np.full(port.shape[1], np.nan)
    # 묶음마다 같은 확률로 뽑으면 변동성 큰 테마 군집이 자주 뽑혀 변동성이 높아질 수 있다.
    # 분산 비율(포트폴리오 변동성 ÷ 구성 종목 평균 변동성)은 종목 수준을 빼고 상관만 본다
    stock_vol = r.std(axis=0, ddof=1) * ANNUAL if len(r) > 1 else np.full(r.shape[1], np.nan)
    avg_vol = stock_vol[ports].mean(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        div_ratio = np.where(avg_vol > 0, vol / avg_vol, np.nan)
    return {"vol": vol, "mdd": mdd, "crash_ret": crash_ret, "avg_vol": avg_vol, "div_ratio": div_ratio}


def crash_days(index_lr: np.ndarray, start_pos: int, q: float = 0.05) -> np.ndarray:
    """start_pos 이후 지수 일별 로그수익률의 q 분위 이하인 날."""
    cut = np.nanquantile(index_lr[start_pos:], q)
    out = np.zeros(len(index_lr), dtype=bool)
    with np.errstate(invalid="ignore"):
        out[start_pos:] = index_lr[start_pos:] <= cut
    return out


# 명세서 3.5의 7번 비교 대상. market: 잔차를 낼 시장 수익률(index = 서비스의 KOSPI·SPY, ew = 대상의 날짜별 평균),
# top: 대상을 창 평균 거래대금 상위로 줄인다(정수는 종목 수, 1 미만은 비율)
CONFIGS = {
    "index_all": {"market": "index", "top": None, "window": 252, "k_scale": 1.0},
    "ew_top1000": {"market": "ew", "top": 1000, "window": 252, "k_scale": 1.0},
    "ew_top50": {"market": "ew", "top": 0.5, "window": 252, "k_scale": 1.0},
    # rel: 응집도 기준을 '그 시점 대상 전체의 잔차 상관 평균 + 0.1'로 둔다. 2026-12-01 국내는 아무 두 종목의
    # 잔차 상관 평균이 0.161이라 절대 기준 0.1이 무작위 묶음보다 낮았다(미국은 0.035)
    "index_rel": {"market": "index", "top": None, "window": 252, "k_scale": 1.0, "rel": True},
    "ew_top1000_rel": {"market": "ew", "top": 1000, "window": 252, "k_scale": 1.0, "rel": True},
    # 코스피 통제는 삼성전자·SK하이닉스(R² 0.90·0.86)의 움직임을 지우고, 나머지 종목 잔차에 반도체를 거꾸로 뺀 성분을 남긴다.
    # 동일가중은 반대로 대형주 비중이 없다. 그 사이의 절충: 비중 ∝ √시가총액, 시가총액 가중 후 종목당 CAP_LIMIT 상한
    "sqrtcap_all": {"market": "sqrtcap", "top": None, "window": 252, "k_scale": 1.0},
    "capped_all": {"market": "capped", "top": None, "window": 252, "k_scale": 1.0},
}
CAP_LIMIT = 0.05


def variant(name: str, window: int | None = None, k_scale: float | None = None) -> tuple[str, dict]:
    """보조 실행: 기본 설정의 창 길이나 군집 수 배율만 바꾼 설정과 그 이름."""
    cfg = dict(CONFIGS[name])
    if window:
        cfg["window"] = window
    if k_scale:
        cfg["k_scale"] = k_scale
    if not window and not k_scale:
        return name, cfg
    return f"{name}-w{cfg['window']}-k{cfg['k_scale']:g}", cfg


def mean_pair_corr(E: np.ndarray) -> float:
    """서로 다른 두 줄 상관의 평균. 분산 0인 줄은 상관 0. N×N 행렬을 만들지 않으려고 표준화한 줄 합으로 구한다."""
    z = E - E.mean(axis=1, keepdims=True)
    sd = np.sqrt((z ** 2).mean(axis=1, keepdims=True))
    z = np.divide(z, sd, out=np.zeros_like(z), where=sd > 0)
    s = z.sum(axis=0)
    n, w = z.shape
    return float((s @ s - (z ** 2).sum()) / (w * n * (n - 1)))


def cap_weights(cap: np.ndarray, kind: str, limit: float = CAP_LIMIT) -> np.ndarray:
    """시가총액 → 시장 수익률 비중(합 1). 시가총액을 모르는 종목은 0. sqrtcap은 √시가총액 비례,
    capped는 시가총액 비례로 두고 limit을 넘는 몫을 나머지에 비중대로 다시 나눈다(다시 넘는 종목이 없을 때까지)."""
    c = np.where(np.isfinite(cap) & (cap > 0), cap, 0.0)
    w = np.sqrt(c) if kind == "sqrtcap" else c.astype(float)
    w = w / w.sum()
    if kind == "capped":
        fixed = np.zeros(len(w), dtype=bool)
        while (over := (w > limit + 1e-12) & ~fixed).any():
            fixed |= over
            w[fixed] = limit
            w[~fixed] *= (1 - limit * fixed.sum()) / w[~fixed].sum()
    return w


def weighted_market(R: np.ndarray, w: np.ndarray) -> np.ndarray:
    """종목 × 날짜 수익률의 날짜별 가중 평균. 그날 수익률이 없는 종목은 빼고 남은 비중으로 나눈다."""
    W = np.where(np.isfinite(R), w[:, None], 0.0)
    tot = W.sum(axis=0)
    return np.divide((np.nan_to_num(R) * W).sum(axis=0), tot, out=np.full(R.shape[1], np.nan), where=tot > 0)


def _nanmean(a: np.ndarray) -> np.ndarray:
    """axis 0 평균. 값이 하나도 없는 열은 경고 없이 NaN."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(a, axis=0)


def top_value(value: np.ndarray, t: int, window: int, cols: np.ndarray, top: int | float) -> np.ndarray:
    """cols 중 창 평균 거래대금 상위 종목(위치). 거래가 없는 날은 평균에서 뺀다."""
    avg = _nanmean(value[t - window: t + 1, cols])
    keep = top if top >= 1 else int(np.ceil(top * len(cols)))
    order = np.argsort(-np.nan_to_num(avg, nan=-np.inf), kind="stable")
    return np.sort(cols[order[:keep]])


def cluster_groups(lr: np.ndarray, value: np.ndarray, index_lr: np.ndarray, t: int, cfg: dict,
                   market: str, cap: np.ndarray | None = None) -> dict[int, int]:
    """종목 위치 → 응집도 기준을 넘은 군집 라벨(명세서 3.5의 1~5번을 cfg대로 바꿔 적용)."""
    import cluster

    w = cfg["window"]
    # 명세서 3.5의 1번 '252일 중 200일'을 창 길이에 비례해 늘린다
    cols = np.flatnonzero(window_mask(lr, t, w, round(DAILY_MIN_RETURNS * w / DAILY_WINDOW)))
    if cfg["top"]:
        cols = top_value(value, t, w, cols, cfg["top"])
    R = lr[t - w + 1: t + 1, cols].T
    if cfg["market"] == "ew":
        m = _nanmean(R)
    elif cfg["market"] in ("sqrtcap", "capped"):
        # cap: 시점 t의 종목별 시가총액(패널 열 순서). 창 안에서는 비중을 고정한다
        m = weighted_market(R, cap_weights(cap[cols], cfg["market"]))
    else:
        m = index_lr[t - w + 1: t + 1]
    E = residualize(R, m)
    labels = cluster.cluster_labels(E, round(N_CLUSTERS[market] * cfg["k_scale"]), n=w)
    coh = cluster.cohesion(E, labels)
    # 서비스(assign)는 남는 군집이 없으면 실패하지만, 실험은 그 달을 전부 업종 대체 묶음으로 두고 비교를 이어 간다
    th = cluster.MIN_COHESION + (mean_pair_corr(E) if cfg.get("rel") else 0.0)
    return {int(cols[i]): int(k) for i, k in enumerate(labels) if coh[int(k)] >= th}


def service_groups(pool: np.ndarray, kept: dict[int, int], sector: np.ndarray) -> np.ndarray:
    """풀 종목마다 서비스가 붙일 묶음: 남은 군집이면 군집, 아니면 업종 대체 묶음(명세서 3.5의 6번)."""
    return np.array([f"c{kept[p]}" if p in kept else f"s:{sector[p]}" for p in pool])


def pool_at(panel: dict, t: int) -> np.ndarray:
    """세 방식이 함께 쓰는 후보 풀: 창 252 대상 중 거래대금 상위 50%이면서 업종이 있는 종목(계획서 '내가 정한 것' 2번)."""
    cols = np.flatnonzero(window_mask(panel["lr"], t, POOL_WINDOW, POOL_MIN_RET) & pd.notna(panel["sector"]))
    return top_value(panel["value"], t, POOL_WINDOW, cols, POOL_TOP)


def run_month(panel: dict, i: int, t: int, t_next: int, groups_by_cfg: dict[str, dict | None], n: int,
              draws: int) -> list[dict]:
    """시점 t에 방식별로 포트폴리오 draws개를 뽑아 t_next까지의 지표 평균. 묶음이 n개보다 적은 방식은 skipped."""
    pool = pool_at(panel, t)
    hold = panel["close"][t: t_next + 1, pool]
    crash = panel["crash"][t + 1: t_next + 1]
    month = str(panel["dates"][t].astype("datetime64[M]"))
    sector = panel["sector"][pool].astype(str)
    plans = [("random", sector, False), ("sector", sector, True)]
    plans += [(name, None if kept is None else service_groups(pool, kept, panel["sector"]), True)
              for name, kept in groups_by_cfg.items()]
    rows = []
    for method, groups, distinct in plans:
        row = {"month": month, "method": method, "n": n, "skipped": True}
        # 방식마다 시드를 따로 둬서 설정을 더하거나 빼도 무작위·업종 분산 표본이 같다
        rng = np.random.default_rng([i, n, zlib.crc32(method.encode())])
        if groups is not None:
            try:
                ports = sample(groups, n, draws, rng, distinct)
            except ValueError:
                ports = None
            if ports is not None:
                m = holding_metrics(hold, ports, crash)
                row.update({k: float(np.nanmean(v)) if np.isfinite(v).any() else np.nan for k, v in m.items()})
                row.update(skipped=False, n_groups=len(np.unique(groups)))
                if method not in ("random", "sector"):
                    row["coverage"] = float(np.mean(np.char.startswith(groups.astype(str), "c")))
        rows.append(row)
    return rows


def summarize(months: pd.DataFrame, crisis: set[str]) -> pd.DataFrame:
    """설정마다 (c) − (b) 차이와 판정(계획서 '내가 정한 것' 7번). months는 run_month 행에 ari를 더한 것."""
    from scipy import stats

    ok = months[~months["skipped"].astype(bool)]
    piv = {k: ok.pivot_table(index="month", columns="method", values=k) for k in METRICS}
    out = []
    for cfg in sorted(set(ok["method"]) - {"random", "sector"}):
        d = {k: (piv[k][cfg] - piv[k]["sector"]).dropna() for k in METRICS}
        v = d["vol"]
        in_crisis = v.index.isin(sorted(crisis))
        row = {"config": cfg, "months": len(v), "vol_diff": v.mean(),
               "p_value": stats.ttest_1samp(v, 0.0, alternative="less").pvalue if len(v) > 1 else np.nan,
               "share_better": (v < 0).mean(), "crisis_months": int(in_crisis.sum()),
               "crisis_vol_diff": v[in_crisis].mean(),
               "crisis_mdd_diff": d["mdd"][d["mdd"].index.isin(sorted(crisis))].mean(),
               "mdd_diff": d["mdd"].mean(), "crash_diff": d["crash_ret"].mean(),
               "covid_vol_diff": v.get("2020-03", np.nan),
               "avg_vol_diff": d["avg_vol"].mean(), "div_diff": d["div_ratio"].mean(),
               "div_p": stats.ttest_1samp(d["div_ratio"], 0.0, alternative="less").pvalue if len(v) > 1 else np.nan,
               "div_share_better": (d["div_ratio"] < 0).mean()}
        for k in METRICS:
            for m in ("random", "sector", cfg):
                row[f"{k}_{'cfg' if m == cfg else m}"] = piv[k][m].mean()
        mine = ok[ok["method"] == cfg]
        row["ari_mean"] = mine["ari"].mean() if "ari" in mine else np.nan
        row["coverage"] = mine["coverage"].mean() if "coverage" in mine else np.nan
        # 분산 비율도 업종보다 나쁘지 않아야 한다: 2026-12-04 실행에서 미국 ew_top1000 창 504는 변동성이 0.29%p 낮았지만
        # 구성 종목 평균 변동성이 0.99%p 낮아서였고 분산 비율은 오히려 높았다(묶음을 고르는 확률이 바꾼 종목 구성 효과)
        row["adopt"] = bool(row["vol_diff"] < 0 and row["p_value"] < 0.05 and row["div_diff"] <= 0
                            and row["crisis_vol_diff"] <= 0 and row["crisis_mdd_diff"] <= 0)
        out.append(row)
    return pd.DataFrame(out)


def load_panel(market: str) -> dict:
    z = np.load(OUT / f"panel_{market}.npz")
    # 미국 티커 "NA"를 pandas 기본 결측 문자열로 읽지 않게 빈 칸만 결측으로 본다
    meta = pd.read_csv(OUT / f"meta_{market}.csv", dtype=str, keep_default_na=False, na_values=[""])
    meta = meta.set_index("symbol").reindex(z["symbols"])
    panel = {k: z[k] for k in z.files}
    panel["sector"] = meta["sector"].to_numpy(dtype=object)
    panel["lr"] = log_returns(panel["close"])
    panel["ilr"] = log_returns(panel["index_close"][:, None])[:, 0]
    return panel


def _groups_for(panel: dict, points: list[int], name: str, cfg: dict, market: str, reuse: bool) -> dict[int, dict | None]:
    """시점 위치 → 남은 군집(종목 위치 → 라벨). 창이 모자라는 시점은 None. out/groups_*.json에 쌓는다."""
    path = OUT / f"groups_{market}_{name}.json"
    sym = panel["symbols"]
    cache = json.loads(path.read_text()) if reuse and path.exists() else {}
    pos = {s: j for j, s in enumerate(sym)}
    out = {}
    for t in points:
        key = str(panel["dates"][t])
        if key not in cache:
            cache[key] = None if t < cfg["window"] else {
                str(sym[j]): k for j, k in cluster_groups(panel["lr"], panel["value"], panel["ilr"], t, cfg, market,
                                                    panel["cap"][t] if "cap" in panel else None).items()}
        out[t] = None if cache[key] is None else {pos[s]: k for s, k in cache[key].items()}
    path.write_text(json.dumps(cache))
    return out


def main() -> None:
    import cluster

    p = argparse.ArgumentParser()
    p.add_argument("--market", required=True, choices=("kr", "us"))
    p.add_argument("--configs", nargs="+", default=list(CONFIGS))
    p.add_argument("--base", help="보조 실행: 이 설정에서 --window·--k-scale만 바꾼다")
    p.add_argument("--window", type=int)
    p.add_argument("--k-scale", type=float)
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--draws", type=int, default=300)
    p.add_argument("--reuse", action="store_true")
    args = p.parse_args()

    market = args.market
    cfgs = dict([variant(args.base, args.window, args.k_scale)]) if args.base else {c: CONFIGS[c] for c in args.configs}
    panel = load_panel(market)
    points = formation_points(panel["dates"], START, POOL_WINDOW)
    panel["crash"] = crash_days(panel["ilr"], points[0] + 1)
    groups = {name: _groups_for(panel, points, name, cfg, market, args.reuse) for name, cfg in cfgs.items()}

    rows, hold_ret = [], {}
    for i, (t, t_next) in enumerate(zip(points, points[1:])):
        month_rows = run_month(panel, i, t, t_next, {name: g[t] for name, g in groups.items()}, args.n, args.draws)
        for r in month_rows:
            g = groups.get(r["method"])
            if g is not None and i > 0 and g[t] is not None and g[points[i - 1]] is not None:
                both = sorted(set(g[t]) & set(g[points[i - 1]]))
                r["ari"] = cluster.adjusted_rand([g[t][s] for s in both], [g[points[i - 1]][s] for s in both]) \
                    if len(both) >= 2 else np.nan
        rows += month_rows
        hold_ret[month_rows[0]["month"]] = float(np.nansum(panel["ilr"][t + 1: t_next + 1]))

    new = pd.DataFrame(rows)
    path = OUT / f"months_{market}.csv"
    if path.exists():
        old = pd.read_csv(path, dtype={"month": str})
        new = pd.concat([old[~((old["n"] == args.n) & old["method"].isin(new["method"].unique()))], new])
    new.to_csv(path, index=False)

    hr = pd.Series(hold_ret)
    crisis = set(hr[hr <= hr.quantile(CRISIS_Q)].index)
    summary = pd.concat([summarize(new[new["n"] == n], crisis).assign(n=n) for n in sorted(new["n"].unique())])
    summary.to_csv(OUT / f"summary_{market}.csv", index=False)
    (OUT / f"crisis_{market}.json").write_text(json.dumps(sorted(crisis)))

    mega_path = OUT / f"mega_{market}.json"
    mega = json.loads(mega_path.read_text()) if mega_path.exists() else {}
    last, pos = points[-1], {s: j for j, s in enumerate(panel["symbols"])}
    for name, g in groups.items():
        kept = g[last] or {}
        mega[name] = {s: (f"c{kept[pos[s]]}" if pos.get(s) in kept else f"s:{panel['sector'][pos[s]]}")
                      if s in pos else None for s in MEGA[market]}
    mega_path.write_text(json.dumps(mega, ensure_ascii=False, indent=1))

    cols = ["config", "n", "months", "vol_diff", "p_value", "share_better", "crisis_vol_diff", "crisis_mdd_diff",
            "crash_diff", "covid_vol_diff", "avg_vol_diff", "div_diff", "div_p", "coverage", "ari_mean", "adopt"]
    print(f"analyze market={market} points={len(points)} crisis={sorted(crisis)}")
    print(summary[cols].to_string(index=False, float_format=lambda x: f"{x:.4f}"))


if __name__ == "__main__":
    main()
