"""news·disclosure 색인 질의(명세서 2.7, 4.4). 색인은 pipelines/spark/index_es.py가 만든다."""
import re
from bisect import bisect_right
from collections import Counter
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


def _guard(call):
    try:
        return call(_client(settings.ELASTICSEARCH_URL))
    except NotFoundError as e:
        raise FeedUnavailable("뉴스 색인이 아직 없습니다.") from e
    except (ConnectionError, ConnectionTimeout) as e:
        raise FeedUnavailable(UNAVAILABLE) from e
    except ApiError as e:
        # 샤드 복구 전(503)·요청 밀림(429)은 서버 상태다. 다른 4xx는 질의 버그라 그대로 올린다
        if e.meta.status >= 500 or e.meta.status == 429:
            raise FeedUnavailable(UNAVAILABLE) from e
        raise


def search(index: str, body: dict) -> dict:
    return _guard(lambda c: c.search(index=index, **body))


def news_row(src: dict) -> dict:
    # 원문 링크가 비어 오는 기사가 있다(네이버 자체 기사). 그때는 네이버 링크로 연다
    return {"title": src["title"], "description": src.get("description"), "url": src.get("originallink") or src["link"],
            "published_at": src["published_at"], "doc_id": src["doc_id"]}


def instrument_news(market: str, symbol: str, limit: int = NEWS_LIMIT, index: str = NEWS) -> list[dict]:
    res = search(index, {"query": {"bool": {"filter": [{"term": {"market": market}}, {"term": {"symbol": symbol}}]}},
                         "sort": [{"published_at": "desc"}], "size": limit})
    return [news_row(h["_source"]) for h in res["hits"]["hits"]]


def ratio_of(c24: int, prev: int) -> float:
    """최근 24시간 건수 ÷ 직전 7일 하루 평균. 관심도 랭킹과 종목·피드 요약이 같은 배수를 쓴다."""
    # 직전 7일이 0건이면 0으로 나누지 않게 주 1건으로 본다(계획서 Decisions)
    return round(c24 / max(prev / 7, 1 / 7), 2)


def rank_attention(counts: list[tuple[str, str, int, int]]) -> list[dict]:
    """(market, symbol, 최근 24시간 건수, 그 전 7일 건수) → 명세서 4.4 관심도 상위 10."""
    rows = []
    for market, symbol, c24, prev in counts:
        if c24 < MIN_24H:
            continue
        rows.append({"market": market, "symbol": symbol, "count_24h": c24, "ratio": ratio_of(c24, prev)})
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


def _window_aggs(now: datetime) -> dict:
    # 8일 창 안에서 최근 24시간과 그 앞 7일을 나눈다(attention과 같은 창)
    return {"recent": {"filter": {"range": {"published_at": {"gte": (now - timedelta(days=1)).isoformat()}}}},
            "week": {"filter": {"range": {"published_at": {"gte": (now - timedelta(days=7)).isoformat()}}}}}


def _window_query(now: datetime, extra: list[dict]) -> dict:
    return {"bool": {"filter": [*extra, {"range": {"published_at": {
        "gte": (now - timedelta(days=8)).isoformat(), "lte": now.isoformat()}}}]}}


# 요약의 배수는 직전 7일에 기사가 이만큼은 있어야 낸다. 수집을 막 시작한 종목은 직전 7일이 0에 가까워
# 배수가 수백 배로 튄다(12/15 NVDA 1050배: JMC-83로 검색어가 바뀐 뒤 쌓이기 시작함)
MIN_PREV = 7


def news_digest(market: str, symbol: str, now: datetime, index: str = NEWS) -> dict:
    """명세서 4.3 digest의 뉴스 칸. 창 끝(now)은 관심도와 같은 직전 01시 회차라 배수가 랭킹과 맞는다."""
    pair = [{"term": {"market": market}}, {"term": {"symbol": symbol}}]
    # 8일 건수를 hits.total로 받으므로 10,000건 상한에 잘리지 않게 센다
    res = search(index, {"size": 0, "track_total_hits": True, "query": _window_query(now, pair),
                         "aggs": _window_aggs(now)})
    # 가장 최근 기사는 창 밖(8일 전)일 수도 있고, 창 끝 뒤 매시 회차로 들어온 기사일 수도 있어 따로 찾는다
    last = search(index, {"size": 1, "_source": ["published_at"], "sort": [{"published_at": "desc"}],
                          "query": {"bool": {"filter": pair}}})["hits"]["hits"]
    c8 = res["hits"]["total"]["value"]
    c24, c7 = res["aggregations"]["recent"]["doc_count"], res["aggregations"]["week"]["doc_count"]
    return {"count_24h": c24, "count_7d": c7, "ratio": ratio_of(c24, c8 - c24) if c24 >= MIN_24H and c8 - c24 >= MIN_PREV else None,
            "latest_at": last[0]["_source"]["published_at"] if last else None}


