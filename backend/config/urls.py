from django.contrib import admin
from django.urls import path, re_path

from config import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health", api.health),
    path("api/csrf", api.csrf),
    # 앱별 API는 이 줄 위에 include로 더한다. 맨 끝에 둬야 다른 경로를 가리지 않는다
    re_path(r"^api/", api.not_found),
]
