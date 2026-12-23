import etf_holdings

XML = b"""<?xml version="1.0"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport">
  <headerData><seriesClassInfo><seriesId>S000004362</seriesId></seriesClassInfo></headerData>
  <formData>
    <genInfo><repPdDate>2026-08-31</repPdDate></genInfo>
    <invstOrSecs>
      <invstOrSec>
        <name>APPLE INC</name><cusip>037833100</cusip>
        <identifiers><isin value="US0378331005"/><ticker value="AAPL"/></identifiers>
        <balance>10.0</balance><valUSD>2000.0</valUSD><pctVal>1.5</pctVal><assetCat>EC</assetCat>
      </invstOrSec>
      <invstOrSec>
        <name>US TREASURY</name><cusip>912828XX0</cusip>
        <identifiers><isin value="US912828XX00"/></identifiers>
        <pctVal>0.25</pctVal><assetCat>DBT</assetCat>
      </invstOrSec>
    </invstOrSecs>
  </formData>
</edgarSubmission>"""


def test_parse_nport():
    series, period, df = etf_holdings._parse_nport(XML)
    assert (series, period) == ("S000004362", "2026-08-31")
    # 태그가 빠진 보유 종목이 있어도 열은 고정 목록 그대로다
    assert list(df.columns) == etf_holdings.NPORT_COLUMNS
    assert df["isin"].tolist() == ["US0378331005", "US912828XX00"]
    assert df["ticker"].iloc[0] == "AAPL" and df["ticker"].isna().iloc[1]
    assert etf_holdings._weight_sum(df) == 1.75
