"""silver → PostgreSQL batch_* (명세서 2.5, 4.2). 표마다 함수 하나를 LOADERS에 등록한다.

    spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR \
        /opt/project/pipelines/spark/load_service_db.py [--table 이름] [--market kr] [--full] [--as-of YYYY-MM-DD]

Spark는 임시 표 stg_*에만 overwrite로 쓰고, batch_* 표에는 드라이버에서 SQL로 병합한다.
batch_*를 overwrite하면 표가 다시 만들어져 batch_instrument의 id와 Django가 건 제약이 사라진다.
"""
import argparse
from datetime import timedelta
from typing import Callable

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from common import GOLD, RAW, SILVER, get_spark, gold_as_of, jdbc_props, jdbc_url, latest_partition, pg_connect
from silver import MARKETS, _latest_csv

# 증분 적재가 다시 들여다보는 기간. 이 안에서 종가가 달라진 종목을 수정주가 변경으로 본다.
LOOKBACK_DAYS = 45


def _stage(df: DataFrame, stg: str, mode: str = "overwrite") -> None:
    # reWriteBatchedInserts: 드라이버가 행마다 INSERT를 보내지 않고 여러 행을 한 문장으로 묶는다
    df.write.option("batchsize", 10000).jdbc(
        jdbc_url() + "?reWriteBatchedInserts=true", stg, mode=mode, properties=jdbc_props()
    )


INSTRUMENT_COLS = ["currency", "name", "exchange", "sector", "is_etf", "asset_class", "risk_bucket", "leveraged", "listed_at"]
DISCLOSURE_COLS = ["filed_at", "form", "title", "event_type", "url"]


def _update_changed(table: str, cols: list[str]) -> str:
    """내용이 바뀐 행만 고치고 updated_at을 올리는 ON CONFLICT 절. 매일 같은 행을 다시 병합하므로 조건이 없으면
    모든 행의 시각이 바뀌어 변경분 색인(index_es.py)이 매번 전체를 넣는다."""
    new = ", ".join(f"EXCLUDED.{c}" for c in cols)
    return (f"DO UPDATE SET {', '.join(f'{c} = EXCLUDED.{c}' for c in cols)}, updated_at = now() "
            f"WHERE ({', '.join(f'{table}.{c}' for c in cols)}) IS DISTINCT FROM ({new})")


def _merge_instrument(cur, stg: str, market: str) -> tuple[int, int]:
    """(새로 넣거나 내용이 바뀐 행 수, active를 끈 행 수)"""
    cols = ", ".join(INSTRUMENT_COLS)
    # 있는 행은 갱신만 해서 id를 그대로 둔다(다른 batch_* 표가 이 id를 가리킨다)
    cur.execute(
        f"""
        INSERT INTO batch_instrument (market, symbol, {cols}, active)
        SELECT market, symbol, {cols}, true FROM {stg}
        ON CONFLICT (market, symbol) {_update_changed("batch_instrument", [*INSTRUMENT_COLS, "active"])}
        """
    )
    changed = cur.rowcount
    # 유니버스에서 빠진 종목은 지우지 않는다(과거 시세·점수가 이 행을 가리킨다)
    cur.execute(
        f"""
        UPDATE batch_instrument b SET active = false, updated_at = now()
        WHERE b.market = %s AND b.active
          AND NOT EXISTS (SELECT 1 FROM {stg} s WHERE s.market = b.market AND s.symbol = b.symbol)
        """,
        [market],
    )
    return changed, cur.rowcount


def _merge_disclosure(cur, stg: str, market: str) -> int:
    """새로 넣거나 내용이 바뀐 행 수"""
    # batch_instrument에 없는 종목(유니버스 밖)의 공시는 조인에서 빠진다
    cur.execute(
        f"""
        INSERT INTO batch_disclosure (instrument_id, filed_at, form, title, event_type, source_id, url)
        SELECT i.id, s.filed_at::timestamp AT TIME ZONE %s, s.form, s.title, s.event_type, s.source_id, s.url
        FROM {stg} s
        JOIN batch_instrument i ON i.market = s.market AND i.symbol = s.symbol
        ON CONFLICT (instrument_id, source_id) {_update_changed("batch_disclosure", DISCLOSURE_COLS)}
        """,
        [MARKET_TZ[market]],
    )
    return cur.rowcount