# 명세서 4.3 digest의 stories: 최근 24시간 제목을 비슷한 것끼리 묶어 기사가 많은 이야기를 대표 제목으로 보인다.
# 낱말 빈도(ES significant_text)는 조사·숫자와 '매도' 같은 말이 튀어나와 뜻을 읽을 수 없어 제목 묶기를 골랐다(2026-12-15)
STORY_POOL = 300
STORY_TOP = 3
STORY_MIN = 2
# 묶는 기준: 겹친 낱말 수 ÷ 짧은 제목의 낱말 수. 자카드(합집합 기준)는 같은 사건의 긴 제목·짧은 제목을 다른 이야기로 갈랐다
STORY_OVERLAP = 0.5
STORY_SHARED = 2
# 종목 하나의 제목 30% 넘게 나오는 낱말(그 종목 이름 등)은 어느 제목에나 있어 묶는 근거로 쓰지 않는다.
# 종목마다 따로 센다: 피드처럼 종목 다섯이 섞이면 각 이름은 전체의 20%쯤이라 전체로 세면 걸러지지 않는다.
# 기사가 몇 건뿐이면 같은 이야기의 낱말이 30%를 넘으므로 5번 넘게 나온 낱말만 본다
STORY_COMMON = 0.3
STORY_COMMON_MIN = 5
_WORD = re.compile(r"[가-힣A-Za-z0-9]{2,}")


def group_titles(rows: list[dict]) -> list[dict]:
    """최신순 기사(market·symbol 포함) → 이야기 묶음 [{title, url, doc_id, market, symbol, count, symbols}] 기사 많은 순
    STORY_TOP개. 대표는 묶음의 가장 최근 기사(market·symbol은 그 기사의 종목), count는 서로 다른 기사 수,
    symbols는 묶음에 든 종목(기사 많은 순)이다."""
    return [{k: v for k, v in g.items() if k != "members"} for g in story_groups(rows)]


def story_groups(rows: list[dict], top: int = STORY_TOP) -> list[dict]:
    """group_titles와 같고 묶음에 든 기사 doc_id 집합(members)을 더 준다. 뉴스 요약이 묶인 기사를
    '최근 기사'로 다시 보내지 않으려고 쓴다(응답에는 내보내지 않는다)."""
    # 한 기사가 두 종목 검색에 걸리면 종목마다 따로 색인된다(index_es.py). 기사 하나로 모으고 종목은 모두 남긴다
    docs = {}
    for r in rows:
        docs.setdefault(r["doc_id"], {"row": r, "keys": []})["keys"].append((r["market"], r["symbol"]))
    words = {d: set(_WORD.findall(x["row"]["title"])) for d, x in docs.items()}
    per = Counter(k for x in docs.values() for k in x["keys"])
    df = Counter((k, w) for d, x in docs.items() for k in x["keys"] for w in words[d])
    common = {(k, w) for (k, w), c in df.items() if c > max(per[k] * STORY_COMMON, STORY_COMMON_MIN)}
    groups = []
    for d, x in docs.items():
        ws = {w for w in words[d] if not any((k, w) in common for k in x["keys"])}
        if len(ws) < STORY_SHARED:
            continue
        for g in groups:
            shared = len(ws & g["words"])
            if shared >= STORY_SHARED and shared / min(len(ws), len(g["words"])) >= STORY_OVERLAP:
                g["count"] += 1
                g["keys"].update(x["keys"])
                g["members"].add(d)
                break
        else:
            groups.append({"row": x["row"], "words": ws, "count": 1, "keys": Counter(x["keys"]), "members": {d}})
    # 같은 수면 먼저 생긴(더 최근 기사로 시작한) 묶음이 앞이다
    chosen = sorted((g for g in groups if g["count"] >= STORY_MIN), key=lambda g: -g["count"])[:top]
    return [{"title": g["row"]["title"], "url": g["row"]["url"], "doc_id": g["row"]["doc_id"],
             "market": g["row"]["market"], "symbol": g["row"]["symbol"], "count": g["count"],
             "symbols": [{"market": m, "symbol": sym} for (m, sym), _ in g["keys"].most_common()],
             "members": g["members"]} for g in chosen]


