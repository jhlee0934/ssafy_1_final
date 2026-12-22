"""Elasticsearch 색인(명세서 2.7).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/index_es.py   # instrument(silver)
    spark-submit /opt/project/pipelines/spark/index_es.py news [--hours 24]           # news(data/raw/*/news)
    spark-submit /opt/project/pipelines/spark/index_es.py disclosure [--full]         # disclosure(서비스 DB, 바뀐 것만)
    python index_es.py news_prune [--apply]   # 이미 넣은 news에서 종목명이 없는 기사를 센다(--apply면 지운다)

두 시장 문서를 합쳐 1만 건 안팎이라 Spark 커넥터 없이 드라이버로 모아 파이썬 클라이언트로 넣는다.
새 색인을 만든 뒤 별칭을 옮기므로 검색은 색인하는 동안에도 이전 색인을 본다.
"""
import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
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
NEWS_MAPPING = MAPPING_PATH.with_name("news.json")
COLLECT = Path(__file__).resolve().parents[1] / "collect"
DISCLOSURE_MAPPING = MAPPING_PATH.with_name("disclosure.json")
# 랭킹은 8일, 종목 뉴스는 최근 20건이면 되므로 30일 지난 기사는 지운다(계획서 Decisions)
NEWS_KEEP_DAYS = 30
DISCLOSURE_DAYS = 365
# 은행 구조화채권 투자설명서(424B2)·재판매(424B3)·자유서식 광고(FWP)는 1년치 공시의 3분의 2인데 위험과 관계가 없다.
# 희석성 공모로 세는 424B1·424B4·424B5(명세서 3.2)는 남긴다
NOISE_FORMS = {"424B2", "424B3", "FWP"}


def _is_syllable(c: str) -> bool:
    return "가" <= c <= "힣"


