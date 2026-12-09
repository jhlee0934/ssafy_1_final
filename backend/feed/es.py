"""news·disclosure 색인 질의(명세서 2.7, 4.4). 색인은 pipelines/spark/index_es.py가 만든다."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from functools import lru_cache

from django.conf import settings
from elasticsearch import ApiError, ConnectionError, ConnectionTimeout, Elasticsearch, NotFoundError

NEWS = "news"
DISCLOSURE = "disclosure"
NEWS_LIMIT = 20
# 명세서 4.4: 최근 24시간 5건 이상, 상위 10개
MIN_24H = 5
TOP = 10
UNAVAILABLE = "뉴스 검색 서버에 연결할 수 없습니다."
KST = ZoneInfo("Asia/Seoul")
# hourly_news의 01시 전체 회차. 색인까지 끝나기를 기다려 02시부터 그날 회차를 쓴다
FULL_RUN_HOUR = 1
FULL_RUN_READY = timedelta(hours=1)


class FeedUnavailable(Exception):
    """메시지가 그대로 503 응답의 detail이 된다."""


@lru_cache
def _client(url: str) -> Elasticsearch:
    # 화면 요청 안에서 부르므로 오래 기다리지 않고 바로 503을 준다
    return Elasticsearch(url, request_timeout=3, max_retries=0, retry_on_timeout=False)


def search(index: str, body: dict) -> dict:
    try:
        return _client(settings.ELASTICSEARCH_URL).search(index=index, **body)
    except NotFoundError as e:
        raise FeedUnavailable("뉴스 색인이 아직 없습니다.") from e
    except (ConnectionError, ConnectionTimeout) as e:
        raise FeedUnavailable(UNAVAILABLE) from e
    except ApiError as e:
        # 샤드 복구 전(503)·요청 밀림(429)은 서버 상태다. 다른 4xx는 질의 버그라 그대로 올린다
        if e.meta.status >= 500 or e.meta.status == 429:
            raise FeedUnavailable(UNAVAILABLE) from e
        raise


def news_row(src: dict) -> dict:
    # 원문 링크가 비어 오는 기사가 있다(네이버 자체 기사). 그때는 네이버 링크로 연다
    return {"title": src["title"], "description": src["description"], "url": src.get("originallink") or src["link"],
            "published_at": src["published_at"], "doc_id": src["doc_id"]}


def instrument_news(market: str, symbol: str, limit: int = NEWS_LIMIT, index: str = NEWS) -> list[dict]:
    res = search(index, {"query": {"bool": {"filter": [{"term": {"market": market}}, {"term": {"symbol": symbol}}]}},
                         "sort": [{"published_at": "desc"}], "size": limit})
    return [news_row(h["_source"]) for h in res["hits"]["hits"]]


def rank_attention(counts: list[tuple[str, str, int, int]]) -> list[dict]:
    """(market, symbol, 최근 24시간 건수, 그 전 7일 건수) → 명세서 4.4 관심도 상위 10."""
    rows = []
    for market, symbol, c24, prev in counts:
        if c24 < MIN_24H:
            continue
        # 직전 7일이 0건이면 0으로 나누지 않게 주 1건으로 본다(계획서 Decisions)
        ratio = c24 / max(prev / 7, 1 / 7)
        rows.append({"market": market, "symbol": symbol, "count_24h": c24, "ratio": round(ratio, 2)})
    rows.sort(key=lambda r: (-r["ratio"], r["market"], r["symbol"]))
    return rows[:TOP]


def anchor(now: datetime) -> datetime:
    """직전 01시(KST) 전체 회차 시각. 보유·관심 종목 밖은 하루 한 번만 받아서, 창 끝을 지금으로 두면
    그 종목들의 24시간 건수가 하루 동안 줄어 랭킹이 보유·관심 종목으로 치우친다."""
    t = (now - FULL_RUN_READY).astimezone(KST)
    run = t.replace(hour=FULL_RUN_HOUR, minute=0, second=0, microsecond=0)
    return run if run <= t else run - timedelta(days=1)


def attention(index: str = NEWS, now: datetime | None = None) -> list[dict]:
    now = now or anchor(datetime.now(timezone.utc))
    day_ago = (now - timedelta(days=1)).isoformat()
    res = search(index, {
        "size": 0,
        "query": {"range": {"published_at": {"gte": (now - timedelta(days=8)).isoformat(), "lte": now.isoformat()}}},
        "aggs": {"by": {"multi_terms": {"terms": [{"field": "market"}, {"field": "symbol"}], "size": 20000},
                        "aggs": {"recent": {"filter": {"range": {"published_at": {"gte": day_ago}}}}}}},
    })
    counts = [(b["key"][0], b["key"][1], b["recent"]["doc_count"], b["doc_count"] - b["recent"]["doc_count"])
              for b in res["aggregations"]["by"]["buckets"]]
    return rank_attention(counts)


FEED_SIZE = 30
# 피드 30건 중 한 종목이 차지할 수 있는 최대 건수(명세서 4.4). 감쇠 척도(3일)로는 같은 날 기사끼리 점수가
# 거의 같아, 자르지 않으면 비중이 가장 큰 종목의 새 기사가 피드를 다 채운다
PER_SYMBOL = 5
# 명세서 4.4: 뉴스는 3일, 공시는 7일에 점수가 절반이 된다
DECAY = {"news": ("published_at", "3d"), "disclosure": ("filed_at", "7d")}


def _feed_body(kind: str, weights: dict[str, float], size: int, per_symbol: int) -> dict:
    field, scale = DECAY[kind]

    def match(k: str) -> dict:
        market, symbol = k.split(":", 1)
        return {"bool": {"filter": [{"term": {"market": market}}, {"term": {"symbol": symbol}}]}}

    return {
        "size": size,
        # 점수 상위 N건을 받은 뒤 자르면 큰 종목만 남는다. 종목마다 상위 per_symbol건을 받는다(시장이 달라도 티커가
        # 겹치는 일은 드물고, 겹치면 그 둘이 한 묶음으로 잘릴 뿐이다)
        "collapse": {"field": "symbol", "inner_hits": {"name": "top", "size": per_symbol}},
        "query": {"function_score": {
            "query": {"bool": {"should": [match(k) for k in weights], "minimum_should_match": 1}},
            # 한 문서는 종목 필터 하나와 감쇠 하나에만 걸린다. 곱하면 비중 × 최신도가 된다
            "functions": [{"filter": match(k), "weight": w} for k, w in weights.items()]
                         + [{"gauss": {field: {"origin": "now", "scale": scale, "decay": 0.5}}}],
            "score_mode": "multiply", "boost_mode": "replace",
        }},
    }


def _top_hits(index: str, body: dict) -> list[dict]:
    return [h for g in search(index, body)["hits"]["hits"] for h in g["inner_hits"]["top"]["hits"]["hits"]]


def feed(weights: dict[str, float], size: int = FEED_SIZE, news_index: str = NEWS,
         disclosure_index: str = DISCLOSURE, per_symbol: int = PER_SYMBOL) -> list[dict]:
    # 두 색인의 날짜 필드가 달라 따로 찾는다. 점수식이 같아 합쳐 정렬해도 비교할 수 있다
    items = []
    for h in _top_hits(news_index, _feed_body("news", weights, size, per_symbol)):
        s = h["_source"]
        items.append({"type": "news", "market": s["market"], "symbol": s["symbol"], **news_row(s), "score": h["_score"]})
    for h in _top_hits(disclosure_index, _feed_body("disclosure", weights, size, per_symbol)):
        s = h["_source"]
        items.append({"type": "disclosure", "market": s["market"], "symbol": s["symbol"], "title": s["title"],
                      "description": "", "url": s.get("url"), "published_at": s["filed_at"],
                      "doc_id": s["source_id"], "score": h["_score"]})
    items.sort(key=lambda i: -i["score"])
    return items
