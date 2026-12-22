"""배치 표(명세서 4.2). Spark가 JDBC·SQL로 쓰고 Django는 읽기만 한다.

Spark는 Django 모델을 거치지 않고 SQL로 넣으므로 모델의 default는 적용되지 않는다.
그래서 키가 아닌 열은 비워 둘 수 있게 두고, 불리언은 DB 기본값(db_default)을 건다.
표 이름은 Spark 잡이 그대로 쓰므로 db_table로 고정한다.
"""
from django.conf import settings
from django.db import models
from django.db.models.functions import Now


class Instrument(models.Model):
    market = models.CharField(max_length=2)  # kr / us
    symbol = models.CharField(max_length=20)  # 국내 6자리, 미국 티커(클래스주는 BRK.B)
    currency = models.CharField(max_length=3)  # KRW / USD
    name = models.CharField(max_length=200, null=True)
    exchange = models.CharField(max_length=20, null=True)
    sector = models.CharField(max_length=50, null=True)
    is_etf = models.BooleanField(db_default=False)
    asset_class = models.CharField(max_length=20, null=True)  # equity / bond / commodity / cash / other
    risk_bucket = models.CharField(max_length=10, null=True)  # safe / risky
    leveraged = models.BooleanField(db_default=False)
    listed_at = models.DateField(null=True)
    # 상장폐지·유니버스 이탈 종목은 지우지 않고 false로 둔다(과거 시세·점수가 이 행을 가리킨다)
    active = models.BooleanField(db_default=True)
    # 내용이 바뀐 때(명세서 4.2). 적재가 SQL이라 auto_now가 듣지 않아 load_service_db.py가 바뀐 행만 갱신한다
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = "batch_instrument"
        constraints = [models.UniqueConstraint(fields=["market", "symbol"], name="uq_instrument_market_symbol")]


class PriceDaily(models.Model):
    # (instrument, date) 유일 제약의 인덱스가 instrument 조회도 맡으므로 외래키 인덱스를 따로 만들지 않는다
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, db_index=False)
    date = models.DateField()  # 그 시장의 거래일(현지 날짜)
    open = models.FloatField(null=True)
    high = models.FloatField(null=True)
    low = models.FloatField(null=True)
    close = models.FloatField()
    volume = models.BigIntegerField(null=True)
    value = models.FloatField(null=True)  # 거래대금

    class Meta:
        db_table = "batch_price_daily"
        constraints = [models.UniqueConstraint(fields=["instrument", "date"], name="uq_price_daily_instrument_date")]


class FxDaily(models.Model):
    date = models.DateField(unique=True)
    usdkrw = models.FloatField()

    class Meta:
        db_table = "batch_fx_daily"


class VolForecast(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, db_index=False)  # (instrument, as_of) 인덱스가 맡는다
    as_of = models.DateField()
    sigma_ann = models.FloatField()
    method = models.CharField(max_length=30)

    class Meta:
        db_table = "batch_vol_forecast"
        constraints = [models.UniqueConstraint(fields=["instrument", "as_of"], name="uq_vol_forecast_instrument_as_of")]


class RiskScore(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, db_index=False)  # (instrument, as_of) 인덱스가 맡는다
    as_of = models.DateField()
    total = models.FloatField(null=True)
    grade = models.SmallIntegerField(null=True)
    s_vol = models.FloatField(null=True)
    s_drawdown = models.FloatField(null=True)
    s_liquidity = models.FloatField(null=True)
    s_financial = models.FloatField(null=True)
    s_event = models.FloatField(null=True)
    new_listing = models.BooleanField(db_default=False)
    insufficient = models.BooleanField(db_default=False)
    suspended = models.BooleanField(db_default=False)  # as_of에 거래량 있는 일봉이 없음(명세서 3.2)
    method = models.CharField(max_length=30)

    class Meta:
        db_table = "batch_risk_score"
        constraints = [models.UniqueConstraint(fields=["instrument", "as_of"], name="uq_risk_score_instrument_as_of")]