# 묶기에 쓰는 칸만 받는다(피드는 1000건이라 본문 요약까지 받으면 응답이 커진다)
_STORY_SOURCE = ["title", "link", "originallink", "published_at", "doc_id", "market", "symbol"]


def _rows(which: dict, now: datetime, pool: int, index: str, source: list[str]) -> list[dict]:
    """지금부터 24시간 기사 행(최신순, market·symbol 포함)."""
    res = search(index, {"size": pool, "_source": source, "sort": [{"published_at": "desc"}], "query": {"bool": {
        "filter": [which, {"range": {"published_at": {"gte": (now - timedelta(hours=24)).isoformat(), "lte": now.isoformat()}}}]}}})
    return [{**news_row(h["_source"]), "market": h["_source"]["market"], "symbol": h["_source"]["symbol"]}
            for h in res["hits"]["hits"]]


def _stories(which: dict, now: datetime, pool: int, index: str) -> list[dict]:
    return group_titles(_rows(which, now, pool, index, _STORY_SOURCE))


def recent_rows(market: str, symbol: str, now: datetime, pool: int = STORY_POOL, index: str = NEWS) -> list[dict]:
    """뉴스 요약의 입력. top_stories와 같은 창·건수이고, 요약에 쓰도록 설명까지 받는다."""
    return _rows({"bool": {"filter": [{"term": {"market": market}}, {"term": {"symbol": symbol}}]}}, now, pool, index,
                 _STORY_SOURCE + ["description"])


# 시장 전체 하루 기사. 01시 전체 회차는 종목마다 최근 기사를 받아, 최신순으로 자르면 일부 시간대만 남지 않게 넉넉히 읽는다
BRIEFING_POOL = 3000


def market_rows(market: str, end: datetime, pool: int = BRIEFING_POOL, index: str = NEWS) -> list[dict]:
    """시장 브리핑의 입력: end까지 24시간 그 시장 기사 행(제목만, 최신순)."""
    # 제목에 종목 이름이 있는 기사만 쓴다(index_es.mark_title_hit). 설명에만 이름이 스친 기사를 넣으면 미국 칸에
    # 구광모 신년사·쿠팡 할인 같은 국내 소식이 올라왔다
    return _rows({"bool": {"filter": [{"term": {"market": market}}, {"term": {"title_hit": True}}]}}, end, pool, index,
                 _STORY_SOURCE)


def topic_rows(pairs: list[tuple[str, str]], end: datetime, index: str = NEWS) -> list[dict]:
    """내 종목 토픽 낱말의 입력: end까지 24시간 그 종목들 기사 행(제목만, 최신순)."""
    if not pairs:
        return []
    # market_rows와 같은 까닭으로 제목에 종목 이름이 있는 기사만 쓴다(본문에만 이름이 스친 카드 제휴 기사의 낱말이 섞였다)
    return _rows({"bool": {"filter": [_pairs_query(pairs), {"term": {"title_hit": True}}]}}, end, FEED_STORY_POOL, index,
                 _STORY_SOURCE)


ANALYZE_BATCH = 200


def title_tokens(texts: list[str]) -> list[list[tuple[int, int, str]]]:
    """제목마다 nori 토큰 [(시작, 끝, 품사)]. 위치는 그 제목 안의 UTF-16 단위다(명세서 4.4 토픽 낱말)."""
    out = [[] for _ in texts]
    for i in range(0, len(texts), ANALYZE_BATCH):
        chunk = texts[i:i + ANALYZE_BATCH]
        # _analyze는 배열을 한 글로 이어 붙여(사이 1칸) 위치를 준다. 제목마다 부르지 않고 시작 위치로 제목을 되찾는다
        starts, pos = [], 0
        for t in chunk:
            starts.append(pos)
            pos += len(t.encode("utf-16-le")) // 2 + 1
        # 색인 분석기(ko, decompound mixed)는 복합어를 쪼갠 토큰을 겹쳐 내므로 쓰지 않고, 쪼개지 않는 토크나이저를 따로 준다
        res = _guard(lambda c: c.indices.analyze(tokenizer={"type": "nori_tokenizer", "decompound_mode": "none"},
                                                 explain=True, attributes=["leftPOS"], text=chunk))
        for tok in res["detail"]["tokenizer"]["tokens"]:
            j = bisect_right(starts, tok["start_offset"]) - 1
            out[i + j].append((tok["start_offset"] - starts[j], tok["end_offset"] - starts[j], tok["leftPOS"].split("(")[0]))
    return out


