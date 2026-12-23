from conftest import raw_root, write_raw, write_ref

import silver

HDR = "stck_bsop_date,stck_clpr,stck_oprc,stck_hgpr,stck_lwpr,acml_vol,acml_tr_pbmn\n"
US_HDR = "xymd,clos,open,high,low,tvol,tamt\n"
UNI = "market,currency,symbol,name,exchange,is_adr,cik,sec_exchange,assets,excd\n"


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


def test_price_daily_reads_only_latest_copy_per_file(spark, tmp_path):
    # 일봉 파일은 종목 전체 이력이라 최근 dt 사본만 읽는다. 옛 사본에만 있는 행은 결과에 들어가지 않는다
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-17", "005930.csv", HDR + "20261114,1,1,1,1,1,1\n")
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,2,1,1,1,1,1\n")
    # 다른 종목은 옛 dt에만 있어도 읽는다(그날 바뀌지 않아 다시 올라가지 않은 파일)
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-17", "000660.csv", HDR + "20261114,3,1,1,1,1,1\n")
    rows = {(r.symbol, str(r.date)) for r in silver.price_daily(spark, raw_root(tmp_path), "kr").collect()}
    assert rows == {("005930", "2026-11-17"), ("000660", "2026-11-14")}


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
    assert r.name == "삼성전자" and r.legal_name == "삼성전자"


def test_instrument_kr_prefers_stock_name(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,stock_name,market,induty_code\n"
              "000660,00164779,에스케이하이닉스(주),SK하이닉스,KOSPI,2612\n"
              "035420,00266961,네이버(주), ,KOSPI,63120\n")
    got = {r.symbol: (r.name, r.legal_name) for r in silver.instrument(spark, raw_root(tmp_path), "kr").collect()}
    # 종목명이 비면 법인명으로 돌아간다
    assert got == {"000660": ("SK하이닉스", "에스케이하이닉스(주)"), "035420": ("네이버(주)", "네이버(주)")}


def test_us_symbol_from_universe_not_filename(spark, tmp_path):
    # 계획서 Review Focus 4: 티커 NA가 결측이 되지 않고, BRK_B.csv가 BRK.B로 돌아간다
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,BRK.B,Berkshire,NYSE,False,0001067983,NYSE,1,NYS\n"
                    "US,USD,NA,Nano Labs,NASDAQ,False,0001872302,Nasdaq,1,NAS\n")
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "BRK_B.csv", US_HDR + "20261117,500,1,1,1,10,5000\n")
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "NA.csv", US_HDR + "20261117,5,1,1,1,10,50\n")
    # 유니버스에서 빠진 종목의 옛 파일은 silver에 넣지 않는다(현재 상장 종목 기준)
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "CO_.csv", US_HDR + "20261117,42,1,1,1,10,420\n")
    got = {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "us").collect()}
    assert got == {"BRK.B", "NA"}
    assert {r.symbol for r in silver.instrument(spark, raw_root(tmp_path), "us").collect()} == {"BRK.B", "NA"}


