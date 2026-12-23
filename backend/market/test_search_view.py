"""GET /api/instruments/search 입력 검사와 응답 모양. ES 호출은 market.search.search를 바꿔 끼워 뺀다."""
from unittest.mock import patch

from django.test import SimpleTestCase

from market import search

URL = "/api/instruments/search"
ROW_A = {"market": "kr", "symbol": "005930", "name": "삼성전자", "currency": "KRW", "exchange": "KOSPI",
         "is_etf": False, "asset_class": "equity"}
ROW_B = {**ROW_A, "symbol": "005935", "name": "삼성전자우"}


# 로그인하지 않은 클라이언트로 부르므로 아래 테스트가 로그인 없이 쓸 수 있는지도 함께 확인한다
@patch("market.views.search.search")
class SearchViewTests(SimpleTestCase):
    def test_returns_rows_in_order_and_passes_zone(self, m):
        m.return_value = [ROW_A, ROW_B]
        r = self.client.get(URL, {"q": " 삼성 ", "zone": "stock"})
        assert r.status_code == 200 and r.json() == [ROW_A, ROW_B]
        m.assert_called_once_with("삼성", "stock")

    def test_zone_is_optional(self, m):
        m.return_value = []
        assert self.client.get(URL, {"q": "삼성"}).status_code == 200
        m.assert_called_once_with("삼성", None)

    def test_blank_query_returns_empty_without_es(self, m):
        r = self.client.get(URL, {"q": "   "})
        assert r.status_code == 200 and r.json() == [] and not m.called

    def test_long_query_is_400(self, m):
        r = self.client.get(URL, {"q": "가" * 51})
        assert r.status_code == 400 and "q" in r.json()["fields"] and not m.called

    def test_unknown_zone_is_400(self, m):
        r = self.client.get(URL, {"q": "삼성", "zone": "cash"})
        assert r.status_code == 400 and "zone" in r.json()["fields"] and not m.called

    def test_unavailable_is_503(self, m):
        m.side_effect = search.SearchUnavailable("검색 서버에 연결할 수 없습니다.")
        r = self.client.get(URL, {"q": "삼성"})
        assert r.status_code == 503 and r.json() == {"detail": "검색 서버에 연결할 수 없습니다."}
