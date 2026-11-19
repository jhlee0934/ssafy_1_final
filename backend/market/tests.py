"""Spark가 기대는 서비스 DB 계약: 표 이름, 외래키 열 이름, 유일 제약, DB 기본값."""
from django.db import IntegrityError, connection, transaction
from django.test import TestCase

BATCH_TABLES = {
    "batch_instrument", "batch_price_daily", "batch_fx_daily", "batch_vol_forecast", "batch_risk_score",
    "batch_fundamentals", "batch_cluster", "batch_cluster_candidate", "batch_disclosure", "batch_calendar",
}


def sql(q, params=()):
    with connection.cursor() as c:
        c.execute(q, params)
        return c.fetchall() if c.description else None


def add_instrument(market, symbol, currency):
    return sql("insert into batch_instrument (market, symbol, currency) values (%s, %s, %s) returning id",
               [market, symbol, currency])[0][0]


class BatchContractTests(TestCase):
    def test_all_batch_tables_exist(self):
        assert BATCH_TABLES <= set(connection.introspection.table_names())

    def test_spark_style_insert_gets_db_defaults(self):
        row = sql("insert into batch_instrument (market, symbol, currency) values ('kr', '005930', 'KRW') "
                  "returning active, is_etf, leveraged")
        assert row == [(True, False, False)]

    def test_instrument_key_unique(self):
        add_instrument("us", "NA", "USD")
        with self.assertRaises(IntegrityError), transaction.atomic():
            add_instrument("us", "NA", "USD")

    def test_price_daily_key_unique_and_fk_column(self):
        iid = add_instrument("kr", "000660", "KRW")
        q = "insert into batch_price_daily (instrument_id, date, close) values (%s, '2026-11-18', 1.0)"
        sql(q, [iid])
        with self.assertRaises(IntegrityError), transaction.atomic():
            sql(q, [iid])

    def test_disclosure_key_is_instrument_and_source_id(self):
        # 한 CIK의 티커(BRK.A·BRK.B)마다 같은 공시가 들어간다
        a, b = add_instrument("us", "BRK.A", "USD"), add_instrument("us", "BRK.B", "USD")
        q = ("insert into batch_disclosure (instrument_id, filed_at, form, title, source_id) "
             "values (%s, '2026-11-02T05:00:00Z', '8-K', '8-K', '0001067983-26-000045')")
        sql(q, [a])
        sql(q, [b])
        with self.assertRaises(IntegrityError), transaction.atomic():
            sql(q, [a])
