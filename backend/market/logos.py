"""종목 로고(명세서 4.3). pipelines/collect/shrink_logos.py가 만든 파일을 그대로 내보낸다."""
import re

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_safe

# 주소의 값을 파일 이름으로 쓰므로 심볼에 나오는 글자만 받는다(BRK.B, BAC$E). 경로 구분자는 여기서 걸린다
SYMBOL = re.compile(r"[A-Z0-9.$]{1,20}")


@require_safe
def logo(request, market, symbol):
    symbol = symbol.upper()
    # cut=1: 종목 지도용 그림(밝은 별빛 위에 놓는다)
    root = settings.LOGO_DIR / "cut" if request.GET.get("cut") == "1" else settings.LOGO_DIR
    path = root / market / f"{symbol}.webp"
    # DRF 응답이 아니다: 세션을 읽지 않아야 브라우저가 사용자와 상관없이 캐시한다
    if market in ("kr", "us") and SYMBOL.fullmatch(symbol) and path.is_file():
        response = HttpResponse(path.read_bytes(), content_type="image/webp")
    else:
        response = HttpResponse(status=404)
    # 없는 로고도 캐시한다. 목록을 넘길 때마다 같은 종목을 다시 묻지 않게
    response["Cache-Control"] = "public, max-age=86400"
    return response
