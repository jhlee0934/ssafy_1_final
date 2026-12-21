"""종목 검색: Elasticsearch instrument 별칭에 질의하고 응답 행만 돌려준다(명세서 2.7, 4.3).

색인은 pipelines/spark/index_es.py가 infra/elasticsearch/instrument.json 매핑으로 만든다.
"""
from functools import lru_cache

from django.conf import settings
from elasticsearch import ApiError, ConnectionError, ConnectionTimeout, Elasticsearch, NotFoundError

INDEX = "instrument"
ZONES = ("stock", "bond", "etf")
FIELDS = ("market", "symbol", "name", "currency", "exchange", "is_etf", "asset_class")


class SearchUnavailable(Exception):
    """메시지가 그대로 503 응답의 detail이 된다."""


@lru_cache
def _client(url: str) -> Elasticsearch:
    # 자동완성이라 오래 기다리지 않는다. 다시 시도하지 않고 바로 503을 준다
    return Elasticsearch(url, request_timeout=2, max_retries=0, retry_on_timeout=False)


def _zone_filter(zone: str | None) -> dict:
    # 명세서 3.7의 입력 구역: 주식(is_etf=false), 채권(ETF이고 bond), ETF(나머지 ETF)
    if zone == "stock":
        return {"filter": [{"term": {"is_etf": False}}]}
    if zone == "bond":
        return {"filter": [{"term": {"is_etf": True}}, {"term": {"asset_class": "bond"}}]}
    if zone == "etf":
        return {"filter": [{"term": {"is_etf": True}}], "must_not": [{"term": {"asset_class": "bond"}}]}
    return {}


# (필드, 가중치, match 옵션). 코드 정확히 일치 > 코드·이름 접두어·초성 > 이름 형태소(가운데 단어)
FIELD_BOOSTS = (
    ("symbol", 10, {}),
    ("symbol.prefix", 4, {}),
    ("name.prefix", 4, {}),
    # 같은 그룹이 종목명은 라틴(SK하이닉스), 법인명은 한글 음역(에스케이하이닉스)으로 갈린다. 양쪽을 음역으로 맞춘 필드다
    ("name.alias", 4, {}),
    # 법인명은 검색에만 쓴다(명세서 2.7). 종목명 NAVER를 '네이버'로 찾는다. 옛 매핑 색인에는 없어도 match가 0건일 뿐이다
    ("legal_name.prefix", 4, {}),
    ("legal_name.alias", 4, {}),
    ("name_chosung", 4, {}),
    ("name", 1, {"operator": "and"}),
    ("legal_name", 1, {"operator": "and"}),
)


def _clause(field: str, q: str, opts: dict) -> dict:
    m = {"match": {field: {"query": q, **opts}}}
    # 음역 필터는 단어 경계를 보지 않아 Skyworks도 에스케이yworks로 색인된다. 국내 종목에만 맞춘다
    if field.endswith(".alias"):
        return {"bool": {"filter": [m, {"term": {"market": "kr"}}]}}
    return m


def build_query(q: str, zone: str | None) -> dict:
    # match만 쓴다: query_string과 달리 *, " 같은 글자를 문법으로 읽지 않는다.
    # bool should는 맞은 필드 점수를 더해 맞은 필드 수가 순서를 정한다(KODEX 국고채3년은 초성에도 KODEX가 남는다).
    # dis_max + constant_score로 가장 잘 맞은 필드의 가중치만 점수로 두고, 그다음은 거래대금 순위가 정한다(명세서 2.7)
    match = {"dis_max": {"queries": [
        {"constant_score": {"filter": _clause(field, q, opts), "boost": boost}}
        for field, boost, opts in FIELD_BOOSTS
    ]}}
    return {
        "query": {"bool": {"must": [match], **_zone_filter(zone)}},
        "size": 10,
        "sort": ["_score", {"value_rank": {"order": "asc", "missing": "_last"}}],
        "source": list(FIELDS),
    }


def search(q: str, zone: str | None, index: str = INDEX) -> list[dict]:
    try:
        res = _client(settings.ELASTICSEARCH_URL).search(index=index, **build_query(q, zone))
    except NotFoundError as e:
        raise SearchUnavailable("검색 색인이 아직 없습니다.") from e
    except (ConnectionError, ConnectionTimeout) as e:
        raise SearchUnavailable("검색 서버에 연결할 수 없습니다.") from e
    except ApiError as e:
        # 재시작 직후 샤드 복구 전(503)과 요청 밀림(429)은 서버 상태다. 다른 4xx는 질의를 잘못 만든 버그라 그대로 올린다
        if e.meta.status >= 500 or e.meta.status == 429:
            raise SearchUnavailable("검색 서버에 연결할 수 없습니다.") from e
        raise
    return [hit["_source"] for hit in res["hits"]["hits"]]