def instrument(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    # 시장마다 임시 표를 따로 둔다: 두 시장의 적재가 동시에 돌아도 서로 덮어쓰지 않는다
    stg = f"stg_instrument_{market}"
    df = spark.read.parquet(f"{SILVER}/instrument/market={market}")
    # batch_instrument.name은 varchar(200)이다. 미국 구조화 채권 신탁 하나가 214자라 표시용으로 자른다
    df = df.withColumn("name", F.substring("name", 1, 200))
    n = df.count()
    if n == 0:
        # 빈 목록으로 병합하면 그 시장의 종목이 모두 active=false가 된다
        raise RuntimeError(f"silver instrument market={market} 이 비어 있다")
    _stage(df, stg)
    with pg_connect() as conn, conn.cursor() as cur:
        changed, deactivated = _merge_instrument(cur, stg, market)
        cur.execute(f"DROP TABLE {stg}")
    print(f"instrument market={market} staged={n} changed={changed} deactivated={deactivated}")


def price_daily(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    stg = f"stg_price_daily_{market}"
    silver = spark.read.parquet(f"{SILVER}/price_daily/market={market}")

    with pg_connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT max(p.date) FROM batch_price_daily p JOIN batch_instrument i ON i.id = p.instrument_id "
            "WHERE i.market = %s",
            [market],
        )
        last = cur.fetchone()[0]
    # 표가 비어 있으면 증분의 기준이 없으므로 전체를 넣는다
    cutoff = None if full or last is None else last - timedelta(days=LOOKBACK_DAYS)
    _stage(silver if cutoff is None else silver.where(F.col("date") >= F.lit(cutoff)), stg)

    # 명세서 2.5: 수정주가가 바뀐 종목은 그 종목 행을 지우고 다시 넣는다.
    # 겹치는 날짜의 종가가 달라졌으면 과거 전체가 다시 계산된 것이므로 종목 단위로 바꾼다.
    with pg_connect() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT DISTINCT i.id, i.symbol
            FROM {stg} s
            JOIN batch_instrument i ON i.market = s.market AND i.symbol = s.symbol
            JOIN batch_price_daily p ON p.instrument_id = i.id AND p.date = s.date
            WHERE p.close IS DISTINCT FROM s.close
            """
        )
        changed = cur.fetchall()
    if changed and cutoff is not None:
        # 증분이면 stg에 최근 행만 있다. 지워질 종목의 그 앞 이력을 silver에서 더한다.
        symbols = [symbol for _, symbol in changed]
        _stage(silver.where(F.col("symbol").isin(symbols) & (F.col("date") < F.lit(cutoff))), stg, mode="append")

    # 지우기와 넣기를 한 트랜잭션에 둔다: 중간에 실패해도 종목의 이력이 빈 채로 남지 않는다
    with pg_connect() as conn, conn.cursor() as cur:
        if changed:
            cur.execute("DELETE FROM batch_price_daily WHERE instrument_id = ANY(%s)", [[i for i, _ in changed]])
        cur.execute(
            f"""
            INSERT INTO batch_price_daily (instrument_id, date, open, high, low, close, volume, value)
            SELECT i.id, s.date, s.open, s.high, s.low, s.close, s.volume, s.value
            FROM {stg} s
            JOIN batch_instrument i ON i.market = s.market AND i.symbol = s.symbol
            ON CONFLICT (instrument_id, date) DO NOTHING
            """
        )
        inserted = cur.rowcount
        cur.execute(f"DROP TABLE {stg}")
    print(f"price_daily market={market} inserted={inserted} reloaded_symbols={len(changed)}")


def fx_daily(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    # 원/달러 환율은 ECOS 계열(market=kr 파티션)에서만 온다. 시장과 무관한 표라 kr 차례에 한 번만 넣는다
    if market != "kr":
        return
    stg = "stg_fx_daily"
    df = (
        spark.read.parquet(f"{SILVER}/macro_daily/market=kr")
        .where(F.col("series") == "usdkrw")
        .select("date", F.col("value").alias("usdkrw"))
    )
    _stage(df, stg)
    with pg_connect() as conn, conn.cursor() as cur:
        # 수천 행이라 매번 전체를 병합한다. ECOS가 과거 값을 고쳐도 따라간다
        cur.execute(
            f"""
            INSERT INTO batch_fx_daily (date, usdkrw)
            SELECT date, usdkrw FROM {stg}
            ON CONFLICT (date) DO UPDATE SET usdkrw = EXCLUDED.usdkrw
            """
        )
        n = cur.rowcount
        cur.execute(f"DROP TABLE {stg}")
    print(f"fx_daily upserted={n}")


# 원천 공시에는 날짜만 있다. 그 시장 현지 날짜 00:00을 UTC로 바꿔 넣는다(B 계획서 '내가 정한 것').
MARKET_TZ = {"kr": "Asia/Seoul", "us": "America/New_York"}


def disclosure(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    stg = f"stg_disclosure_{market}"
    silver = spark.read.parquet(f"{SILVER}/disclosure/market={market}")
    # batch_disclosure의 event_type은 한 칸이다. 한 공시에 유형이 여럿이면 위험 점수가 세는 dilution을 남긴다(명세서 2.3)
    events = (
        spark.read.parquet(f"{SILVER}/event/market={market}")
        .groupBy("symbol", "source_id")
        .agg(F.when(F.max(F.col("event_type") == "dilution"), "dilution").otherwise(F.min("event_type")).alias("event_type"))
    )
    rows = silver.join(events, ["symbol", "source_id"], "left")

    with pg_connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT i.symbol, max(d.filed_at) FROM batch_disclosure d JOIN batch_instrument i ON i.id = d.instrument_id "
            "WHERE i.market = %s GROUP BY i.symbol",
            [market],
        )
        loaded = dict(cur.fetchall())
    # 공시는 정정도 새 접수번호로 오므로 지난 행이 바뀌지 않는다. 증분이면 최근 구간만 다시 넣는다.
    # 다만 아직 공시가 하나도 없는 종목(새로 편입된 종목)은 과거 전체를 넣는다.
    if not full and loaded:
        cutoff = (max(loaded.values()) - timedelta(days=LOOKBACK_DAYS)).date()
        rows = rows.where((F.col("filed_at") >= F.lit(cutoff)) | ~F.col("symbol").isin(list(loaded)))
    _stage(rows, stg)

    with pg_connect() as conn, conn.cursor() as cur:
        changed = _merge_disclosure(cur, stg, market)
        cur.execute(f"DROP TABLE {stg}")
    print(f"disclosure market={market} changed={changed}")


def calendar(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    # 캘린더는 silver를 거치지 않는다. raw_upload --ref가 올린 기준표 중 가장 최근 dt의 것을 그대로 넣는다.
    # cols를 주지 않는다: 기준표가 HDFS에 없으면 0행으로 지나가지 않고 실패해야 한다
    stg = f"stg_calendar_{market}"
    _stage(_latest_csv(spark, f"{RAW}/ref/dt=*/calendar_{market}.csv").select("market", "date", "open_utc", "close_utc"), stg)

    with pg_connect() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO batch_calendar (market, date, open_utc, close_utc)
            SELECT market, date::date, open_utc::timestamptz, close_utc::timestamptz FROM {stg}
            ON CONFLICT (market, date) DO UPDATE
            SET open_utc = EXCLUDED.open_utc, close_utc = EXCLUDED.close_utc
            """
        )
        upserted = cur.rowcount
        cur.execute(f"DROP TABLE {stg}")
    print(f"calendar market={market} upserted={upserted}")


