"""종목 검색 질의를 실제 Elasticsearch와 색인 잡의 매핑 파일로 확인한다.

매핑(infra/elasticsearch/instrument.json)과 질의(market/search.py)가 따로 바뀌어 검색이 깨지는 것을 잡으려고
목(mock) 대신 임시 색인을 만든다. ES가 꺼져 있거나 매핑 파일이 붙어 있지 않으면 건너뛴다.
"""
import json
import uuid
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from elastic_transport import ApiResponseMeta, HttpHeaders
from elasticsearch import ApiError, Elasticsearch, helpers

from market import search

MAPPING = settings.ROOT / "infra" / "elasticsearch" / "instrument.json"


def _doc(symbol, name, chosung, rank, is_etf=False, asset_class="equity", market="kr", legal=None):
    return {"market": market, "symbol": symbol, "name": name, "legal_name": legal, "name_chosung": chosung,
            "currency": "KRW" if market == "kr" else "USD", "exchange": "KOSPI" if market == "kr" else "NYSE",
            "is_etf": is_etf, "asset_class": asset_class, "value_rank": rank}


DOCS = [
    _doc("005930", "삼성전자", ["ㅅㅅㅈㅈ"], 1, legal="삼성전자(주)"),
    # 국내 name은 DART 종목명이고, (주)·주식회사가 붙은 법인명은 검색 전용 legal_name에 있다
    _doc("068270", "셀트리온", ["ㅅㅌㄹㅇ"], 8, legal="(주)셀트리온"),
    _doc("402340", "SK스퀘어", ["SKㅅㅋㅇ", "ㅇㅅㅋㅇㅅㅋㅇ"], 9, legal="에스케이스퀘어 주식회사"),
    # 같은 그룹이 법인명에 따라 라틴(SK텔레콤)과 한글 음역(에스케이하이닉스)으로 갈린다
    _doc("000660", "SK하이닉스", ["SKㅎㅇㄴㅅ", "ㅇㅅㅋㅇㅎㅇㄴㅅ"], 6, legal="에스케이하이닉스(주)"),
    _doc("017670", "SK텔레콤", ["SKㅌㄹㅋ"], 10, legal="SK텔레콤(주)"),
    _doc("373220", "LG에너지솔루션", ["LGㅇㄴㅈㅅㄹㅅ", "ㅇㅈㅇㄴㅈㅅㄹㅅ"], 11, legal="(주)엘지에너지솔루션"),
    # 종목명에 한글이 없어 '네이버'·'ㄴㅇㅂ'은 법인명으로만 맞는다
    _doc("035420", "NAVER", ["ㄴㅇㅂ"], 12, legal="네이버(주)"),
    _doc("006400", "삼성SDI", ["ㅅㅅSDI"], 3),
    _doc("207940", "삼성바이오로직스", ["ㅅㅅㅂㅇㅇㄹㅈㅅ"], 4),
    _doc("005935", "삼성전자우", ["ㅅㅅㅈㅈㅇ"], 5),
    *[_doc(f"90000{i}", f"삼성테스트{i}", [f"ㅅㅅㅌㅅㅌ{i}"], 100 + i) for i in range(1, 10)],
    _doc("069500", "KODEX 200", None, 2, is_etf=True),
    _doc("114260", "KODEX 국고채3년", ["KODEX ㄱㄱㅊ3ㄴ"], 20, is_etf=True, asset_class="bond"),
    _doc("BRK.B", "Berkshire Hathaway Inc. Class B", None, 7, market="us"),
    _doc("SWKS", "Skyworks Solutions, Inc.", None, 1, market="us"),
]


class SearchQualityTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.es = Elasticsearch(settings.ELASTICSEARCH_URL)
        if not MAPPING.exists() or not cls.es.ping():
            raise cls.skipTest(cls, "Elasticsearch나 매핑 파일이 없다")
        cls.index = f"test-instrument-{uuid.uuid4().hex[:8]}"
        cls.es.indices.create(index=cls.index, **json.loads(MAPPING.read_text(encoding="utf-8")))
        # setUpClass가 여기서 실패하면 tearDownClass가 불리지 않아 임시 색인이 남는다. 만든 직후 정리를 걸어 둔다
        cls.addClassCleanup(cls.es.indices.delete, index=cls.index)
        helpers.bulk(cls.es, ({"_index": cls.index, "_source": d} for d in DOCS), refresh=True)

    def symbols(self, q, zone=None):
        return [r["symbol"] for r in search.search(q, zone, index=self.index)]

    def test_korean_partial_name(self):
        found = self.symbols("삼성")
        assert found[0] == "005930" and len(found) == 10

    def test_chosung(self):
        assert self.symbols("ㅅㅅㅈㅈ")[:2] == ["005930", "005935"]

    def test_code_prefix(self):
        assert self.symbols("0059")[:2] == ["005930", "005935"]

    def test_lowercase_ticker(self):
        assert self.symbols("brk.b")[0] == "BRK.B" and self.symbols("BRK")[0] == "BRK.B"

    def test_inner_word_and_spacing(self):
        assert "005930" in self.symbols("전자") and self.symbols("kodex200")[0] == "069500"

    def test_zones(self):
        assert self.symbols("kodex", "bond") == ["114260"]
        assert self.symbols("kodex", "etf") == ["069500"]
        assert "069500" not in self.symbols("kodex", "stock")

    def test_more_matched_fields_do_not_outrank_value_rank(self):
        # KODEX 국고채3년은 초성 문자열에도 KODEX가 남아 접두어·초성 두 필드에 맞는다. 맞은 필드 수가 순서를 정하면 안 된다
        assert self.symbols("kodex")[:2] == ["069500", "114260"]

    def test_corporate_markers_are_ignored(self):
        assert self.symbols("셀트")[0] == "068270" and self.symbols("ㅅㅌㄹ")[0] == "068270"
        assert self.symbols("에스케이스퀘어")[0] == "402340"
        # 주식회사는 모든 법인명에 붙을 수 있어 검색어로 맞지 않아야 한다
        assert "402340" not in self.symbols("주식")

    def test_latin_group_names_match_hangul_transliteration(self):
        for q in ("SK하이닉스", "sk하이닉스", "SK 하이닉스", "에스케이하이닉스"):
            assert self.symbols(q)[0] == "000660", q
        assert self.symbols("에스케이텔")[0] == "017670" and self.symbols("sk텔")[0] == "017670"
        assert self.symbols("LG에너지")[0] == "373220"
        assert {"000660", "017670", "402340"} <= set(self.symbols("sk"))
        # 미국 종목명은 음역하지 않는다: Skyworks가 에스케이로 맞으면 안 된다
        assert "SWKS" not in self.symbols("에스케이") and "SWKS" in self.symbols("sky")

    def test_market_name_and_legal_name_both_match(self):
        for q in ("하이닉스", "SK하이닉스", "sk하이닉스", "SK 하이닉스", "에스케이하이닉스", "SKㅎㅇㄴ", "ㅇㅅㅋㅇㅎㅇ"):
            assert self.symbols(q)[0] == "000660", q
        for q in ("네이버", "naver", "NAVER", "ㄴㅇㅂ"):
            assert self.symbols(q)[0] == "035420", q
        for q in ("LG에너지", "lg에너지", "엘지에너지"):
            assert self.symbols(q)[0] == "373220", q

    def test_index_without_legal_name_still_searches(self):
        # 배포 직후 재색인 전: 색인은 옛 매핑인데 질의는 legal_name을 본다
        body = json.loads(MAPPING.read_text(encoding="utf-8"))
        del body["mappings"]["properties"]["legal_name"]
        old = f"{self.index}-old"
        self.es.indices.create(index=old, **body)
        self.addCleanup(self.es.indices.delete, index=old)
        helpers.bulk(self.es, ({"_index": old, "_source": {k: v for k, v in d.items() if k != "legal_name"}} for d in DOCS),
                     refresh=True)
        assert search.search("삼성", None, index=old)[0]["symbol"] == "005930"

    def test_row_shape(self):
        assert set(search.search("삼성전자", None, index=self.index)[0]) == set(search.FIELDS)

    def test_special_characters_are_plain_text(self):
        assert self.symbols("삼성*")[0] == "005930" and isinstance(self.symbols('"'), list)

    def test_missing_index_is_unavailable(self):
        with self.assertRaisesMessage(search.SearchUnavailable, "검색 색인이 아직 없습니다."):
            search.search("삼성", None, index=f"{self.index}-none")


class SearchServerErrorTests(SimpleTestCase):
    def _raise(self, status):
        meta = ApiResponseMeta(status=status, http_version="1.1", headers=HttpHeaders(), duration=0.0, node=None)
        client = MagicMock()
        client.search.side_effect = ApiError("search_phase_execution_exception", meta=meta, body={})
        return patch("market.search._client", return_value=client)

    def test_server_side_errors_are_unavailable(self):
        # 재시작 직후 샤드가 복구되기 전(503)이나 요청이 밀릴 때(429)도 500이 아니라 503이어야 한다
        for status in (503, 429):
            with self._raise(status), self.assertRaisesMessage(search.SearchUnavailable, "검색 서버에 연결할 수 없습니다."):
                search.search("삼성", None)

    def test_query_errors_are_not_hidden(self):
        # 400은 질의를 잘못 만든 버그라 503으로 덮지 않는다
        with self._raise(400), self.assertRaises(ApiError):
            search.search("삼성", None)


class SearchUnreachableTests(SimpleTestCase):
    @override_settings(ELASTICSEARCH_URL="http://127.0.0.1:1")
    def test_unreachable_server_is_unavailable(self):
        with self.assertRaisesMessage(search.SearchUnavailable, "검색 서버에 연결할 수 없습니다."):
            search.search("삼성", None)
