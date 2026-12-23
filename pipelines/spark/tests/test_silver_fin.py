from conftest import raw_root, write_raw

import silver

UNIVERSE_US = (
    "market,currency,symbol,name,exchange,is_adr,cik,sec_exchange,assets,excd\n"
    "US,USD,AAPL,Apple,NASDAQ,False,0000320193,Nasdaq,1,NAS\n"
    "US,USD,BRK.A,Berkshire A,NYSE,False,0001067983,NYSE,1,NYS\n"
    "US,USD,BRK.B,Berkshire B,NYSE,False,0001067983,NYSE,1,NYS\n"
)
EV_KR = "rcept_dt,corp_code,corp_name,stock_code,corp_cls,etype,report_nm,rcept_no,is_correction,listed\n"
FIN_KR = "bsns_year,stock_code,reprt_code,fs_div,account_nm,thstrm_dt,thstrm_amount,currency\n"
FACTS = "cik,taxonomy,concept,unit,start,end,val,fy,fp,form,filed\n"


def test_event_kr_keeps_listed_originals_only(spark, tmp_path):  # Review Focus 5
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "events_dilution.csv", EV_KR
              + "20261110,001,A,005930,Y,cb,전환사채권발행결정,20261110000001,False,True\n"
              + "20261111,001,A,005930,Y,cb,[기재정정]전환사채권발행결정,20261111000002,True,True\n"
              + "20261112,002,B,,E,rights_offering,유상증자결정,20261112000003,False,False\n")
    rows = silver.event(spark, raw_root(tmp_path), "kr").collect()
    assert [(r.symbol, r.event_type, r.source_id) for r in rows] == [("005930", "dilution", "20261110000001")]


def test_event_us_type_mapping(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv", UNIVERSE_US)
    write_raw(tmp_path, "us", "sec", "2026-11-18", "events.csv",
              "cik,form,filing_date,report_date,accession,items,primary_doc,etype\n"
              "0000320193,8-K,2026-11-10,,0000320193-26-000001,4.02,a.htm,non_reliance_restatement\n"
              "0000320193,424B5,2026-11-11,,0000320193-26-000002,,b.htm,offering\n"
              "0000320193,8-K,2026-11-12,,0000320193-26-000003,3.01,c.htm,delisting_notice\n"
              # 한 공시가 유형을 여럿 가지면 us_sec.py가 유형마다 한 줄씩 쓴다. 어느 것도 버리지 않는다.
              "0000320193,8-K,2026-11-13,,0000320193-26-000004,\"3.02,4.01\",d.htm,unregistered_equity\n"
              "0000320193,8-K,2026-11-13,,0000320193-26-000004,\"3.02,4.01\",d.htm,auditor_change\n")
    got = {(r.source_id, r.event_type, r.title) for r in silver.event(spark, raw_root(tmp_path), "us").collect()}
    assert got == {
        ("0000320193-26-000001", "restatement", "8-K 4.02"),
        ("0000320193-26-000002", "dilution", "424B5"),
        ("0000320193-26-000003", "delisting_notice", "8-K 3.01"),
        ("0000320193-26-000004", "dilution", "8-K 3.02,4.01"),
        ("0000320193-26-000004", "auditor_change", "8-K 3.02,4.01"),
    }


def test_financial_q_kr_q4_is_fy_minus_quarters(spark, tmp_path):  # Review Focus 6
    # 분기·반기 보고서의 thstrm_amount는 3개월 값이다. thstrm_dt는 누적 기간이라 끝 날짜만 쓴다.
    rows = [
        ("11013", "CFS", "매출액", "2025.01.01 ~ 2025.03.31", "10"),
        ("11012", "CFS", "매출액", "2025.01.01 ~ 2025.06.30", "20"),
        ("11014", "CFS", "매출액", "2025.01.01 ~ 2025.09.30", "30"),
        ("11011", "CFS", "매출액", "2025.01.01 ~ 2025.12.31", "\"1,000\""),
        ("11014", "CFS", "자산총계", "2025.09.30 현재", "500"),
        ("11011", "CFS", "자산총계", "2025.12.31 현재", "600"),
        # 연결이 있으면 별도는 쓰지 않는다
        ("11011", "OFS", "자산총계", "2025.12.31 현재", "1"),
        ("11011", "CFS", "당기순이익(손실)", "2025.01.01 ~ 2025.12.31", "-"),
    ]
    body = "".join(f"2025,005930,{rc},{fs},{acc},{dt},{v},KRW\n" for rc, fs, acc, dt, v in rows)
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "financials_major.csv", FIN_KR + body)
    got = {str(r.period_end): r for r in silver.financial_q(spark, raw_root(tmp_path), "kr").collect()}
    assert got["2025-12-31"].revenue == 940.0
    assert got["2025-12-31"].assets == 600.0
    assert got["2025-12-31"].net_income is None
    assert got["2025-09-30"].revenue == 30.0