def vol_forecast(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    picked = gold_as_of(spark, "vol_forecast", market, as_of)
    if picked is None:
        # 설계 5.6: predict가 아직 안 돈 날에도 daily DAG의 다른 적재는 돌아야 한다
        print(f"vol_forecast market={market} skipped: no gold")
        return
    stg = f"stg_vol_forecast_{market}"
    df = spark.read.parquet(f"{GOLD}/vol_forecast/as_of={picked}/market={market}")
    staged = df.count()
    _stage(df, stg)
    with pg_connect() as conn, conn.cursor() as cur:
        # 명세서 2.5: 예측값은 차트에 쓰므로 오래된 as_of를 지우지 않는다. 같은 날을 다시 돌리면 새 값으로 바꾼다
        cur.execute(
            f"""
            INSERT INTO batch_vol_forecast (instrument_id, as_of, sigma_ann, method)
            SELECT i.id, s.as_of, s.sigma_ann, s.method
            FROM {stg} s
            JOIN batch_instrument i ON i.market = s.market AND i.symbol = s.symbol
            ON CONFLICT (instrument_id, as_of) DO UPDATE
            SET sigma_ann = EXCLUDED.sigma_ann, method = EXCLUDED.method
            """
        )
        upserted = cur.rowcount
        cur.execute(f"DROP TABLE {stg}")
    # batch_instrument에 없는 종목은 조인에서 조용히 빠지므로 그 수를 남긴다
    print(f"vol_forecast market={market} as_of={picked} staged={staged} upserted={upserted} unmatched={staged - upserted}")


RISK_SCORE_COLS = ["total", "grade", "s_vol", "s_drawdown", "s_liquidity", "s_financial", "s_event",
                   "new_listing", "insufficient", "suspended", "method"]
FUNDAMENTALS_COLS = ["per", "pbr", "per_sector_pct", "per_5y_pct", "pbr_sector_pct", "pbr_5y_pct",
                     "op_income_yoy", "ma200_gap", "ma200_days"]
RECOMMEND_SCORE_COLS = ["total", "s_trend", "s_momentum", "s_earnings", "s_value", "ema", "situations", "method"]
# 명세서 2.5: 30일보다 오래된 as_of는 지운다
AS_OF_KEEP_DAYS = 30
# 군집은 매월 첫 일요일에 직전 금요일 기준으로 돌아 기준일 간격이 28일이나 35일이다. 한 시장만 적재된 달에도
# 두 시장 공통 기준일(직전 달)이 남아야 Django가 맞출 수 있다(risk.groups, market.tree)
CLUSTER_KEEP_DAYS = 40


def _merge_as_of(cur, table: str, stg: str, cols: list[str], market: str, as_of: str,
                keep_days: int = AS_OF_KEEP_DAYS) -> tuple[int, int]:
    """stg에 쓴 한 시장·한 as_of 행을 (instrument_id, as_of) 유일한 batch 표에 병합한다. (넣거나 고친 행 수, 지운 행 수)

    Spark 없이 커서만으로 시험할 수 있게 SQL만 따로 둔다(tests/test_load_risk_score.py).
    """
    cur.execute(
        f"""
        INSERT INTO {table} (instrument_id, as_of, {", ".join(cols)})
        SELECT i.id, s.as_of, {", ".join(f"s.{c}" for c in cols)}
        FROM {stg} s JOIN batch_instrument i ON i.market = s.market AND i.symbol = s.symbol
        ON CONFLICT (instrument_id, as_of) DO UPDATE
        SET {", ".join(f"{c} = EXCLUDED.{c}" for c in cols)}
        """
    )
    upserted = cur.rowcount
    # 같은 as_of를 다시 넣을 때 그사이 gold에서 빠진 종목(유니버스 이탈)의 그날 행도 지운다
    cur.execute(
        f"""
        DELETE FROM {table} r USING batch_instrument i
        WHERE i.id = r.instrument_id AND i.market = %s
          AND (r.as_of < %s::date - %s
               OR (r.as_of = %s::date
                   AND NOT EXISTS (SELECT 1 FROM {stg} s WHERE s.market = i.market AND s.symbol = i.symbol)))
        """,
        [market, as_of, keep_days, as_of],
    )
    return upserted, cur.rowcount


def _load_as_of(spark: SparkSession, name: str, cols: list[str], market: str, as_of: str | None) -> None:
    """gold/{name}의 한 as_of를 batch_{name}에 병합한다(risk_score·fundamentals·recommend_score)."""
    as_of = gold_as_of(spark, name, market, as_of)
    if as_of is None:
        print(f"{name} market={market} skipped: no gold")
        return
    stg = f"stg_{name}_{market}"
    df = spark.read.parquet(f"{GOLD}/{name}/as_of={as_of}/market={market}")
    staged = df.count()
    _stage(df, stg)
    # upsert와 삭제를 한 트랜잭션에 둔다: 중간에 실패해도 그 시장의 행이 비지 않는다
    with pg_connect() as conn, conn.cursor() as cur:
        upserted, deleted = _merge_as_of(cur, f"batch_{name}", stg, cols, market, as_of)
        cur.execute(f"DROP TABLE {stg}")
    print(f"{name} market={market} as_of={as_of} staged={staged} upserted={upserted} "
          f"unmatched={staged - upserted} deleted={deleted}")


def risk_score(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    _load_as_of(spark, "risk_score", RISK_SCORE_COLS, market, as_of)


def fundamentals(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    _load_as_of(spark, "fundamentals", FUNDAMENTALS_COLS, market, as_of)


def recommend_score(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    _load_as_of(spark, "recommend_score", RECOMMEND_SCORE_COLS, market, as_of)


SENTIMENT_COLS = ["score", "score_5d", "s_momentum", "s_strength", "s_breadth", "s_volatility", "s_junk", "s_safe_haven",
                  "method"]


def _merge_sentiment(cur, stg: str, market: str) -> int:
    """stg 전체를 batch_market_sentiment에 (market, date)로 병합하고, 그 시장에서 stg에 없는 날짜는 지운다.

    커서만으로 시험할 수 있게 SQL만 따로 둔다.
    """
    cur.execute(
        f"""
        INSERT INTO batch_market_sentiment (market, date, {", ".join(SENTIMENT_COLS)})
        SELECT market, date, {", ".join(SENTIMENT_COLS)} FROM {stg}
        ON CONFLICT (market, date) DO UPDATE SET {", ".join(f"{c} = EXCLUDED.{c}" for c in SENTIMENT_COLS)}
        """
    )
    n = cur.rowcount
    # 매일 전 기간을 다시 계산하므로 원천이 늦어 gold에서 빠진 날짜(명세서 3.10)는 서비스에서도 뺀다.
    # stg가 비면 잘못 만든 gold일 수 있어 아무것도 지우지 않는다
    cur.execute(
        f"""
        DELETE FROM batch_market_sentiment t WHERE t.market = %s
          AND EXISTS (SELECT 1 FROM {stg})
          AND NOT EXISTS (SELECT 1 FROM {stg} s WHERE s.market = t.market AND s.date = t.date)
        """,
        [market],
    )
    return n


def market_sentiment(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    """gold/market_sentiment 전 기간을 batch_market_sentiment에 병합한다(명세서 3.10)."""
    path = f"{GOLD}/market_sentiment/market={market}"
    fs_path = spark._jvm.org.apache.hadoop.fs.Path(f"{path}/_SUCCESS")
    if not fs_path.getFileSystem(spark._jsc.hadoopConfiguration()).exists(fs_path):
        print(f"market_sentiment market={market} skipped: no gold")
        return
    stg = f"stg_market_sentiment_{market}"
    _stage(spark.read.parquet(path).select("market", "date", *SENTIMENT_COLS), stg)
    with pg_connect() as conn, conn.cursor() as cur:
        # fx_daily와 같이 시장당 수천 행이라 매번 전체를 병합한다. 거시 원천이 과거 값을 고쳐도 따라간다
        n = _merge_sentiment(cur, stg, market)
        cur.execute(f"DROP TABLE {stg}")
    print(f"market_sentiment market={market} upserted={n}")


CLUSTER_COLS = ["cluster_id", "cluster_name", "method", "role", "parent_id", "parent_name", "fit", "cap_krw"]
META_COLS = ["as_of", "node_id", "kind", "parent_id", "name", "hub", "cohesion", "lift", "size_kr", "size_us", "top", "links",
             "near"]


def orphan_candidates(clusters: DataFrame, cands: DataFrame) -> int:
    """후보 (cluster_id, symbol) 가운데 같은 as_of 군집의 hub·core 행에 없는 수.

    cluster_candidates.py가 다른 실행의 군집을 읽었으면 큐레이션이 옛 후보를 새 군집 ID로 읽게 되어 적재 전에 막는다.
    """
    core = clusters.where(F.col("role").isin("hub", "core")).select("cluster_id", "symbol")
    return cands.select("cluster_id", "symbol").join(core, ["cluster_id", "symbol"], "left_anti").count()


def _merge_meta(cur, stg: str, as_of: str) -> tuple[int, int]:
    """그 as_of의 트리 노드를 통째로 바꾼다(설계 5.5). 노드는 시장을 넘으므로 두 시장 적재가 같은 결과를 두 번 쓴다.
    (넣은 행 수, 지운 행 수)"""
    cur.execute("DELETE FROM batch_cluster_meta WHERE as_of = %s::date OR as_of < %s::date - %s",
                [as_of, as_of, CLUSTER_KEEP_DAYS])
    deleted = cur.rowcount
    cols = ", ".join(META_COLS)
    cur.execute(f"INSERT INTO batch_cluster_meta ({cols}) SELECT {cols} FROM {stg}")
    return cur.rowcount, deleted


def _merge_candidates(cur, stg: str, market: str, as_of: str) -> tuple[int, int]:
    """stg의 한 시장·한 as_of 후보로 batch_cluster_candidate를 바꾼다. (넣은 행 수, 지운 행 수)

    키가 (cluster_id, as_of, instrument)라 _merge_as_of의 (instrument_id, as_of) 병합을 쓸 수 없다.
    같은 as_of의 그 시장 행을 통째로 지우고 넣는다: 다시 돌려 순위가 바뀌면 옛 순위 행이 남지 않게.
    """
    cur.execute(
        """
        DELETE FROM batch_cluster_candidate c USING batch_instrument i
        WHERE i.id = c.instrument_id AND i.market = %s
          AND (c.as_of = %s::date OR c.as_of < %s::date - %s)
        """,
        [market, as_of, as_of, CLUSTER_KEEP_DAYS],
    )
    deleted = cur.rowcount
    cur.execute(
        f"""
        INSERT INTO batch_cluster_candidate (cluster_id, as_of, instrument_id, rank)
        SELECT s.cluster_id, s.as_of, i.id, s.rank
        FROM {stg} s JOIN batch_instrument i ON i.market = s.market AND i.symbol = s.symbol
        """
    )
    return cur.rowcount, deleted


def cluster(spark: SparkSession, market: str, full: bool, as_of: str | None) -> None:
    """gold/cluster와 같은 as_of의 gold/cluster_candidate를 한 트랜잭션에 넣는다(명세서 4.2)."""
    as_of = gold_as_of(spark, "cluster", market, as_of)
    if as_of is None:
        print(f"cluster market={market} skipped: no gold")
        return
    if gold_as_of(spark, "cluster_candidate", market, as_of) is None:
        # 짝이 없는 군집만 넣으면 큐레이션이 옛 후보를 새 군집 ID로 읽는다
        raise RuntimeError(f"gold/cluster_candidate as_of={as_of} market={market} 이 없다. cluster_candidates.py를 먼저 돌린다")
    stg, stg_cand, stg_meta = (f"stg_cluster_{market}", f"stg_cluster_candidate_{market}",
                               f"stg_cluster_meta_{market}")
    clusters = spark.read.parquet(f"{GOLD}/cluster/as_of={as_of}/market={market}")
    # fit·cap_krw·links·near(명세서 3.5·4.3) 전에 쓴 gold를 다시 적재해도 깨지지 않게 빈 값으로 넣는다
    for c in ("fit", "cap_krw"):
        if c not in clusters.columns:
            clusters = clusters.withColumn(c, F.lit(None).cast("double"))
    cands = spark.read.parquet(f"{GOLD}/cluster_candidate/as_of={as_of}/market={market}")
    meta_path = f"{GOLD}/cluster_meta/as_of={as_of}"
    jpath = spark._jvm.org.apache.hadoop.fs.Path(f"{meta_path}/_SUCCESS")
    if not jpath.getFileSystem(spark._jsc.hadoopConfiguration()).exists(jpath):
        # 트리 노드가 없으면 /clusters/tree가 503이고 상위 군집 이름이 비어 화면이 군집을 '기타'로 보인다
        raise RuntimeError(f"gold/cluster_meta as_of={as_of} 이 없다. cluster.py를 다시 돌린다")
    meta = spark.read.parquet(meta_path)
    for c in ("links", "near"):
        if c not in meta.columns:
            meta = meta.withColumn(c, F.lit(None).cast("string"))
    meta = meta.select(*META_COLS)
    orphans = orphan_candidates(clusters, cands)
    if orphans:
        raise RuntimeError(f"gold/cluster_candidate as_of={as_of} market={market} 에 군집 핵심 소속이 아닌 후보 {orphans}개")
    staged, staged_cand = clusters.count(), cands.count()
    _stage(clusters, stg)
    _stage(cands, stg_cand)
    _stage(meta, stg_meta)
    with pg_connect() as conn, conn.cursor() as cur:
        upserted, deleted = _merge_as_of(cur, "batch_cluster", stg, CLUSTER_COLS, market, as_of, CLUSTER_KEEP_DAYS)
        inserted, deleted_cand = _merge_candidates(cur, stg_cand, market, as_of)
        nodes = _merge_meta(cur, stg_meta, as_of)[0]
        cur.execute(f"DROP TABLE {stg}")
        cur.execute(f"DROP TABLE {stg_cand}")
        cur.execute(f"DROP TABLE {stg_meta}")
    print(f"cluster market={market} as_of={as_of} staged={staged} upserted={upserted} unmatched={staged - upserted} "
          f"deleted={deleted} candidates staged={staged_cand} inserted={inserted} deleted={deleted_cand} nodes={nodes}")


LOADERS: dict[str, Callable[[SparkSession, str, bool, str | None], None]] = {
    "instrument": instrument,
    "price_daily": price_daily,
    "fx_daily": fx_daily,
    "disclosure": disclosure,
    "calendar": calendar,
    "vol_forecast": vol_forecast,
    "risk_score": risk_score,
    "fundamentals": fundamentals,
    "recommend_score": recommend_score,
    "market_sentiment": market_sentiment,
    "cluster": cluster,
}
# 다른 표가 batch_instrument의 id를 외래키로 가지므로 instrument를 먼저 넣는다(설계 5.3)
LOAD_ORDER = ["instrument", "price_daily", "fx_daily", "disclosure", "calendar", "vol_forecast", "risk_score"]
# fundamentals는 DAG 곁가지(load_fundamentals)에서 --table로만 넣는다: 실패해도 본 적재를 막지 않게. recommend_score·market_sentiment도 같다
# cluster는 월 1회 monthly_cluster와 bootstrap 곁가지에서 --table cluster로만 넣는다(명세서 2.4)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--table", choices=list(LOADERS))
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--full", action="store_true", help="price_daily·disclosure를 증분이 아니라 silver 전체로 넣는다")
    p.add_argument("--as-of", help="gold 표(vol_forecast·risk_score·fundamentals·recommend_score·cluster)에서 넣을 날짜. 없으면 시장별 최신. "
                   "두 시장의 최신일은 보통 달라서 --market과 함께 쓴다(그날 gold가 없는 시장은 건너뛴다)")
    args = p.parse_args()

    spark = get_spark("load_service_db")
    for market in [args.market] if args.market else MARKETS:
        for table in [args.table] if args.table else LOAD_ORDER:
            LOADERS[table](spark, market, args.full, args.as_of)
    spark.stop()


if __name__ == "__main__":
    main()
