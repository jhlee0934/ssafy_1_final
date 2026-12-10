"""주기별 시뮬레이션(JMC-76)의 점검일별 입력. 계획 docs/superpowers/plans/2026-12-09-rebalance-simulation.md Task 2.

    docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/rebalance_sim \
        airflow-scheduler spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g inputs.py \
        [--days 2020-01-02,2020-03-02] [--out /opt/project/data/sim/inputs]

점검일 D마다 그날 이하 자료만으로 서비스 배치와 같은 함수를 불러 예측(HAR을 D까지의 자료로 다시 적합)·위험 점수·
추천 점수·군집·후보를 만들고 {out}/{D}/ 에 CSV로 쓴다. 서비스 배치가 아니다: gold·모델 파일을 건드리지 않는다.
Django 명령 run_simulation이 이 폴더를 읽어 점검일마다 배치 표에 넣고 조정안을 부른 뒤 롤백한다.
"""
import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

HERE = Path(__file__).resolve().parent
# 서비스 배치와 같은 계산을 쓰려고 pipelines/spark의 함수를 그대로 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))

START = date(2020, 1, 2)
STEP_MONTHS = 2
MARKETS = ("kr", "us")
CLUSTER_COLS = ["market", "symbol", "as_of", "cluster_id", "cluster_name", "method", "role", "parent_id", "parent_name"]


def check_days(start: date, end: date, months: int = STEP_MONTHS) -> list[date]:
    """start + k × months개월(k = 0, 1, …)을 주말이면 다음 월요일로 민 날 가운데 end 이하."""
    out, k = [], 0
    while (d := start + relativedelta(months=k * months)) <= end:
        # 시작일에서 매번 새로 더한다. 앞 결과에 이어 더하면 8/31 → 2/28 → 8/28처럼 줄어든 날이 굳는다
        rolled = np.busday_offset(np.datetime64(d), 0, roll="forward").astype(object)
        if rolled <= end:
            out.append(rolled)
        k += 1
    return out


def on_or_before(days: list[date], d: date) -> date | None:
    """정렬된 days에서 d 이하 마지막 날."""
    i = int(np.searchsorted(np.array(days, dtype="datetime64[D]"), np.datetime64(d), side="right"))
    return days[i - 1] if i > 0 else None


