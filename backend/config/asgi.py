"""
ASGI config for config project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_asgi_application()

# URLconf는 첫 요청 때 불러와 pandas·scikit-learn import(약 3초)가 첫 evaluate에 실린다. 기동할 때 미리 불러 둔다(MR !45 리뷰)
import config.urls  # noqa: E402,F401
