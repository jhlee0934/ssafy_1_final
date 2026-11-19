from conftest import raw_root, write_raw

import silver

HDR = "stck_bsop_date,stck_clpr,stck_oprc,stck_hgpr,stck_lwpr,acml_vol,acml_tr_pbmn\n"


def test_price_daily_renames_and_types(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv",
              HDR + "20261117,70000,69000,71000,68000,100,7000000\n")
    rows = silver.price_daily(spark, raw_root(tmp_path), "kr").collect()
    assert len(rows) == 1
    r = rows[0]
    assert (r.market, r.symbol, str(r.date)) == ("kr", "005930", "2026-11-17")
    assert (r.open, r.high, r.low, r.close, r.volume, r.value) == (69000.0, 71000.0, 68000.0, 70000.0, 100, 7000000.0)


def test_price_daily_keeps_latest_dt(spark, tmp_path):
    # 수정주가가 바뀌어 나중 dt에 다시 받은 종목은 새 값이 남는다
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-17", "005930.csv", HDR + "20261117,70000,1,1,1,100,1\n")
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,35000,1,1,1,200,1\n")
    rows = silver.price_daily(spark, raw_root(tmp_path), "kr").collect()
    assert [(r.close, r.volume) for r in rows] == [(35000.0, 200)]


def test_price_daily_skips_empty_file(spark, tmp_path):
    # 수집이 실패한 종목은 헤더도 없는 빈 파일로 남는다
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,70000,1,1,1,100,1\n")
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "000020.csv", "\n")
    assert {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "kr").collect()} == {"005930"}


def test_price_daily_fills_missing_value(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,70000,1,1,1,100,\n")
    assert silver.price_daily(spark, raw_root(tmp_path), "kr").collect()[0].value == 7000000.0


def test_instrument_kr_from_universe(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n005930,00126380,삼성전자,KOSPI,264\n")
    r = silver.instrument(spark, raw_root(tmp_path), "kr").collect()[0]
    assert (r.market, r.symbol, r.currency, r.name, r.exchange, r.issuer_id) == ("kr", "005930", "KRW", "삼성전자", "KOSPI", "00126380")
    assert (r.is_etf, r.asset_class, r.risk_bucket, r.leveraged) == (False, "equity", "risky", False)
