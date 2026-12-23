import pytest
import requests

from common import get_with_key


class FailingSession:
    def get(self, url, params, **kw):
        # requests의 연결 실패 메시지처럼 키가 인코딩된 전체 URL을 담는다
        raise requests.ConnectionError(f"Max retries exceeded with url: /api?serviceKey=a%2Bb%3D%3D&basDt=20261202 ({params['basDt']})")


def test_get_with_key_hides_encoded_key():
    with pytest.raises(requests.RequestException) as e:
        get_with_key(FailingSession(), "https://x/api", {"serviceKey": "a+b==", "basDt": "20261202"}, "a+b==")
    assert "a%2Bb%3D%3D" not in str(e.value) and "a+b==" not in str(e.value)
    assert "***" in str(e.value)
    # 원 예외를 잇지 않아 traceback에도 키가 남지 않는다
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_ecos_style_key_in_path_is_hidden():
    class PathFail:
        def get(self, url, params, **kw):
            raise requests.ConnectionError(f"Max retries exceeded with url: {url}")

    with pytest.raises(requests.RequestException) as e:
        get_with_key(PathFail(), "https://ecos.bok.or.kr/api/StatisticSearch/SECRET123/json/kr/1/10", None, "SECRET123")
    assert "SECRET123" not in str(e.value)
