"""silver instrument·price_daily → Elasticsearch instrument 색인(명세서 2.7).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/index_es.py

두 시장 문서를 합쳐 1만 건 안팎이라 Spark 커넥터 없이 드라이버로 모아 파이썬 클라이언트로 넣는다.
새 색인을 만든 뒤 별칭을 옮기므로 검색은 색인하는 동안에도 이전 색인을 본다.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from elasticsearch import Elasticsearch, helpers
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

# 백엔드 검색 테스트도 같은 파일로 임시 색인을 만든다(infra/elasticsearch, 명세서 2.1)
MAPPING_PATH = Path(__file__).resolve().parents[2] / "infra" / "elasticsearch" / "instrument.json"

# 한글 음절 = 0xAC00 + (초성 × 21 + 중성) × 28 + 종성. 초성 하나가 21 × 28 = 588자를 차지한다
CHOSUNG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
# infra/elasticsearch/instrument.json의 strip_corp와 같은 패턴이다. 한쪽을 고치면 다른 쪽도 고친다
CORP_MARKERS = re.compile(r"\(주\)|㈜|주식회사")
# 새 색인 건수가 이전 색인의 이 비율보다 적으면 별칭을 옮기지 않는다
MIN_KEEP = 0.9
DOC_FIELDS = ["market", "symbol", "name", "currency", "exchange", "is_etf", "asset_class"]


def _is_syllable(c: str) -> bool:
    return "가" <= c <= "힣"


def chosung(text: str | None) -> str | None:
    # 국내 종목명은 DART 법인명이라 (주)·주식회사가 붙는다. 매핑의 strip_corp와 같은 표기를 빼야 초성 접두어가 맞는다
    text = CORP_MARKERS.sub(" ", text or "").strip()
    if not any(_is_syllable(c) for c in text):
        return None
    return "".join(CHOSUNG[(ord(c) - 0xAC00) // 588] if _is_syllable(c) else c for c in text)


def value_ranks(prices: DataFrame, as_of: str, days: int = 20) -> DataFrame:
    d = F.to_date(F.lit(as_of))
    # 1년 안에 거래량 있는 일봉이 없으면 evaluate가 '시세가 없는 종목'으로 거절하므로(명세서 4.3) 순위에서도 뺀다
    recent = prices.where((F.col("volume") > 0) & (F.col("date") <= d) & (F.col("date") > F.date_sub(d, 365)))
    last = Window.partitionBy("market", "symbol").orderBy(F.col("date").desc())
    avg = (
        recent.withColumn("n", F.row_number().over(last))
        .where(F.col("n") <= days)
        .groupBy("market", "symbol")
        .agg(F.avg("value").alias("avg_value"))
    )
    rank = Window.partitionBy("market").orderBy(F.col("avg_value").desc_nulls_last(), "symbol")
    return avg.select("market", "symbol", F.row_number().over(rank).alias("value_rank"))


def documents(instrument: DataFrame, prices: DataFrame, as_of: str) -> list[dict]:
    rows = instrument.join(value_ranks(prices, as_of), ["market", "symbol"]).select(*DOC_FIELDS, "value_rank").collect()
    # 별칭 하나에 두 시장이 들어가서 합계 0건 검사로는 못 잡는다. 한 시장만 비어도 그 시장 종목이 검색에서 사라진다
    if not rows:
        raise RuntimeError(f"as_of={as_of} 기준 시세가 있는 종목이 없다. silver instrument·price_daily를 확인한다")
    # DART 법인명 원문은 뒤에 공백이 붙어 온다. 검색 응답의 표시용 이름이 그대로 나가지 않게 다듬는다(MR !46 리뷰)
    return [{**r.asDict(), "name": r.name.strip() if r.name else r.name, "name_chosung": chosung(r.name)} for r in rows]


def publish(es: Elasticsearch, docs: list[dict], alias: str = "instrument", stamp: str | None = None) -> str:
    # 빈 색인으로 별칭을 옮기면 검색이 통째로 비므로 만들기 전에 멈춘다
    if not docs:
        raise ValueError("색인할 문서가 없다")
    if es.indices.exists(index=alias) and not es.indices.exists_alias(name=alias):
        raise RuntimeError(f"{alias}가 별칭이 아니라 색인이다. 지우고 다시 돌린다")
    # 상장 종목은 하루에 몇 개만 바뀐다. 크게 줄었으면 silver가 덜 쓰인 것이라 검색에서 종목이 사라지기 전에 멈춘다.
    # 새 색인을 만들기 전에 문서 수로 본다
    before = es.count(index=alias)["count"] if es.indices.exists_alias(name=alias) else 0
    if len(docs) < before * MIN_KEEP:
        raise RuntimeError(
            f"문서 {len(docs)}건이 이전 색인 {before}건보다 {1 - MIN_KEEP:.0%} 넘게 줄었다. silver를 확인하고, "
            f"의도한 감소(유니버스 규칙 변경 등)면 별칭 {alias}와 그 색인을 지운 뒤 다시 돌린다"
        )
    new = f"{alias}-{stamp or datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    es.indices.create(index=new, **json.loads(MAPPING_PATH.read_text(encoding="utf-8")))
    try:
        helpers.bulk(es, ({"_index": new, "_id": f"{d['market']}:{d['symbol']}", "_source": d} for d in docs))
        es.indices.refresh(index=new)
        # 같은 종목이 두 번 들어오면 _id가 겹쳐 건수가 줄어든다
        count = es.count(index=new)["count"]
        if count != len(docs):
            raise RuntimeError(f"{new}에 {count}건만 들어갔다(문서 {len(docs)}건)")
    except Exception:
        es.indices.delete(index=new)
        raise
    old = list(es.indices.get_alias(name=alias)) if es.indices.exists_alias(name=alias) else []
    # 제거와 추가를 한 요청에 넣어야 별칭이 비는 순간이 없다
    es.indices.update_aliases(actions=[*({"remove": {"index": o, "alias": alias}} for o in old),
                                       {"add": {"index": new, "alias": alias}}])
    # ES 8은 와일드카드 삭제를 막으므로(action.destructive_requires_name) 이름을 받아 하나씩 지운다.
    # 이전 색인과 실패한 실행이 남긴 색인이 함께 지워진다
    for name in es.indices.get(index=f"{alias}-*", allow_no_indices=True):
        if name != new:
            es.indices.delete(index=name)
    return new


def main() -> None:
    from common import SILVER, get_spark
    from features import market_as_of
    from silver import MARKETS

    spark = get_spark("index_es")
    docs = []
    # 별칭 하나에 두 시장이 들어가므로 한 시장만 돌리면 다른 시장 종목이 검색에서 사라진다. 항상 둘 다 읽는다
    for market in MARKETS:
        prices = spark.read.parquet(f"{SILVER}/price_daily/market={market}")
        as_of = market_as_of(prices)
        part = documents(spark.read.parquet(f"{SILVER}/instrument/market={market}"), prices, as_of)
        print(f"index_es market={market} as_of={as_of} docs={len(part)}")
        docs += part
    spark.stop()
    new = publish(Elasticsearch(os.environ["ELASTICSEARCH_URL"], request_timeout=30), docs)
    print(f"index_es index={new} docs={len(docs)}")


if __name__ == "__main__":
    main()