def phrase_counts(phrases: list[str], start: datetime, end: datetime, index: str = NEWS) -> tuple[int, list[int]]:
    """[start, end) 기사 수와, 낱말마다 그 낱말이 제목에 든 기사 수. 종목마다 따로 색인되므로 doc_id로 센다."""
    res = search(index, {"size": 0, "query": {"range": {"published_at": {"gte": start.isoformat(), "lt": end.isoformat()}}},
                         "aggs": {"n": {"cardinality": {"field": "doc_id"}},
                                  "w": {"filters": {"filters": {str(i): {"match_phrase": {"title": p}} for i, p in enumerate(phrases)}},
                                        "aggs": {"u": {"cardinality": {"field": "doc_id"}}}}}})
    buckets = res["aggregations"]["w"]["buckets"]
    return res["aggregations"]["n"]["value"], [buckets[str(i)]["u"]["value"] for i in range(len(phrases))]


STOCK_TITLES = 100


def stock_titles(keys: list[tuple[str, str]], start: datetime, end: datetime, index: str = NEWS) -> dict[tuple[str, str], list[str]]:
    """종목마다 [start, end) 동안 제목에 종목 이름이 있는 기사의 제목(최신 STOCK_TITLES건). 그 종목의 평소 제목을 보는 데 쓴다."""
    # 건수만 match_phrase로 세면 안 된다: 색인 분석기가 사전에 없는 말('엔비디아')을 문맥마다 다르게 잘라, 제목 6건에 다 있는
    # 낱말을 1건으로 셌다. 제목을 받아 부르는 쪽이 원문으로 센다. top_hits는 한 묶음에 100건까지다
    filters = {str(i): {"bool": {"filter": [{"term": {"market": m}}, {"term": {"symbol": sym}}, {"term": {"title_hit": True}}]}}
               for i, (m, sym) in enumerate(keys)}
    res = search(index, {"size": 0, "query": {"range": {"published_at": {"gte": start.isoformat(), "lt": end.isoformat()}}},
                         "aggs": {"f": {"filters": {"filters": filters}, "aggs": {"t": {"top_hits": {
                             "size": STOCK_TITLES, "_source": ["title"], "sort": [{"published_at": "desc"}]}}}}}})
    b = res["aggregations"]["f"]["buckets"]
    return {k: [h["_source"]["title"] for h in b[str(i)]["t"]["hits"]["hits"]] for i, k in enumerate(keys)}


def top_stories(market: str, symbol: str, now: datetime, index: str = NEWS) -> list[dict]:
    # 배수와 달리 랭킹과 맞출 숫자가 아니라 01시 회차가 아닌 지금부터 24시간을 본다(새 기사를 바로 반영)
    return _stories({"bool": {"filter": [{"term": {"market": market}}, {"term": {"symbol": symbol}}]}}, now, STORY_POOL, index)


# 피드는 여러 종목 기사를 한데 묶으므로 종목 화면보다 많이 읽는다(기사가 몰린 종목이 300건을 다 채우지 않게)
FEED_STORY_POOL = 1000


def feed_stories(pairs: list[tuple[str, str]], now: datetime, index: str = NEWS) -> list[dict]:
    """명세서 4.4 피드 summary의 stories: 내 종목 최근 24시간 기사를 함께 묶은 이야기."""
    if not pairs:
        return []
    return _stories(_pairs_query(pairs), now, FEED_STORY_POOL, index)


def _pairs_query(pairs: list[tuple[str, str]]) -> dict:
    return {"bool": {"should": [{"bool": {"filter": [{"term": {"market": m}}, {"term": {"symbol": s}}]}}
                                for m, s in pairs], "minimum_should_match": 1}}


def busy_symbols(pairs: list[tuple[str, str]], now: datetime, index: str = NEWS) -> list[dict]:
    """명세서 4.4 피드 summary: 주어진 종목 중 기사가 평소보다 많은 종목(관심도와 같은 기준·계산)."""
    if not pairs:
        return []
    res = search(index, {"size": 0, "query": _window_query(now, [_pairs_query(pairs)]), "aggs": {
        "by": {"multi_terms": {"terms": [{"field": "market"}, {"field": "symbol"}], "size": len(pairs)},
               "aggs": {"recent": _window_aggs(now)["recent"]}}}})
    counts = [(b["key"][0], b["key"][1], b["recent"]["doc_count"], b["doc_count"] - b["recent"]["doc_count"])
              for b in res["aggregations"]["by"]["buckets"]]
    # 랭킹과 같은 문턱(24시간 5건)을 넘고 평소보다 많은(1배 초과) 종목만 남긴다. 배수 기준은 news_digest와 같다
    return [r for r in rank_attention([c for c in counts if c[3] >= MIN_PREV]) if r["ratio"] > 1]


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
