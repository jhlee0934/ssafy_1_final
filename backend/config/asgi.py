"""
ASGI config for config project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

http_application = get_asgi_application()

# 모델을 쓰는 모듈은 get_asgi_application()이 앱을 올린 뒤에 불러야 한다
from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.urls import path  # noqa: E402

from alerts.consumers import AlertConsumer  # noqa: E402

application = ProtocolTypeRouter({
    "http": http_application,
    # 명세서 4.5: 세션 쿠키로 사용자를 안다. 다른 출처의 페이지가 쿠키를 실어 붙지 못하게 Origin을 본다
    "websocket": AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter([path("ws/alerts/", AlertConsumer.as_asgi())]))),
})

# URLconf는 첫 요청 때 불러와 pandas·scikit-learn import(약 3초)가 첫 evaluate에 실린다. 기동할 때 미리 불러 둔다(MR !45 리뷰)
import config.urls  # noqa: E402,F401
