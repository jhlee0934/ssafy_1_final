"""gold/features → HAR 계수(/lake/model/{market}/har/current.json)와 gold/model_eval (명세서 3.1, 설계 5.4).

채택 기준(QLIKE 평균이 rv20보다 낮고 DM 단측 p < 0.05)을 넘을 때만 current.json을 쓰고, 못 넘으면 지워
predict가 rv20으로 내게 한다. 판정은 /lake/model/{market}/har/last_eval.json에 남는다.

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/train.py [--market kr] [--as-of YYYY-MM-DD]

HAR: ln y = b0 + b1 ln RV5 + b2 ln RV20 + b3 ln RV60, 시장별 전 종목 합동 OLS.
"""
import argparse
import json
import math
from datetime import datetime, timezone

import numpy as np
from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from features import HORIZON
from silver import MARKETS

METHOD = "har@1"
BASELINE = "rv20@1"
FIRST_TEST_YEAR = 2019
# 명세서 3.1: 정답 창 20거래일이 겹쳐 날짜별 손실 차가 자기상관을 갖는다
DM_LAG = HORIZON
ADOPT_P = 0.05
# 명세서 3.1: 평가·채택은 rv5·rv20·rv60이 모두 이 값(연 1%) 이상인 행만 본다. 거래가 거의 없는 종목의 RV≈1e-6 행은
# 손실 하나가 1e10 수준이라 그날 손실 차를 지배하고 DM 검정의 분산을 키운다(미국 rv20 연 QLIKE 평균 3만~80만, MR !120 리뷰).
# rv20만 보면 rv5가 0에 가까운 행에서 HAR 예측이 같은 식으로 작아진다. 더 올리지 않는 까닭: 단기채·머니마켓 ETF는 연 몇 %가 정상이다
EVAL_RV_FLOOR = 0.01


def _x() -> list[Column]:
    return [F.lit(1.0), F.log("rv5"), F.log("rv20"), F.log("rv60")]


def fit_har(df: DataFrame) -> list[float]:
    # 계수 4개를 위해 Spark ML 파이프라인을 세우지 않는다(설계 7절). XᵀX와 Xᵀt를 한 번에 합해 드라이버에서 푼다
    x, t = _x(), F.log("y")
    sums = [F.sum(x[i] * x[j]) for i in range(4) for j in range(i, 4)] + [F.sum(x[i] * t) for i in range(4)]
    v = df.agg(*sums).first()
    # 첫 합은 행 수다. 표본이 비면 None이 NaN 계수가 되어 current.json에 쓰이고 예측이 전부 걸러진다
    if not v[0]:
        raise ValueError("HAR 학습 표본이 비었다")
    xtx, k = np.zeros((4, 4)), 0
    for i in range(4):
        for j in range(i, 4):
            xtx[i, j] = xtx[j, i] = v[k]
            k += 1
    return [float(b) for b in np.linalg.solve(xtx, np.array(v[k:], dtype=float))]


def har_hat(coef: list[float]) -> Column:
    # 설계 7절: 로그 정규 편의 보정을 하지 않는다. QLIKE로 rv20과 비교해 보고 필요하면 har@2로 바꾼다
    return F.exp(sum((F.lit(b) * xi for b, xi in zip(coef, _x())), F.lit(0.0)))


def _qlike_loss(y: str, yhat: str) -> Column:
    ratio = (F.col(y) / F.col(yhat)) ** 2
    return ratio - F.log(ratio) - 1


def qlike(df: DataFrame, y: str, yhat: str) -> float:
    return float(df.agg(F.avg(_qlike_loss(y, yhat))).first()[0])


def qlike_median(df: DataFrame, y: str, yhat: str) -> float:
    # 예측이 0에 가까운 몇 행(거래가 거의 없는 종목의 rv20≈1e-6)이 평균을 지배한다(미국 2021년 상위 10행이 합의 99.9995%).
    # 모델 채택 판단이 그 몇 행에 끌려가지 않게 중앙값을 함께 남긴다(명세서 3.1)
    return float(df.agg(F.percentile_approx(_qlike_loss(y, yhat), 0.5, 10000)).first()[0])