def test_financial_q_kr_fiscal_year_not_december(spark, tmp_path):
    # 6월 결산 회사: reprt_code가 아니라 기간 끝 날짜로 분기 말을 정한다
    rows = [("11013", "2024.07.01 ~ 2024.09.30", "1"), ("11012", "2024.07.01 ~ 2024.12.31", "2"),
            ("11014", "2024.07.01 ~ 2025.03.31", "3"), ("11011", "2024.07.01 ~ 2025.06.30", "10")]
    body = "".join(f"2024,000001,{rc},OFS,매출액,{dt},{v},KRW\n" for rc, dt, v in rows)
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "financials_major.csv", FIN_KR + body)
    got = {str(r.period_end): r.revenue for r in silver.financial_q(spark, raw_root(tmp_path), "kr").collect()}
    assert got == {"2024-09-30": 1.0, "2024-12-31": 2.0, "2025-03-31": 3.0, "2025-06-30": 4.0}


def test_financial_q_kr_fixes_unit_scale_and_drops_foreign_currency(spark, tmp_path):
    # 반기보고서 하나가 금액 전체에 000,000이 붙어 100만 배로 들어온 경우(DART 원천 오류)
    rows = [("11013", "2025.03.31", "100", "10"), ("11012", "2025.06.30", "110000000", "20000000"),
            ("11014", "2025.09.30", "120", "30"), ("11011", "2025.12.31", "130", "100")]
    body = "".join(
        f"2025,000002,{rc},OFS,자산총계,{end} 현재,{a},KRW\n2025,000002,{rc},OFS,매출액,2025.01.01 ~ {end},{r},KRW\n"
        for rc, end, a, r in rows
    )
    # 국내 상장 외국 기업은 원화가 아닌 통화로 낸다. 원화만 남긴다.
    body += "2025,900110,11011,CFS,자산총계,2025.12.31 현재,5,CNY\n"
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "financials_major.csv", FIN_KR + body)
    got = {(r.symbol, str(r.period_end)): r for r in silver.financial_q(spark, raw_root(tmp_path), "kr").collect()}
    assert (got[("000002", "2025-06-30")].assets, got[("000002", "2025-06-30")].revenue) == (110.0, 20.0)
    assert got[("000002", "2025-12-31")].revenue == 40.0
    assert not any(sym == "900110" for sym, _ in got)


