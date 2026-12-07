"""추천 총점의 시장 간 분포 차이 (4단계 점검 Task 13, 설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 할 일 2).

    python market_spread.py [--weighted]   # out/samples_*_iqr.csv(backtest.py가 만든 월별 표본)로 잰다

큐레이션은 두 시장 후보를 총점 하나로 줄 세운다. 총점은 시장 안에서 표준화하므로 시장마다 꼬리 모양이 다르면
한 시장 후보가 위쪽을 차지한다. 날짜마다 시장별 p95·p90·표준편차를 보고, 차이가 크면 시장 안 순위로 줄 세운다.
모집단은 백테스트·추천 후보와 같은 거래대금 백분위 50 이상이다.
"""
import argparse

import pandas as pd

import backtest as bt

# Task 13 판정: 날짜 평균 |p90 차이|가 이 점수를 넘거나 표준편차 비가 이 범위 밖이면 '차이 큼'
GAP_P90 = 3.0
STD_RATIO = (0.8, 1.25)


def spread(df: pd.DataFrame) -> pd.DataFrame:
    """열 market, as_of, total → as_of마다 p95_kr, p90_kr, std_kr, p95_us, p90_us, std_us, gap_p90(kr − us), std_ratio(kr ÷ us)."""
    g = df.dropna(subset=["total"]).groupby(["as_of", "market"])["total"]
    stats = pd.DataFrame({"p95": g.quantile(0.95), "p90": g.quantile(0.9), "std": g.std()}).unstack("market")
    stats.columns = [f"{k}_{m}" for k, m in stats.columns]
    out = stats.reset_index()
    out["gap_p90"] = out["p90_kr"] - out["p90_us"]
    out["std_ratio"] = out["std_kr"] / out["std_us"]
    return out


def liquid(samples: pd.DataFrame) -> pd.DataFrame:
    """시장·날짜마다 거래대금 백분위 50 이상인 행(backtest와 같은 모집단). 이어 붙인 표본의 겹친 인덱스를 새로 매긴다."""
    s = samples.reset_index(drop=True)
    mask = s.groupby(["market", "as_of"], group_keys=False)[["value60"]].apply(bt.liquid_mask)
    return s[mask.reindex(s.index, fill_value=False)]


def verdict(s: pd.DataFrame) -> dict:
    gap, ratio = s["gap_p90"].abs().mean(), s["std_ratio"].mean()
    return {"gap_p90": gap, "std_ratio": ratio,
            "large": bool(gap > GAP_P90 or not STD_RATIO[0] <= ratio <= STD_RATIO[1])}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--weighted", action="store_true", help="그달 score_5d로 비중을 바꾼 총점으로도 잰다")
    args = p.parse_args()
    samples = pd.concat([pd.read_csv(bt.OUT / f"samples_{m}_iqr.csv", dtype={"symbol": str}) for m in ("kr", "us")])
    # 두 시장의 월말 거래일이 달라(휴장일) 같은 달끼리 비교하도록 as_of를 달로 바꾼다
    samples = liquid(samples).assign(as_of=lambda d: d["as_of"].str[:7])
    runs = {"equal": samples}
    if args.weighted:
        sent = pd.concat([pd.read_csv(bt.OUT / f"sentiment_{m}.csv") for m in ("kr", "us")])
        runs["weighted"] = bt.weighted(samples, sent)
    for name, df in runs.items():
        s = spread(df)
        s.to_csv(bt.OUT / f"spread_{name}.csv", index=False)
        v = verdict(s)
        print(f"{name}: months={len(s)} mean|gap_p90|={v['gap_p90']:.2f} mean std_ratio={v['std_ratio']:.2f} "
              f"large={v['large']}")
        print(s[[c for c in s.columns if c != "as_of"]].mean().round(2).to_string())


if __name__ == "__main__":
    main()