def rmse(df: DataFrame, y: str, yhat: str) -> float:
    return float(df.agg(F.sqrt(F.avg((F.col(y) - F.col(yhat)) ** 2))).first()[0])


def _dates(df: DataFrame) -> list:
    return sorted(r[0] for r in df.select("date").distinct().collect())


def training_rows(feat: DataFrame, instrument: DataFrame, cutoff: str) -> DataFrame:
    # 거래일은 그 시장 features의 고유 날짜로 센다. 정답 y는 t+1…t+20을 보므로 cutoff 앞 20거래일 안의 행은 아직 정답이 없다
    days = [x for x in _dates(feat) if str(x) <= cutoff]
    if len(days) <= HORIZON:
        return feat.limit(0)
    last = days[-HORIZON - 1]
    # 설계 7절: 레버리지·인버스 ETF는 하루 변동을 배로 키워 합동 회귀를 끌고 가므로 학습에서 뺀다
    lev = instrument.where(F.col("leveraged")).select("market", "symbol")
    positive = (F.col("rv5") > 0) & (F.col("rv20") > 0) & (F.col("rv60") > 0) & (F.col("y") > 0)
    return (
        feat.where(F.col("y_valid") & positive & (F.col("date") <= F.lit(last)))
        .join(lev, ["market", "symbol"], "left_anti")
    )


def walk_forward(rows: DataFrame, first_test_year: int = FIRST_TEST_YEAR, gap: int = HORIZON) -> list[dict]:
    # cache는 부르는 쪽(main)이 맡는다. 여기서 풀면 같은 객체라 main의 캐시까지 풀려 뒤의 적합이 원본을 다시 읽는다
    days = _dates(rows)
    out = []
    for year in sorted({x.year for x in days if x.year >= first_test_year}):
        first = days.index(min(x for x in days if x.year == year))
        # 시험 연도 첫날보다 gap거래일 이상 앞선 행만 학습한다. 그보다 가까운 행의 정답 창은 시험 기간과 겹친다
        if first - gap < 0:
            continue
        train_end = days[first - gap]
        train = rows.where(F.col("date") <= F.lit(train_end))
        # 학습은 전 행으로 하고, 평가에서만 두 방법 모두 같은 행을 뺀다
        test = rows.where((F.year("date") == year) & (F.least("rv5", "rv20", "rv60") >= EVAL_RV_FLOOR))
        n = test.count()
        if n == 0 or train.limit(1).count() == 0:
            continue
        test = test.withColumn("har", har_hat(fit_har(train))).withColumn("rv", F.col("rv20"))
        # DM 검정용: 날짜별 횡단면 평균 손실 차(HAR − rv20)를 날짜 순으로
        daily = test.groupBy("date").agg(F.avg(_qlike_loss("y", "har") - _qlike_loss("y", "rv")).alias("d"))
        diffs = [r.d for r in daily.orderBy("date").collect()]
        for method, col in ((METHOD, "har"), (BASELINE, "rv")):
            e = {"method": method, "test_year": year, "train_end": str(train_end), "n": n,
                 "qlike": qlike(test, "y", col), "qlike_med": qlike_median(test, "y", col),
                 "rmse": rmse(test, "y", col)}
            if method == METHOD:
                e["diffs"] = diffs
            out.append(e)
    return out


def dm_test(diffs: list[float], lag: int = DM_LAG) -> tuple[float, float]:
    """Diebold-Mariano(Newey-West, Bartlett). 단측 p = Φ(DM): 손실 차가 음수(HAR이 나음)일수록 작다."""
    t = len(diffs)
    # 차이가 모두 같으면 분산이 0이라 검정할 수 없다(부동소수 오차로 0이 아닌 아주 작은 분산이 나와 유의하게 보이므로 먼저 거른다)
    if t < 2 or max(diffs) == min(diffs):
        return 0.0, 1.0
    m = sum(diffs) / t
    dev = [x - m for x in diffs]
    gamma = [sum(dev[i] * dev[i - k] for i in range(k, t)) / t for k in range(min(lag, t - 1) + 1)]
    lrv = gamma[0] + 2 * sum((1 - k / (lag + 1)) * gamma[k] for k in range(1, len(gamma)))
    # 채택하지 않게 p = 1로 둔다
    if lrv <= 0:
        return 0.0, 1.0
    stat = m / math.sqrt(lrv / t)
    return stat, 0.5 * math.erfc(-stat / math.sqrt(2))


