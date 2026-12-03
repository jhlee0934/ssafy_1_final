from datetime import date

import pytest

from conftest import raw_root, write_raw

import silver

UNIVERSE_US = (
    "market,currency,symbol,name,exchange,is_adr,cik,sec_exchange,assets,excd\n"
    "US,USD,AAPL,Apple,NASDAQ,False,0000320193,Nasdaq,1,NAS\n"
    "US,USD,BRK.A,Berkshire A,NYSE,False,0001067983,NYSE,1,NYS\n"
    "US,USD,BRK.B,Berkshire B,NYSE,False,0001067983,NYSE,1,NYS\n"
)
FACTS = "cik,taxonomy,concept,unit,start,end,val,fy,fp,form,filed,frame,accn\n"
FSC = "basDt,srtnCd,isinCd,itmsNm,mrktCtg,clpr,lstgStCnt,mrktTotAmt\n"


def _rows(df):
    return sorted((r.symbol, r.date, r.shares, r.market_cap, r.source) for r in df.collect())


def test_fsc_rows(spark, tmp_path):
    write_raw(tmp_path, "kr", "fsc_stock", "2026-12-03", "202611.csv",
              FSC + "20261127,005930,KR7005930003,삼성전자,KOSPI,50680,5919637922,300000000000000\n")
    assert _rows(silver.share_count(spark, raw_root(tmp_path), "kr")) == [
        ("005930", date(2026, 11, 27), 5919637922.0, 3e14, "fsc"),
    ]


def test_kis_quote_date_from_filename(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-12-03", "_universe.csv", UNIVERSE_US)
    # 미국 재무 원천은 늘 있다(silver financial_q도 이 파일 없이는 돌지 않는다)
    write_raw(tmp_path, "us", "sec", "2026-12-03", "facts_major.csv", FACTS)
    write_raw(tmp_path, "us", "kis_quote", "2026-12-03", "quote_20261201.csv",
              # session_date가 빈 행(장중에 받은 옛 스냅샷)은 파일 이름 날짜를 쓴다
              "symbol,last,shar,tomv,perx,pbrx,epsx,bpsx,curr,session_date\n"
              "AAPL,280.1,14776353000,1,1,1,1,1,USD,\n"
              "BAC$E,20,,,,,,,USD,\n")
    assert _rows(silver.share_count(spark, raw_root(tmp_path), "us")) == [
        ("AAPL", date(2026, 12, 1), 14776353000.0, pytest.approx(280.1 * 14776353000), "kis_quote"),
    ]


def test_dei_single_ticker_cik_only(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-12-03", "_universe.csv", UNIVERSE_US)
    dei = "dei,EntityCommonStockSharesOutstanding,shares"
    write_raw(tmp_path, "us", "sec", "2026-12-03", "facts_major.csv", FACTS
              + f"0000320193,{dei},,2026-04-18,14900000000,2026,Q2,10-Q,2026-05-01,,a1\n"
              # 같은 end를 두 번 냈으면 늦게 낸 값
              + f"0000320193,{dei},,2026-07-18,14800000000,2026,Q3,10-Q,2026-08-01,,a2\n"
              + f"0000320193,{dei},,2026-07-18,14810000000,2026,Q3,10-Q/A,2026-08-20,,a3\n"
              # 티커가 둘인 CIK는 회사 전체 주식수를 클래스별로 나눌 수 없어 쓰지 않는다
              + f"0001067983,{dei},,2026-07-18,2150000,2026,Q2,10-Q,2026-08-01,,b1\n"
              # 다른 개념은 빠진다
              + "0000320193,us-gaap,NetIncomeLoss,USD,2026-04-01,2026-06-30,1,2026,Q3,10-Q,2026-08-01,,a4\n")
    assert _rows(silver.share_count(spark, raw_root(tmp_path), "us")) == [
        ("AAPL", date(2026, 4, 18), 14900000000.0, None, "dei"),
        ("AAPL", date(2026, 7, 18), 14810000000.0, None, "dei"),
    ]


def test_kis_quote_session_date_wins_over_filename(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-12-03", "_universe.csv", UNIVERSE_US)
    write_raw(tmp_path, "us", "sec", "2026-12-03", "facts_major.csv", FACTS)
    # 가격 0(거래정지 등)은 시가총액을 만들 수 없어 비운다
    write_raw(tmp_path, "us", "kis_quote", "2026-12-03", "quote_20261201.csv",
              "symbol,last,shar,tomv,perx,pbrx,epsx,bpsx,curr,session_date\n"
              "AAPL,354,100,1,1,1,1,1,USD,2026-11-30\n"
              "ZERO,0,100,1,1,1,1,1,USD,2026-11-30\n")
    assert _rows(silver.share_count(spark, raw_root(tmp_path), "us")) == [
        ("AAPL", date(2026, 11, 30), 100.0, 35400.0, "kis_quote"),
        ("ZERO", date(2026, 11, 30), 100.0, None, "kis_quote"),
    ]