def test_financial_q_us_q4_priority_and_latest_filed(spark, tmp_path):  # Review Focus 6
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv", UNIVERSE_US)
    c = "0000320193"
    rows = [
        # 같은 기간이 두 번 공시되면 나중에 낸 값(정정)을 쓴다
        f"{c},us-gaap,Revenues,USD,2023-10-01,2023-12-30,9,2024,Q1,10-Q,2024-02-01",
        f"{c},us-gaap,Revenues,USD,2023-10-01,2023-12-30,10,2025,Q1,10-Q,2025-02-01",
        # 같은 분기를 시작일만 하루 다르게 먼저 낸 값(AIG 2012 같은 경우). 한 분기로 묶여야 한다
        f"{c},us-gaap,Revenues,USD,2023-09-30,2023-12-30,8,2024,Q1,10-Q,2024-01-15",
        f"{c},us-gaap,Revenues,USD,2023-12-31,2024-03-30,20,2024,Q2,10-Q,2024-05-01",
        f"{c},us-gaap,Revenues,USD,2024-03-31,2024-06-29,30,2024,Q3,10-Q,2024-08-01",
        # 반기 누적(6개월)은 분기도 연간도 아니라 쓰지 않는다
        f"{c},us-gaap,Revenues,USD,2023-10-01,2024-03-30,30,2024,Q2,10-Q,2024-05-01",
        f"{c},us-gaap,Revenues,USD,2023-10-01,2024-09-28,100,2024,FY,10-K,2024-11-01",
        # 다음 해 10-K가 연간만 고쳐 냈다(분사 반영 등). 분기는 그대로라 4분기는 최초 공시 값끼리 뺀다.
        f"{c},us-gaap,Revenues,USD,2023-10-01,2024-09-28,50,2025,FY,10-K,2025-11-01",
        # 우선순위가 낮은 계정은 Revenues가 있는 기간에 쓰지 않는다
        f"{c},us-gaap,SalesRevenueNet,USD,2024-03-31,2024-06-29,999,2024,Q3,10-Q,2024-08-01",
        f"{c},us-gaap,Assets,USD,,2024-09-28,500,2024,FY,10-K,2024-11-01",
        # USD가 아닌 단위는 버린다
        f"{c},us-gaap,Assets,EUR,,2024-06-29,7,2024,Q3,10-Q,2024-08-01",
    ]
    write_raw(tmp_path, "us", "sec", "2026-11-18", "facts_major.csv", FACTS + "\n".join(rows) + "\n")
    got = {str(r.period_end): r for r in silver.financial_q(spark, raw_root(tmp_path), "us").collect()}
    assert sorted(got) == ["2023-12-30", "2024-03-30", "2024-06-29", "2024-09-28"]
    assert got["2023-12-30"].revenue == 10.0
    assert got["2024-06-29"].revenue == 30.0
    assert got["2024-06-29"].assets is None
    # 최초 공시 값: 100 − (8 + 20 + 30). 1분기 자체는 가장 늦게 낸 10을 보여 준다.
    # 시작일이 다른 1분기를 따로 세면 분기가 4개가 되어 4분기가 아예 빠진다.
    assert (got["2024-09-28"].revenue, got["2024-09-28"].assets) == (42.0, 500.0)
    assert {r.symbol for r in got.values()} == {"AAPL"}


def test_disclosure_kr_url_and_form(spark, tmp_path):
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "disclosures_AB.csv",
              "corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_no,flr_nm,rcept_dt,rm\n"
              "001,A,005930,Y,[기재정정]분기보고서 (2026.09),20261114000123,A,20261114,\n"
              "002,B,,E,사업보고서 (2025.12),20261114000124,B,20261114,\n")
    rows = silver.disclosure(spark, raw_root(tmp_path), "kr").collect()
    assert len(rows) == 1
    r = rows[0]
    assert (r.form, r.title, r.source_id, str(r.filed_at)) == (
        "분기보고서", "[기재정정]분기보고서 (2026.09)", "20261114000123", "2026-11-14")
    assert r.url == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261114000123"