def chosung(text: str | None) -> str | None:
    # 법인명(legal_name)에는 (주)·주식회사가 붙는다. 매핑의 strip_corp와 같은 표기를 빼야 초성 접두어가 맞는다
    text = CORP_MARKERS.sub(" ", text or "").strip()
    if not any(_is_syllable(c) for c in text):
        return None
    return "".join(CHOSUNG[(ord(c) - 0xAC00) // 588] if _is_syllable(c) else c for c in text)


def chosungs(*names: str | None) -> list[str] | None:
    # 종목명(NAVER)에 한글이 없으면 'ㄴㅇㅂ'은 법인명에서만 나온다. 매핑은 그대로 두고 배열로 싣는다
    got = list(dict.fromkeys(c for c in map(chosung, names) if c))
    return got or None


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
    # 시장 파티션을 따로 읽어 legal_name이 없는 옛 silver(미국, 재생성 전 국내)가 섞인다
    if "legal_name" not in instrument.columns:
        instrument = instrument.withColumn("legal_name", F.lit(None).cast("string"))
    rows = (instrument.join(value_ranks(prices, as_of), ["market", "symbol"])
            .select(*DOC_FIELDS, "legal_name", "value_rank").collect())
    # 별칭 하나에 두 시장이 들어가서 합계 0건 검사로는 못 잡는다. 한 시장만 비어도 그 시장 종목이 검색에서 사라진다
    if not rows:
        raise RuntimeError(f"as_of={as_of} 기준 시세가 있는 종목이 없다. silver instrument·price_daily를 확인한다")
    # DART 원문은 뒤에 공백이 붙어 온다. 검색 응답의 표시용 이름이 그대로 나가지 않게 다듬는다(MR !46 리뷰)
    docs = []
    for r in rows:
        name, legal = (x.strip() if x else x for x in (r.name, r.legal_name))
        docs.append({**r.asDict(), "name": name, "legal_name": legal, "name_chosung": chosungs(name, legal)})
    return docs


def publish(es: Elasticsearch, docs: list[dict], alias: str = "instrument", stamp: str | None = None,
            mapping: Path = MAPPING_PATH, doc_key=lambda d: f"{d['market']}:{d['symbol']}",
            meta: dict | None = None) -> str:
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
    body = json.loads(mapping.read_text(encoding="utf-8"))
    if meta:
        body["mappings"]["_meta"] = meta
    es.indices.create(index=new, **body)
    try:
        helpers.bulk(es, ({"_index": new, "_id": doc_key(d), "_source": d} for d in docs))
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


def news_docs(paths: list[Path]) -> list[dict]:
    docs = []
    for p in paths:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            docs += list(csv.DictReader(f))
    return docs


def ensure_news_index(es: Elasticsearch, index: str = "news") -> None:
    mapping = json.loads(NEWS_MAPPING.read_text(encoding="utf-8"))
    if not es.indices.exists(index=index):
        es.indices.create(index=index, **mapping)
    else:
        # 매시 덮어쓰는 색인이라 다시 만들지 않는다. 매핑에 칸이 늘면(title_hit) 기존 색인에 더한다(strict라 없으면 거부)
        es.indices.put_mapping(index=index, properties=mapping["mappings"]["properties"])


def upsert_news(es: Elasticsearch, docs: list[dict], index: str = "news", keep_days: int = NEWS_KEEP_DAYS) -> int:
    # 매시 쌓이는 기사라 instrument처럼 통째로 바꾸지 않고 한 색인에 덮어쓴다
    ensure_news_index(es, index)
    # 한 기사가 두 종목 검색에 걸리면 종목마다 보여야 해서 _id에 종목을 넣는다(doc_id는 link의 SHA-1)
    ok, _ = helpers.bulk(es, ({"_index": index, "_id": f"{d['market']}:{d['symbol']}:{d['doc_id']}", "_source": d}
                              for d in docs), refresh=True)
    # 적재를 refresh해야 지울 대상(30일 지난 새 문서)이 보인다
    es.delete_by_query(index=index, query={"range": {"published_at": {"lt": f"now-{keep_days}d"}}}, refresh=True)
    return ok


# 색인 대상 조건. 문서를 고를 때와 건수를 맞춰 볼 때 같은 조건을 쓴다
DISCLOSURE_WHERE = "d.filed_at >= now() - make_interval(days => %s) AND COALESCE(d.form, '') <> ALL(%s)"


def disclosure_docs(conn, days: int = DISCLOSURE_DAYS, since: str | None = None) -> list[dict]:
    """since를 주면 그 시각부터 넣거나 바뀐 공시만."""
    changed, params = ("AND d.updated_at >= %s", [since]) if since else ("", [])
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT i.market, i.symbol, d.title, d.form, d.event_type, d.source_id, d.url, d.filed_at
            FROM batch_disclosure d JOIN batch_instrument i ON i.id = d.instrument_id
            WHERE {DISCLOSURE_WHERE} {changed}""", (days, sorted(NOISE_FORMS), *params))
        cols = [c.name for c in cur.description]
        return [{**dict(zip(cols, r)), "filed_at": r[-1].isoformat()} for r in cur.fetchall()]


def recent_news_files(raw: Path, hours: int, since: float = 0.0) -> list[Path]:
    cutoff = time.time() - hours * 3600
    return sorted(p for p in raw.glob("*/news/*.csv.gz")
                  if p.stat().st_mtime >= cutoff and p.stat().st_mtime > since)


def main_news(hours: int) -> None:
    raw = Path(__file__).resolve().parents[2] / "data" / "raw"
    # 마지막으로 색인한 파일의 수정 시각. 시간 창만으로 고르면 01시 전체 회차 파일(약 29만 행)을 뒤 회차들이 다시 넣는다
    mark = raw / "_news_indexed.json"
    since = json.loads(mark.read_text())["mtime"] if mark.exists() else 0.0
    files = recent_news_files(raw, hours, since)
    # 고를 때의 시각을 남긴다. 색인 중 같은 이름으로 덮어쓴 파일이 있어도 다음 회차가 다시 넣게
    newest = max((p.stat().st_mtime for p in files), default=since)
    es = Elasticsearch(os.environ["ELASTICSEARCH_URL"], request_timeout=30)
    names = instrument_names()
    docs = news_docs(files)
    # 색인은 문서를 통째로 바꾸므로 title_hit를 색인할 때 함께 넣는다. 뒤에 채우면 다시 받은 기사(01시 회차는 거의 전부)의
    # 칸이 지워져, 채우기 전까지 브리핑에서 빠지고 매일 29만 건을 다시 갱신한다
    hit = _title_hit_rule(names)
    for d in docs:
        d["title_hit"] = hit(d["market"], d["symbol"], d.get("title"))
    n = upsert_news(es, docs) if files else 0
    # 이 칸이 생기기 전에 넣은 기사를 첫 회차에 한 번 채운다. 그 뒤로는 0건이다
    marked = mark_title_hit(es, names)
    # 색인이 끝난 뒤에만 옮겨, 실패한 회차의 파일은 다음 회차가 넣는다. 쓰다 죽어 깨진 마크가 남지 않게 바꿔치기한다
    if files:
        tmp = mark.with_name(mark.name + ".tmp")
        tmp.write_text(json.dumps({"mtime": newest}))
        os.replace(tmp, mark)
    print(f"index_es news files={len(files)} docs={n} title_hit={marked}")


def _title_hit_rule(names: dict[tuple[str, str], str]):
    """(market, symbol, title) → 제목에 그 종목 이름이 있는지. 시장 브리핑(명세서 4.3)은 True인 기사만 쓴다.
    수집은 설명까지 보고 받으므로(명세서 2.2) 설명에 엔비디아가 한 번 나온 국내 기사도 미국 종목 기사로 들어온다."""
    import sys

    # 거르기 규칙을 수집과 한 곳에 두려고 pipelines/collect/news_match.py를 그대로 쓴다
    sys.path.append(str(COLLECT))
    from news_match import load_alias, match_terms, relevant

    # 이름 표가 비면 모든 기사가 False로 박히고, 표시된 기사는 다시 보지 않아 브리핑에서 영영 빠진다
    if not names:
        raise RuntimeError("batch_instrument 이름 표가 비어 title_hit를 채우지 않는다")
    aliases, terms = load_alias(), {}

    def hit(market: str, symbol: str, title: str) -> bool:
        key = (market, symbol)
        if key not in terms:
            # 이름을 모르는 종목은 별칭이 없으면 비교할 이름이 없어 False다(브리핑에서 빠질 뿐이다)
            terms[key] = match_terms(market, names.get(key), aliases.get(key))
        return relevant({"title": title or "", "description": ""}, terms[key])
    return hit


def mark_title_hit(es: Elasticsearch, names: dict[tuple[str, str], str], index: str = "news") -> int:
    """title_hit가 없는 옛 기사(칸이 생기기 전에 넣은 것)를 채운다. 새 기사는 main_news가 색인할 때 넣는다."""
    # 새 파일이 없는 회차는 upsert_news를 거치지 않으므로 여기서도 칸을 더한다
    ensure_news_index(es, index)
    hit = _title_hit_rule(names)

    def ops():
        for h in helpers.scan(es, index=index, _source=["market", "symbol", "title"],
                              query={"query": {"bool": {"must_not": {"exists": {"field": "title_hit"}}}}}):
            s = h["_source"]
            yield {"_op_type": "update", "_index": index, "_id": h["_id"],
                   "doc": {"title_hit": hit(s["market"], s["symbol"], s.get("title"))}}
    n, _ = helpers.bulk(es, ops(), refresh=True)
    return n


def prune_news(es: Elasticsearch, names: dict[tuple[str, str], str], index: str = "news", apply: bool = False) -> dict:
    """수집이 거르기 전(명세서 2.2)에 들어간 기사에 같은 규칙을 한 번 적용한다. 이름을 모르는 종목은 건드리지 않는다."""
    from news_match import load_alias, match_terms, relevant

    aliases, terms, drop = load_alias(), {}, []
    for h in helpers.scan(es, index=index, query={"query": {"match_all": {}}},
                          _source=["market", "symbol", "title", "description"]):
        s = h["_source"]
        key = (s["market"], s["symbol"])
        if key not in names:
            continue
        if key not in terms:
            terms[key] = match_terms(key[0], names[key], aliases.get(key))
        if not relevant({"title": s.get("title") or "", "description": s.get("description") or ""}, terms[key]):
            drop.append(h["_id"])
    if apply and drop:
        helpers.bulk(es, ({"_op_type": "delete", "_index": index, "_id": i} for i in drop), refresh=True)
    return {"checked_symbols": len(terms), "irrelevant": len(drop), "deleted": len(drop) if apply else 0}


def instrument_names() -> dict[tuple[str, str], str]:
    import sys

    from common import pg_connect

    # prune_news가 pipelines/collect/news_match.py를 쓴다
    sys.path.append(str(COLLECT))
    from news_match import kr_legal_names

    conn = pg_connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT market, symbol, name FROM batch_instrument")
            names = {(m, s): n for m, s, n in cur.fetchall()}
    finally:
        conn.close()
    # DB 이름은 종목명(JYP Ent.)이라 기사 표기와 맞지 않는 종목이 있다. 수집과 같게 국내 주식은 법인명으로 맞춘다(명세서 2.2)
    raw = Path(__file__).resolve().parents[2] / "data" / "raw"
    legal = kr_legal_names(raw / "kr" / "kis_daily" / "_universe.csv")
    names.update({k: v for k, v in legal.items() if k in names})
    return names


def main_news_prune(apply: bool) -> None:
    es = Elasticsearch(os.environ["ELASTICSEARCH_URL"], request_timeout=60)
    print(f"index_es news_prune {prune_news(es, instrument_names(), apply=apply)}")


def _disclosure_key(d: dict) -> str:
    return f"{d['market']}:{d['symbol']}:{d['source_id']}"


def _disclosure_rules() -> str:
    # 매핑이나 고르는 조건이 바뀌면 이미 넣은 문서도 다시 만들어야 한다. 이 값이 색인의 것과 다르면 전체를 새로 만든다
    rules = [DISCLOSURE_MAPPING.read_text(encoding="utf-8"), sorted(NOISE_FORMS), DISCLOSURE_DAYS]
    return hashlib.sha1(json.dumps(rules).encode()).hexdigest()


def disclosure_since(es: Elasticsearch, alias: str = "disclosure") -> str | None:
    """이 시각부터 바뀐 공시만 넣으면 된다. None이면 전체를 새로 만든다."""
    if not es.indices.exists_alias(name=alias):
        return None
    meta = next(iter(es.indices.get_mapping(index=alias).values()))["mappings"].get("_meta", {})
    return meta.get("db_since") if meta.get("rules") == _disclosure_rules() else None


def index_disclosure(es: Elasticsearch, conn, full: bool = False, alias: str = "disclosure") -> dict:
    since = None if full else disclosure_since(es, alias)
    with conn.cursor() as cur:
        # updated_at은 적재 트랜잭션이 시작한 시각이라, 지금 아직 커밋하지 않은 적재는 지금보다 앞선 시각으로 나중에 나타난다.
        # 그래서 다음 회차의 시작점은 now()가 아니라 열려 있는 가장 오래된 트랜잭션(이 연결도 들어간다)의 시작 시각이다.
        # 문서보다 먼저 읽어야 그사이 커밋된 행이 빠지지 않는다
        cur.execute("SELECT min(xact_start) FROM pg_stat_activity WHERE datname = current_database()")
        meta = {"db_since": cur.fetchone()[0].isoformat(), "rules": _disclosure_rules()}
        docs = disclosure_docs(conn, since=since)
        cur.execute(f"SELECT count(*) FROM batch_disclosure d WHERE {DISCLOSURE_WHERE}",
                    (DISCLOSURE_DAYS, sorted(NOISE_FORMS)))
        db = cur.fetchone()[0]
    # 색인하는 동안 트랜잭션을 열어 두지 않는다
    conn.rollback()
    if since is None:
        publish(es, docs, alias, mapping=DISCLOSURE_MAPPING, doc_key=_disclosure_key, meta=meta)
    else:
        helpers.bulk(es, ({"_index": alias, "_id": _disclosure_key(d), "_source": d} for d in docs), refresh=True)
        # 전체를 새로 만들 때는 저절로 빠지던 1년 지난 공시를 여기서 지운다
        es.delete_by_query(index=alias, query={"range": {"filed_at": {"lt": f"now-{DISCLOSURE_DAYS}d"}}}, refresh=True)
        # 색인이 끝난 뒤에만 옮겨, 실패한 회차의 변경분은 다음 회차가 넣는다
        es.indices.put_mapping(index=alias, meta=meta)
    count = es.count(index=alias)["count"]
    if since and count != db:
        # DB에 없는 공시가 색인에 남았다: es_sink는 우리 종목이 아닌 회사의 공시도 넣는데 DB에는 실리지 않는다.
        # 전체 재생성이 10초 안팎이라 어긋난 문서를 하나씩 찾지 않고 새로 만든다
        print(f"index_es disclosure 건수가 달라(DB {db}, 색인 {count}) 전체를 새로 만든다")
        return index_disclosure(es, conn, True, alias)
    return {"mode": "full" if since is None else "changed", "docs": len(docs), "db": db, "es": count}


def main_disclosure(full: bool) -> None:
    from common import pg_connect

    es = Elasticsearch(os.environ["ELASTICSEARCH_URL"], request_timeout=60)
    conn = pg_connect()
    try:
        r = index_disclosure(es, conn, full)
    finally:
        conn.close()
    print("index_es disclosure " + " ".join(f"{k}={v}" for k, v in r.items()))
    if r["db"] != r["es"]:
        # 새로 만드는 사이 es_sink가 넣은 공시일 수 있어(명세서 2.7) 실패로 보지 않는다. 다음 회차가 다시 맞춘다
        print(f"경고: 공시 건수가 다르다(DB {r['db']}, 색인 {r['es']})")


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
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", default="instrument", choices=["instrument", "news", "news_prune", "disclosure"])
    # 이미 넣은 파일은 _news_indexed.json으로 거르므로 이 창은 색인이 오래 멈췄다 돌아올 때 메울 범위의 상한이다.
    # 하루 넘게 멈췄다면 --hours를 늘려 손으로 한 번 돌린다
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--apply", action="store_true", help="news_prune에서 실제로 지운다. 없으면 세기만 한다")
    parser.add_argument("--full", action="store_true", help="disclosure를 변경분이 아니라 전체로 새로 만든다")
    args = parser.parse_args()
    if args.target == "news":
        main_news(args.hours)
    elif args.target == "news_prune":
        main_news_prune(args.apply)
    elif args.target == "disclosure":
        main_disclosure(args.full)
    else:
        main()