class Fundamentals(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, db_index=False)  # (instrument, as_of) 인덱스가 맡는다
    as_of = models.DateField()
    per = models.FloatField(null=True)  # 적자 기업은 비워 둔다(명세서 4.2)
    pbr = models.FloatField(null=True)
    per_sector_pct = models.FloatField(null=True)
    per_5y_pct = models.FloatField(null=True)
    pbr_sector_pct = models.FloatField(null=True)
    pbr_5y_pct = models.FloatField(null=True)
    op_income_yoy = models.FloatField(null=True)
    ma200_gap = models.FloatField(null=True)
    ma200_days = models.IntegerField(null=True)

    class Meta:
        db_table = "batch_fundamentals"
        constraints = [models.UniqueConstraint(fields=["instrument", "as_of"], name="uq_fundamentals_instrument_as_of")]


class RecommendScore(models.Model):
    """추천 점수(설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 6.2). 높을수록 추천 순위가 앞선다."""
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, db_index=False)  # (instrument, as_of) 인덱스가 맡는다
    as_of = models.DateField()
    total = models.FloatField(null=True)  # 추세·모멘텀 갈래가 없으면(상장 1년 미만) 비운다
    s_trend = models.FloatField(null=True)
    s_momentum = models.FloatField(null=True)
    s_earnings = models.FloatField(null=True)
    s_value = models.FloatField(null=True)  # 명세서 3.9: 가치 갈래는 국내만. 미국 행은 늘 비어 있다
    ema = models.BooleanField(db_default=False)  # 거래량 급증으로 이평선 대신 EMA로 판단한 날
    # 쉼표로 이은 상황 키(예: "ma_aligned,earnings_growth"). 키 몇 개를 화면 문장 목록에서 찾기만 해서 배열 대신 문자열로 둔다
    situations = models.CharField(max_length=200, null=True)
    method = models.CharField(max_length=30)

    class Meta:
        db_table = "batch_recommend_score"
        constraints = [models.UniqueConstraint(fields=["instrument", "as_of"], name="uq_recommend_score_instrument_as_of")]


class MarketSentiment(models.Model):
    """시장 심리(공포·탐욕) 지수(명세서 3.10). 0~100, 높을수록 탐욕. 지표 점수가 비면(국내 하이일드 등) null이다."""
    market = models.CharField(max_length=2)
    date = models.DateField()
    score = models.FloatField()
    score_5d = models.FloatField(null=True)  # 처음 4일은 5일이 안 차서 비운다
    s_momentum = models.FloatField(null=True)
    s_strength = models.FloatField(null=True)
    s_breadth = models.FloatField(null=True)
    s_volatility = models.FloatField(null=True)
    s_junk = models.FloatField(null=True)
    s_safe_haven = models.FloatField(null=True)
    method = models.CharField(max_length=30)

    class Meta:
        db_table = "batch_market_sentiment"
        constraints = [models.UniqueConstraint(fields=["market", "date"], name="uq_market_sentiment_market_date")]


class Cluster(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, db_index=False)  # (instrument, as_of) 인덱스가 맡는다
    as_of = models.DateField()
    cluster_id = models.CharField(max_length=60)  # 명세서 4.2: "g-7". 업종 묶음 "kr-sector-반도체"도 같은 칸에 든다
    cluster_name = models.CharField(max_length=100, null=True)
    method = models.CharField(max_length=30)
    # 설계(합동 군집) 5.5: hub·core·weak, 명세서 3.5 ETF 배정: etf
    role = models.CharField(max_length=10, db_default="core")
    parent_id = models.CharField(max_length=60, null=True)  # "gp-3". 업종 묶음은 비어 있다
    parent_name = models.CharField(max_length=100, null=True)
    # 명세서 3.5: 묶음을 얼마나 대표하는지(그 묶음 핵심 종목과의 평균 상관). 이 열 전에 적재한 행은 비어 있다
    fit = models.FloatField(null=True)
    # 군집 지도가 확대했을 때 점 크기로 쓴다(명세서 5.2). DB에 시가총액이 따로 없어 군집 배치가 계산한 값을 같이 싣는다
    cap_krw = models.FloatField(null=True)

    class Meta:
        db_table = "batch_cluster"
        constraints = [models.UniqueConstraint(fields=["instrument", "as_of"], name="uq_cluster_instrument_as_of")]