def test_disclosure_us_url_and_every_ticker(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv", UNIVERSE_US)
    write_raw(tmp_path, "us", "sec", "2026-11-18", "filings.csv",
              "cik,form,filing_date,report_date,accession,items,primary_doc\n"
              "0001067983,8-K,2026-11-02,2026-11-02,0001067983-26-000045,\"7.01,9.01\",brk8k.htm\n")
    rows = sorted(silver.disclosure(spark, raw_root(tmp_path), "us").collect(), key=lambda r: r.symbol)
    # 한 CIK의 티커마다 행을 만든다(batch_disclosure 키가 (종목, source_id))
    assert [r.symbol for r in rows] == ["BRK.A", "BRK.B"]
    assert rows[0].title == "8-K 7.01,9.01"
    assert rows[0].url == "https://www.sec.gov/Archives/edgar/data/1067983/000106798326000045/brk8k.htm"


UNIVERSE_US2 = UNIVERSE_US + (
    "US,USD,XOM,ExxonMobil Holdings,NYSE,False,0002115436,NYSE,1,NYS\n"
    "US,USD,JPM,JPMorgan,NYSE,False,0000019617,NYSE,1,NYS\n"
    "US,USD,TSM,TSMC,NYSE,False,0001046179,NYSE,1,NYS\n"
)
PRETAX = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
QUARTERS = [("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"),
            ("2024-10-01", "2024-12-31"), ("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"),
            ("2025-07-01", "2025-09-30")]


def _fin_us(spark, tmp_path, rows):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv", UNIVERSE_US2)
    write_raw(tmp_path, "us", "sec", "2026-11-18", "facts_major.csv", FACTS + "\n".join(rows) + "\n")


def test_op_income_falls_back_to_pretax(spark, tmp_path):
    # 명세서 2.3: 은행처럼 영업이익 태그가 없는 회사는 세전이익을 쓴다. 둘 다 있으면 영업이익이다
    s, e = QUARTERS[0]
    _fin_us(spark, tmp_path, [
        f"0000019617,us-gaap,{PRETAX},USD,{s},{e},7,2024,Q1,10-Q,2024-05-01",
        f"0000320193,us-gaap,OperatingIncomeLoss,USD,{s},{e},5,2024,Q1,10-Q,2024-05-01",
        f"0000320193,us-gaap,{PRETAX},USD,{s},{e},6,2024,Q1,10-Q,2024-05-01",
    ])
    got = {r.symbol: r.op_income for r in silver.financial_q(spark, raw_root(tmp_path), "us").collect()}
    assert got == {"JPM": 7.0, "AAPL": 5.0}


def test_cik_alias_fills_history(spark, tmp_path):
    # 명세서 2.2: XOM은 2025년 지주회사로 바뀌며 CIK가 새로 생겼다. 새 CIK의 첫 기간보다 이른 기간만 옛 CIK 값을 쓴다
    old = [f"0000034088,us-gaap,Revenues,USD,{s},{e},{k + 1},2024,Q,10-Q,{e}" for k, (s, e) in enumerate(QUARTERS)]
    new = [f"0002115436,us-gaap,Revenues,USD,{s},{e},{100 + k},2025,Q,10-Q,2025-11-01"
           for k, (s, e) in enumerate(QUARTERS[5:])]
    _fin_us(spark, tmp_path, old + new)
    got = {str(r.period_end): r.revenue for r in silver.financial_q(spark, raw_root(tmp_path), "us").collect()
           if r.symbol == "XOM"}
    assert got == {"2024-03-31": 1.0, "2024-06-30": 2.0, "2024-09-30": 3.0, "2024-12-31": 4.0, "2025-03-31": 5.0,
                   "2025-06-30": 100.0, "2025-09-30": 101.0}


def test_financial_fy_keeps_annual_flows(spark, tmp_path):
    # 20-F 발행사는 분기 손익을 내지 않아 분기 표에 손익이 없다. 연간 손익은 따로 남긴다(명세서 3.9 연간 대체)
    _fin_us(spark, tmp_path, [
        "0001046179,ifrs-full,Revenue,USD,2024-01-01,2024-12-31,90,2024,FY,20-F,2025-04-01",
        "0001046179,ifrs-full,ProfitLossFromOperatingActivities,USD,2024-01-01,2024-12-31,40,2024,FY,20-F,2025-04-01",
        "0001046179,ifrs-full,Assets,USD,,2024-12-31,500,2024,FY,20-F,2025-04-01",
    ])
    q = [r for r in silver.financial_q(spark, raw_root(tmp_path), "us").collect() if r.symbol == "TSM"]
    assert [(str(r.period_end), r.revenue, r.assets) for r in q] == [("2024-12-31", None, 500.0)]
    fy = silver.financial_fy(spark, raw_root(tmp_path), "us").collect()
    assert [(r.symbol, str(r.period_end), r.revenue, r.op_income) for r in fy] == [("TSM", "2024-12-31", 90.0, 40.0)]


def test_more_fallback_tags(spark, tmp_path):
    # CVX·DE·WELL은 세전이익을 지분법 손익 앞 태그로, JPM은 매출을 이자비용 차감 순영업수익으로 낸다
    s, e = QUARTERS[0]
    eq = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"
    _fin_us(spark, tmp_path, [
        f"0000019617,us-gaap,RevenuesNetOfInterestExpense,USD,{s},{e},40,2024,Q1,10-Q,2024-05-01",
        f"0000320193,us-gaap,{eq},USD,{s},{e},6,2024,Q1,10-Q,2024-05-01",
        f"0000320193,us-gaap,{PRETAX},USD,{s},{e},7,2024,Q1,10-Q,2024-05-01",
    ])
    got = {r.symbol: (r.revenue, r.op_income) for r in silver.financial_q(spark, raw_root(tmp_path), "us").collect()}
    assert got["JPM"][0] == 40.0
    # 세전이익 태그가 둘 다 있으면 먼저 넣은 쪽(비지배지분 포함 세전이익)을 쓴다
    assert got["AAPL"][1] == 7.0