def main() -> None:
    from pyspark import cloudpickle
    from pyspark.sql import functions as F

    import cluster
    import cluster_candidates
    import fundamentals as fd
    import predict
    import recommend_score as rs
    import risk_score
    import train
    from common import GOLD, SILVER, get_spark
    from features import market_as_of

    p = argparse.ArgumentParser()
    p.add_argument("--out", default="/opt/project/data/sim/inputs")
    p.add_argument("--days", help="쉼표로 이은 점검일. 없으면 START부터 두 시장 마지막 일봉까지 2개월 격자")
    args = p.parse_args()
    out_root = Path(args.out)

    # build의 pandas 함수가 워커로 갈 때 모듈 이름으로만 실려 가는데, 워커의 sys.path에는 pipelines/spark가 없다.
    # 배치 잡은 스크립트 자체를 실행해 함수가 값으로 실려 가므로 같게 맞춘다(model/recommend_backtest와 같다)
    cloudpickle.register_pickle_by_value(rs)

    spark = get_spark("rebalance_sim_inputs")

    def silver(table: str, market: str):
        return spark.read.parquet(f"{SILVER}/{table}/market={market}")

    prices = {m: silver("price_daily", m).cache() for m in MARKETS}
    inst = {m: silver("instrument", m).cache() for m in MARKETS}
    fin = {m: silver("financial_q", m) for m in MARKETS}
    fy = {m: silver("financial_fy", m) for m in MARKETS}
    events = {m: silver("event", m) for m in MARKETS}
    shares = {m: silver("share_count", m) for m in MARKETS}
    feat = {m: spark.read.parquet(f"{GOLD}/features/market={m}").cache() for m in MARKETS}
    feat_days = {m: sorted(r[0] for r in feat[m].select("date").distinct().collect()) for m in MARKETS}

    last = min(date.fromisoformat(market_as_of(prices[m])) for m in MARKETS)
    days = [date.fromisoformat(s) for s in args.days.split(",")] if args.days else check_days(START, last)
    for day in days:
        folder = out_root / day.isoformat()
        if (folder / "manifest.json").exists():
            print(f"inputs day={day} skipped: manifest exists")
            continue
        folder.mkdir(parents=True, exist_ok=True)
        as_of = {m: on_or_before(feat_days[m], day) for m in MARKETS}
        if any(v is None for v in as_of.values()):
            raise RuntimeError(f"day={day} 이하 features 날짜가 없는 시장이 있다: {as_of}")

        vols, risks, recs, har = [], [], [], {}
        for m in MARKETS:
            a = as_of[m].isoformat()
            rows = train.training_rows(feat[m], inst[m], a)
            # 학습 행이 없으면 서비스처럼 rv20으로 낸다(predict가 coef None을 받는다)
            coef = train.fit_har(rows) if rows.limit(1).count() else None
            har[m] = coef
            vol = predict.predict(feat[m].where(F.col("date") == F.to_date(F.lit(a))), coef, a).cache()
            # 위험 점수 배치는 재무를 공시 지연 없이 읽는다. 과거 점검일에 아직 공시되지 않은 실적이 섞이지 않게
            # 추천 점수 백테스트와 같은 90일 지연을 둔다
            lagged = fin[m].where(F.col("period_end") <= F.lit(as_of[m] - timedelta(days=rs.BACKTEST_LAG_DAYS)))
            risk = risk_score.score(inst[m], risk_score.price_values(prices[m], a), risk_score.financial_values(lagged, a),
                                    vol, a, risk_score.event_counts(events[m], a)).cache()
            recent = prices[m].where(F.col("date") > F.date_sub(F.lit(a).cast("date"), rs.PRICE_LOOKBACK_DAYS))
            caps = (fd.market_caps(fd.anchors(shares[m], prices[m], m), prices[m], inst[m], [a])
                    if m in rs.VALUE_MARKETS else None)
            rec = rs.build(inst[m], recent, fin[m], [a], lag_days=rs.BACKTEST_LAG_DAYS, caps=caps,
                           fy=fy[m]).select(*rs.OUT_COLS)
            vols.append(vol.toPandas())
            risks.append(risk)
            recs.append(rec.toPandas())

        friday = cluster.target_as_of(spark, day)
        run = cluster.cluster_at(spark, friday, [])
        members = run.members.assign(as_of=friday, method=cluster.METHOD)[CLUSTER_COLS]
        risk_all = risks[0].unionByName(risks[1])
        # 빈 칸이 NaN이면 문자열 열에 넣을 수 없어 None으로 바꾼다
        members_sdf = spark.createDataFrame(members.astype(object).where(members.notna(), None), cluster.CLUSTER_SCHEMA)
        cands = cluster_candidates.candidates(members_sdf, risk_all).toPandas()

        pd.concat(vols).to_csv(folder / "vol_forecast.csv", index=False)
        risk_all.toPandas().to_csv(folder / "risk_score.csv", index=False)
        pd.concat(recs).to_csv(folder / "recommend_score.csv", index=False)
        members.to_csv(folder / "cluster.csv", index=False)
        cands.to_csv(folder / "cluster_candidate.csv", index=False)
        # manifest를 마지막에 써서, 중간에 죽은 날은 다음 실행이 다시 만든다
        (folder / "manifest.json").write_text(json.dumps({
            "day": day.isoformat(), "as_of": {m: as_of[m].isoformat() for m in MARKETS},
            "cluster_as_of": friday.isoformat(), "har": har}), encoding="utf-8")
        for df in risks:
            df.unpersist()
        print(f"inputs day={day} as_of={ {m: str(v) for m, v in as_of.items()} } cluster={friday} "
              f"vol={sum(len(v) for v in vols)} rec={sum(len(r) for r in recs)} cluster_rows={len(members)} "
              f"candidates={len(cands)} har={'/'.join('y' if har[m] else 'n' for m in MARKETS)}")
    spark.stop()


if __name__ == "__main__":
    main()