def test_us_etf_included_with_category(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv", UNI)
    write_raw(tmp_path, "us", "kis_etf_daily", "2026-11-18", "TLT.csv", US_HDR + "20261117,90,1,1,1,10,900\n")
    write_ref(tmp_path, "2026-11-18", "etf_category.csv",
              "market,symbol,name,asset_class,risk_bucket,leveraged\nus,TLT,iShares 20+ Year Treasury,bond,risky,false\n")
    r = silver.instrument(spark, raw_root(tmp_path), "us").collect()[0]
    assert (r.symbol, r.is_etf, r.asset_class, r.risk_bucket, r.leveraged, r.currency) == ("TLT", True, "bond", "risky", False, "USD")
    assert r.legal_name is None
    assert silver.price_daily(spark, raw_root(tmp_path), "us").collect()[0].symbol == "TLT"


def test_sector_mapped_by_prefix(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n005930,00126380,삼성전자,KOSPI,264\n")
    write_ref(tmp_path, "2026-11-18", "sector_map.csv", "market,code_prefix,sector\nkr,26,반도체·전자\n")
    assert silver.instrument(spark, raw_root(tmp_path), "kr").collect()[0].sector == "반도체·전자"


def test_sector_longest_prefix_wins(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,AAPL,Apple,NASDAQ,False,0000320193,Nasdaq,1,NAS\n")
    write_raw(tmp_path, "us", "sec", "2026-11-18", "company_profile.csv", "cik,sic\n0000320193,3571\n")
    write_ref(tmp_path, "2026-11-18", "sector_map.csv", "market,code_prefix,sector\nus,35,산업재\nus,357,반도체·전자\n")
    assert silver.instrument(spark, raw_root(tmp_path), "us").collect()[0].sector == "반도체·전자"


def test_instrument_keeps_industry_code(spark, tmp_path):
    # 설계(합동 군집) 5.3의 3번: 군집 의미 검사가 세부 업종 lift에 쓴다
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n005930,00126380,삼성전자,KOSPI,26110\n")
    assert silver.instrument(spark, raw_root(tmp_path), "kr").collect()[0].industry_code == "26110"
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,NVDA,Nvidia,NASDAQ,False,0001045810,Nasdaq,1,NAS\n")
    write_raw(tmp_path, "us", "kis_etf_daily", "2026-11-18", "TLT.csv", US_HDR + "20261117,90,1,1,1,10,900\n")
    write_raw(tmp_path, "us", "sec", "2026-11-18", "company_profile.csv", "cik,sic\n0001045810,3674\n")
    write_ref(tmp_path, "2026-11-18", "etf_category.csv",
              "market,symbol,name,asset_class,risk_bucket,leveraged\nus,TLT,iShares 20+ Year Treasury,bond,risky,false\n")
    got = {r.symbol: r.industry_code for r in silver.instrument(spark, raw_root(tmp_path), "us").collect()}
    assert got == {"NVDA": "3674", "TLT": None}


def test_sector_override_beats_prefix(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n"
              "105560,00688996,KB금융지주,KOSPI,64992\n003550,00120021,LG,KOSPI,64992\n")
    write_ref(tmp_path, "2026-11-18", "sector_map.csv", "market,code_prefix,sector\nkr,64,금융\nkr,64992,산업재\n")
    write_ref(tmp_path, "2026-11-18", "sector_override.csv", "market,symbol,sector,name\nkr,105560,금융,KB금융지주\n")
    got = {r.symbol: r.sector for r in silver.instrument(spark, raw_root(tmp_path), "kr").collect()}
    assert got == {"105560": "금융", "003550": "산업재"}


def test_macro_daily_series_from_filename(spark, tmp_path):
    write_raw(tmp_path, "kr", "ecos", "2026-11-18", "usdkrw.csv", "date,value\n2026-11-17,1380.5\n")
    r = silver.macro_daily(spark, raw_root(tmp_path), "kr").collect()[0]
    assert (r.series, str(r.date), r.value) == ("usdkrw", "2026-11-17", 1380.5)


def test_us_symbol_with_dollar(spark, tmp_path):
    # 우선주 파일 BAC$E.csv: 경로의 '$'가 %24로 바뀌어 종목 이름이 어긋나지 않는지 본다
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,BAC$E,Bank of America Pref E,NYSE,False,0000070858,NYSE,1,NYS\n")
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "BAC$E.csv", US_HDR + "20261117,20,1,1,1,10,200\n")
    assert {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "us").collect()} == {"BAC$E"}


def test_kr_etf_price_included(spark, tmp_path):
    # 국내 ETF 일봉은 kis_etf_daily에 국내 주식과 같은 stck_* 열로 있다
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,70000,1,1,1,100,1\n")
    write_raw(tmp_path, "kr", "kis_etf_daily", "2026-11-18", "069500.csv", HDR + "20261117,40000,1,1,1,100,1\n")
    assert {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "kr").collect()} == {"005930", "069500"}
