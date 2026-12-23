from django.contrib import admin
from django.urls import include, path, re_path

from alerts import views as alert_views
from config import api
from feed import views as feed_views
from market import views as market_views
from market.logos import logo
from portfolio import views as portfolio_views
from risk import performance_views
from risk import views as risk_views
from simulation import views as simulation_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health", api.health),
    path("api/pipeline/status", api.pipeline_status),
    path("api/csrf", api.csrf),
    path("api/auth/", include("accounts.urls")),
    path("api/portfolio", portfolio_views.portfolio),
    path("api/portfolio/import-csv", portfolio_views.import_csv),
    path("api/portfolios", portfolio_views.portfolios),
    path("api/portfolios/<int:pk>", portfolio_views.portfolio_detail),
    path("api/portfolio/evaluate", risk_views.evaluate),
    path("api/portfolio/proposal", risk_views.proposal),
    path("api/portfolio/curation", risk_views.curation),
    path("api/portfolio/allocation-preview", risk_views.allocation_preview),
    path("api/portfolio/diagnosis", portfolio_views.diagnosis),
    path("api/portfolio/performance", performance_views.performance),
    path("api/portfolio/performance/summary", performance_views.performance_summary_view),
    path("api/portfolio/benchmark", performance_views.benchmark),
    path("api/watchlist", market_views.watchlist),
    path("api/instruments", market_views.instrument_list),
    path("api/instruments/search", market_views.search_view),
    path("api/instruments/quotes", market_views.instrument_quotes),
    path("api/instruments/<str:market>/<str:symbol>", market_views.instrument_detail),
    path("api/instruments/<str:market>/<str:symbol>/prices", market_views.instrument_prices),
    path("api/instruments/<str:market>/<str:symbol>/disclosures", market_views.instrument_disclosures),
    path("api/instruments/<str:market>/<str:symbol>/news", feed_views.instrument_news),
    path("api/instruments/<str:market>/<str:symbol>/digest", feed_views.instrument_digest),
    path("api/instruments/<str:market>/<str:symbol>/news-summary", feed_views.instrument_news_summary),
    path("api/instruments/<str:market>/<str:symbol>/commentary", feed_views.instrument_commentary),
    path("api/news/briefing", feed_views.news_briefing),
    path("api/news/topics", feed_views.news_topics),
    path("api/news/topics/articles", feed_views.news_topic_articles),
    path("api/ranking/attention", feed_views.attention_ranking),
    path("api/events", feed_views.events),
    path("api/feed", feed_views.feed),
    path("api/logos/<str:market>/<str:symbol>", logo),
    path("api/clusters/tree", market_views.clusters_tree),
    path("api/market/sentiment", market_views.market_sentiment),
    path("api/simulations", simulation_views.simulation_list),
    path("api/simulations/dca", simulation_views.dca),
    path("api/simulations/<int:pk>", simulation_views.simulation_detail),
    path("api/alerts", alert_views.alerts),
    path("api/alerts/<int:pk>", alert_views.alert_detail),
    # 앱별 API는 이 줄 위에 include로 더한다. 맨 끝에 둬야 다른 경로를 가리지 않는다
    re_path(r"^api/", api.not_found),
]