class ClusterMeta(models.Model):
    """군집 트리의 노드(스타일 묶음·상위 군집·하위 군집·업종 묶음). 시장을 넘으므로 종목 행과 따로 둔다(설계 5.5)."""
    as_of = models.DateField()
    node_id = models.CharField(max_length=60)  # "gs-1", "gp-3", "g-12", "kr-sector-반도체"
    kind = models.CharField(max_length=10)  # style, parent, industry, theme, sector
    parent_id = models.CharField(max_length=60, null=True)
    name = models.CharField(max_length=100)
    hub = models.CharField(max_length=30, null=True)  # "kr:005930"
    cohesion = models.FloatField(null=True)
    lift = models.FloatField(null=True)
    size_kr = models.IntegerField()
    size_us = models.IntegerField()
    # DB에 시가총액이 없어 배치가 원화 시가총액 순으로 "kr:005930,us:MU"처럼 미리 줄 세운다
    top = models.TextField()
    # 하위 군집만: top 종목끼리 같이 움직이는 쌍 "0-3:0.512,…"(번호는 top 순서), 비슷한 다른 하위 군집 "g-5:0.210,…"(명세서 3.5)
    links = models.TextField(null=True)
    near = models.TextField(null=True)

    class Meta:
        db_table = "batch_cluster_meta"
        constraints = [models.UniqueConstraint(fields=["as_of", "node_id"], name="uq_cluster_meta_key")]


class ClusterCandidate(models.Model):
    cluster_id = models.CharField(max_length=60)  # 명세서 4.2: "g-7". 업종 묶음 "kr-sector-반도체"도 같은 칸에 든다
    as_of = models.DateField()
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT)
    rank = models.SmallIntegerField()

    class Meta:
        db_table = "batch_cluster_candidate"
        constraints = [
            models.UniqueConstraint(fields=["cluster_id", "as_of", "instrument"], name="uq_cluster_candidate_key"),
        ]


class Disclosure(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT)
    filed_at = models.DateTimeField()
    form = models.CharField(max_length=100)
    title = models.TextField()
    event_type = models.CharField(max_length=30, null=True)
    source_id = models.CharField(max_length=40)  # DART rcept_no, SEC accession
    url = models.TextField(null=True)
    # Instrument.updated_at과 같다. index_es.py가 이 시각으로 바뀐 공시만 다시 색인한다(명세서 2.7)
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        db_table = "batch_disclosure"
        # 미국은 한 CIK에 티커가 여럿이라(BRK.A·BRK.B) 같은 공시가 종목마다 한 행씩 들어간다
        constraints = [models.UniqueConstraint(fields=["instrument", "source_id"], name="uq_disclosure_instrument_source")]


class Calendar(models.Model):
    market = models.CharField(max_length=2)
    date = models.DateField()
    open_utc = models.DateTimeField()
    close_utc = models.DateTimeField()

    class Meta:
        db_table = "batch_calendar"
        constraints = [models.UniqueConstraint(fields=["market", "date"], name="uq_calendar_market_date")]


class Watchlist(models.Model):
    """사용자 표(명세서 4.2). batch_* 와 달리 Django만 쓴다."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # 종목 행은 Spark가 지우지 않고 active=false로만 두므로(batch_instrument) 참조가 끊길 일이 없다
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "watchlist"
        constraints = [models.UniqueConstraint(fields=["user", "instrument"], name="uq_watchlist_user_instrument")]
