"""HAR 로그정규 편의 보정(exp(μ) vs exp(μ + 0.5·σ²)) 워크포워드 검증(JMC-93 기준 C).

PostgreSQL batch_price_daily·batch_calendar·batch_instrument에서 pipelines/spark/features.py·train.py와
같은 공식으로 RV5·RV20·RV60·정답 y를 만들고 2019~2026 연도별 워크포워드로 비교한다.

사용법:
    .venv/Scripts/python.exe model/multifactor_erc/har_bias.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipelines" / "collect"))
from common import load_env  # noqa: E402

RV_WINDOWS = (5, 20, 60)
HORIZON = 20
Y_MIN_VALID = HORIZON - 5
MIN_TRADING_DAYS = 60
FIRST_TEST_YEAR = 2019
OUT_DIR = Path(__file__).resolve().parent / "out"


def connect():
    e = load_env()
    return psycopg.connect(
        host="127.0.0.1",
        port=e.get("POSTGRES_PORT", "5432"),
        dbname=e["POSTGRES_DB"],
        user=e["POSTGRES_USER"],
        password=e["POSTGRES_PASSWORD"],
        connect_timeout=10,
    )


def build_features_matrix(conn, market: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(dates_int, rv5, rv20, rv60, y, years) 1D 배열 반환. 레버리지 제외, 거래일 격자 기준."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT max(p.date) FROM batch_price_daily p JOIN batch_instrument i ON i.id = p.instrument_id "
            "WHERE i.market = %s AND p.volume > 0",
            [market],
        )
        as_of = cur.fetchone()[0]
        cur.execute(
            "SELECT date FROM batch_calendar WHERE market = %s AND date <= %s ORDER BY date",
            [market, as_of],
        )
        cal = [r[0] for r in cur.fetchall()]
        cur.execute(
            "SELECT p.instrument_id, p.date, p.close "
            "FROM batch_price_daily p JOIN batch_instrument i ON i.id = p.instrument_id "
            "WHERE i.market = %s AND NOT i.leveraged AND p.volume > 0 AND p.close > 0 AND p.date <= %s",
            [market, as_of],
        )
        rows = cur.fetchall()

    cal_idx = pd.Index(cal, name="date")
    df = pd.DataFrame(rows, columns=["iid", "date", "close"])
    # 유효 거래일 60일 미만 종목 제외(features.py MIN_TRADING_DAYS)
    counts = df.groupby("iid").size()
    keep_ids = counts[counts >= MIN_TRADING_DAYS].index
    df = df[df["iid"].isin(keep_ids)]

    px = df.pivot(index="date", columns="iid", values="close").reindex(cal_idx).to_numpy(dtype=np.float64)
    # 캘린더 격자상 이웃 날짜의 로그 수익률: 거래정지(NaN) 앞뒤는 자연히 NaN
    r = np.full_like(px, np.nan)
    r[1:] = np.log(px[1:] / px[:-1])
    r2 = np.where(np.isfinite(r), r * r, 0.0)
    ok = np.isfinite(r).astype(np.int32)
    traded = np.isfinite(px)

    T, N = px.shape
    cs_r2 = np.vstack([np.zeros((1, N)), np.cumsum(r2, axis=0)])
    cs_ok = np.vstack([np.zeros((1, N), dtype=np.int32), np.cumsum(ok, axis=0)])

    def rolling_vol(win: int, min_valid: int) -> np.ndarray:
        out = np.full((T, N), np.nan)
        s_r2 = cs_r2[win:] - cs_r2[:-win]
        s_ok = cs_ok[win:] - cs_ok[:-win]
        valid = s_ok >= min_valid
        with np.errstate(divide="ignore", invalid="ignore"):
            v = np.sqrt(252.0 / np.where(valid, s_ok, 1) * s_r2)
        out[win - 1:] = np.where(valid, v, np.nan)
        return out

    rv5 = rolling_vol(5, math.ceil(0.75 * 5))
    rv20 = rolling_vol(20, math.ceil(0.75 * 20))
    rv60 = rolling_vol(60, math.ceil(0.75 * 60))

    # 정답 y: t+1 .. t+HORIZON (앞 20거래일, 유효 수익률 >= 15일)
    y = np.full((T, N), np.nan)
    fut_r2 = cs_r2[HORIZON + 1:] - cs_r2[1:T - HORIZON + 1]
    fut_ok = cs_ok[HORIZON + 1:] - cs_ok[1:T - HORIZON + 1]
    fut_valid = fut_ok >= Y_MIN_VALID
    with np.errstate(divide="ignore", invalid="ignore"):
        vy = np.sqrt(252.0 / np.where(fut_valid, fut_ok, 1) * fut_r2)
    y[:T - HORIZON] = np.where(fut_valid, vy, np.nan)

    mask = traded & (rv5 > 0) & (rv20 > 0) & (rv60 > 0) & (y > 0)
    t_idx, _ = np.nonzero(mask)
    years = np.array([d.year for d in cal], dtype=np.int32)[t_idx]
    return t_idx.astype(np.int32), rv5[mask], rv20[mask], rv60[mask], y[mask], years


def qlike_vec(y: np.ndarray, yhat: np.ndarray) -> np.ndarray:
    ratio = (y / yhat) ** 2
    return ratio - np.log(ratio) - 1.0


def run_market(conn, market: str) -> list[dict]:
    t_idx, rv5, rv20, rv60, y, years = build_features_matrix(conn, market)
    l5, l20, l60, ly = np.log(rv5), np.log(rv20), np.log(rv60), np.log(y)
    ones = np.ones_like(l5)
    X = np.column_stack([ones, l5, l20, l60])

    results = []
    for year in sorted(int(yr) for yr in np.unique(years) if yr >= FIRST_TEST_YEAR):
        test_mask = years == year
        first_t = int(t_idx[test_mask].min())
        train_mask = t_idx <= first_t - HORIZON
        if not np.any(train_mask) or not np.any(test_mask):
            continue
        Xt, yt = X[train_mask], ly[train_mask]
        coef = np.linalg.solve(Xt.T @ Xt, Xt.T @ yt)
        resid = yt - Xt @ coef
        # 로그정규 편의 보정: E[Y|X] = exp(μ + 0.5·σ²), 자유도(n-4) 보정 분산
        sigma2 = float(np.sum(resid * resid) / max(len(resid) - 4, 1))
        bias_factor = math.exp(0.5 * sigma2)

        mu_test = X[test_mask] @ coef
        y_test = y[test_mask]
        preds = {
            "har_raw": np.exp(mu_test),
            "har_adj": np.exp(mu_test + 0.5 * sigma2),
            "rv20": rv20[test_mask],
        }
        row = {"market": market, "year": year, "n": int(test_mask.sum()), "sigma2": round(sigma2, 5),
               "bias_factor": round(bias_factor, 4)}
        for name, yhat in preds.items():
            q = qlike_vec(y_test, yhat)
            row[f"{name}_qlike"] = float(np.mean(q))
            row[f"{name}_qlike_med"] = float(np.median(q))
            row[f"{name}_rmse"] = float(np.sqrt(np.mean((y_test - yhat) ** 2)))
            row[f"{name}_mean_ratio"] = float(np.mean(y_test / yhat))
            row[f"{name}_med_ratio"] = float(np.median(y_test / yhat))
        results.append(row)
    return results


def summarize(rows: list[dict]) -> dict:
    df = pd.DataFrame(rows)
    summary = {}
    for market, g in df.groupby("market"):
        # 표본 수 가중 평균 대신 연도 균등 평균과 전체 표본 가중 평균을 함께 본다
        w = g["n"] / g["n"].sum()
        s = {}
        for name in ("har_raw", "har_adj", "rv20"):
            s[name] = {
                "qlike": float((g[f"{name}_qlike"] * w).sum()),
                "qlike_med": float((g[f"{name}_qlike_med"] * w).sum()),
                "rmse": float((g[f"{name}_rmse"] * w).sum()),
                "mean_ratio": float((g[f"{name}_mean_ratio"] * w).sum()),
                "med_ratio": float((g[f"{name}_med_ratio"] * w).sum()),
            }
        raw, adj = s["har_raw"], s["har_adj"]
        # 기준 C: 평균 QLIKE 개선, 중앙값 QLIKE 악화 <= 0.01, 보정 비율이 1.0에 더 가까움
        passed = (
            adj["qlike"] < raw["qlike"]
            and adj["qlike_med"] <= raw["qlike_med"] + 0.01
            and abs(adj["mean_ratio"] - 1.0) < abs(raw["mean_ratio"] - 1.0)
        )
        s["bias_factor_mean"] = float(g["bias_factor"].mean())
        s["criterion_c_pass"] = passed
        summary[market] = s
    return summary


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        rows = run_market(conn, "kr") + run_market(conn, "us")
    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "har_bias_yearly.csv", index=False)
    summary = summarize(rows)
    (OUT_DIR / "har_bias_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
