"""종목 검색: Elasticsearch instrument 별칭에 질의하고 응답 행만 돌려준다(명세서 2.7, 4.3).

색인은 pipelines/spark/index_es.py가 infra/elasticsearch/instrument.json 매핑으로 만든다.
"""
import html
import re
from functools import lru_cache

from django.conf import settings
from elasticsearch import ApiError, ConnectionError, ConnectionTimeout, Elasticsearch, NotFoundError

from market.names import short_name

INDEX = "instrument"
# ES 강조 표시는 맞은 자리를 아는 데만 쓴다. 종목명에 나올 리 없는 사용 영역 문자로 감싸 <em>이 든 이름과 헷갈리지 않게 한다
HL_PRE, HL_POST = "\ue000", "\ue001"
# short_name이 미국 종목 뒤에 붙이는 등급 표기 ' (A)'. 원래 이름에 없는 글자라 강조 자리를 옮길 때 뗀다
CLASS_SUFFIX = re.compile(r" \([A-Z]\)$")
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
        # 형태소 필드(name)만 맞은 낱말 자리를 준다. 접두어·별칭·초성 필드는 토큰 하나가 이름 전체라 이름을 통째로 감싼다.
        # 검색 조건과 같은 operator=and로 둬야 'sk하이'가 '에스케이'의 '케이'처럼 조각난 낱말을 강조하지 않는다
        "highlight": {"pre_tags": [HL_PRE], "post_tags": [HL_POST], "fields": {"name": {
            "number_of_fragments": 0, "highlight_query": {"match": {"name": {"query": q, "operator": "and"}}}}}},
    }


def unmark(fragment: str) -> tuple[str, list[tuple[int, int]]]:
    """ES 강조 조각 → (표식을 뗀 글, 표식이 감싼 [시작, 끝) 자리들)."""
    text, spans, start = [], [], None
    for ch in fragment:
        if ch == HL_PRE:
            start = len(text)
        elif ch == HL_POST and start is not None:
            spans.append((start, len(text)))
            start = None
        else:
            text.append(ch)
    return "".join(text), spans


def _shift(name: str, shown: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    # 화면 이름은 원래 이름에서 (주)·주식회사나 ' - Common Stock' 같은 앞뒤를 뗀 구간이다. 그 구간 안의 자리만 옮긴다
    base = CLASS_SUFFIX.sub("", shown)
    off = name.find(base)
    if off < 0:
        return []
    return [(max(s, off) - off, min(e, off + len(base)) - off) for s, e in spans if s < off + len(base) and e > off]


def _prefix_end(shown: str, q: str) -> int:
    """shown이 q로 시작하면 shown에서 그 끝 자리, 아니면 0. 공백은 양쪽 다 건너뛴다('삼성 전' → '삼성전자')."""
    i = 0
    for ch in q:
        if ch.isspace():
            continue
        while i < len(shown) and shown[i].isspace():
            i += 1
        # 글자마다 casefold해 비교하므로 소문자로 바꾸면 길이가 달라지는 글자(İ)가 있어도 자리가 어긋나지 않는다
        if i >= len(shown) or shown[i].casefold() != ch.casefold():
            return 0
        i += 1
    return i


def mark(name: str | None, market: str, spans: list[tuple[int, int]], q: str) -> str | None:
    """화면 이름(short_name)을 이스케이프하고 맞은 자리만 <em>으로 감싼 HTML. 맞은 자리가 없으면 None(명세서 4.3).

    spans는 원래 이름(name) 기준 ES 강조 자리다. 낱말을 다시 찾지 않는다: 'S'로 찾으면 'Trust'의 s까지 맞는다."""
    shown = short_name(name, market)
    if not shown:
        return None
    spans = sorted(_shift(name, shown, spans))
    # 입력 중인 접두어('삼성전')는 형태소가 맞지 않아 ES가 강조를 주지 않는다. 자동완성이라 이 경우가 가장 흔하다
    if not spans and (end := _prefix_end(shown, q)):
        spans = [(0, end)]
    if not spans:
        return None
    out, pos = [], 0
    for start, end in spans:
        start = max(start, pos)
        if start >= end:
            continue
        out += [html.escape(shown[pos:start]), "<em>", html.escape(shown[start:end]), "</em>"]
        pos = end
    out.append(html.escape(shown[pos:]))
    return "".join(out)


def _row(hit: dict, q: str) -> dict:
    src = hit["_source"]
    spans = []
    # number_of_fragments=0이라 조각은 이름 전체 하나다. 표식을 뗀 글이 이름과 다르면(색인과 원본이 어긋남) 자리를 믿지 않는다
    for frag in hit.get("highlight", {}).get("name", []):
        text, found = unmark(frag)
        if text == src.get("name"):
            spans += found
    return {**src, "highlight": mark(src.get("name"), src.get("market"), spans, q)}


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
    return [_row(hit, q) for hit in res["hits"]["hits"]]
