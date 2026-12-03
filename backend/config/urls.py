from django.contrib import admin
from django.urls import include, path, re_path

from config import api
from risk import views as risk_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health", api.health),
    path("api/csrf", api.csrf),
    path("api/auth/", include("accounts.urls")),
    path("api/portfolio/evaluate", risk_views.evaluate),
    # 앱별 API는 이 줄 위에 include로 더한다. 맨 끝에 둬야 다른 경로를 가리지 않는다
    re_path(r"^api/", api.not_found),
]