def select(evals: list[dict], diffs: list[float]) -> dict:
    """명세서 3.1 채택 기준. 시험 연도들의 QLIKE 평균을 행 수로 가중해 모아 비교한다."""
    def pooled(method: str) -> float:
        rows = [e for e in evals if e["method"] == method]
        return sum(e["qlike"] * e["n"] for e in rows) / sum(e["n"] for e in rows)

    q_har, q_rv = pooled(METHOD), pooled(BASELINE)
    stat, p = dm_test(diffs)
    return {"qlike_har": q_har, "qlike_rv20": q_rv, "dm": stat, "p": p,
            "adopted": bool(q_har < q_rv and p < ADOPT_P)}


def main() -> None:
    from common import GOLD, MODEL, SILVER, delete_path, get_spark, write_text
    from features import market_as_of

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of", help="학습에 쓸 마지막 날. 없으면 거래량이 있는 최신 거래일")
    args = p.parse_args()

    spark = get_spark("train")
    for market in [args.market] if args.market else MARKETS:
        as_of = args.as_of or market_as_of(spark.read.parquet(f"{SILVER}/price_daily/market={market}"))
        feat = spark.read.parquet(f"{GOLD}/features/market={market}")
        instrument = spark.read.parquet(f"{SILVER}/instrument/market={market}")
        rows = training_rows(feat, instrument, as_of).cache()
        if rows.limit(1).count() == 0:
            # 새 시장이나 20거래일이 안 되는 데이터. 모델 파일을 쓰지 않아 predict가 rv20으로 대신 낸다
            print(f"train market={market} skipped: no training rows (as_of={as_of})")
            rows.unpersist()
            continue

        trained_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        evals = [dict(e, market=market, trained_at=trained_at) for e in walk_forward(rows)]
        cols = ["market", "method", "test_year", "train_end", "n", "qlike", "qlike_med", "rmse", "trained_at"]
        spark.createDataFrame([[e[c] for c in cols] for e in evals],
                              "market string, method string, test_year int, train_end string, n long, "
                              "qlike double, qlike_med double, rmse double, trained_at string") \
            .write.mode("overwrite").parquet(f"{GOLD}/model_eval/market={market}")

        coef = fit_har(rows)
        trained_through = str(rows.agg(F.max("date")).first()[0])
        # 시험 연도가 하나도 없으면(2019년 전 데이터만) 검증할 수 없어 채택하지 않는다
        verdict = select(evals, [x for e in evals for x in e.get("diffs", [])]) if evals else \
            {"qlike_har": None, "qlike_rv20": None, "dm": None, "p": None, "adopted": False}
        verdict.update(trained_through=trained_through, trained_at=trained_at, method=METHOD)
        write_text(spark, f"{MODEL}/{market}/har/last_eval.json", json.dumps(verdict))
        current = f"{MODEL}/{market}/har/current.json"
        if verdict["adopted"]:
            write_text(spark, current, json.dumps({"b": coef, "trained_through": trained_through, "method": METHOD}))
        else:
            # 명세서 3.1: 못 넘으면 그 시장은 최선 기준선(rv20)을 쓴다. 지난 모델도 남기지 않는다(사용자 결정 2026-12-22)
            delete_path(spark, current)
        print(f"train market={market} rows={rows.count()} trained_through={trained_through} b={[round(b, 4) for b in coef]} "
              f"adopted={verdict['adopted']} qlike_har={verdict['qlike_har']} qlike_rv20={verdict['qlike_rv20']} p={verdict['p']}")
        for e in evals:
            print(f"  eval {e['test_year']} {e['method']:7s} n={e['n']} qlike={e['qlike']:.4f} "
                  f"qlike_med={e['qlike_med']:.4f} rmse={e['rmse']:.4f}")
        rows.unpersist()
    spark.stop()


if __name__ == "__main__":
    main()
