import pandas as pd
import pytest

import kis_prices

CAT_COLS = ["market", "symbol", "name", "asset_class", "risk_bucket", "leveraged", "broad"]


def write_symbols(d, nasdaq, other):
    """nasdaq: [(Symbol, ETF)], other: [(ACT Symbol, Exchange, ETF)]를 Nasdaq Trader 저장 형식으로 쓴다."""
    pd.DataFrame([(s, s, e, "N") for s, e in nasdaq], columns=["Symbol", "Security Name", "ETF", "Test Issue"]).to_csv(
        d / "nasdaqlisted.csv", index=False)
    pd.DataFrame([(s, s, x, e, "N") for s, x, e in other],
                 columns=["ACT Symbol", "Security Name", "Exchange", "ETF", "Test Issue"]).to_csv(
        d / "otherlisted.csv", index=False)


def write_category(path, rows):
    pd.DataFrame([dict(zip(["market", "symbol"], r), name=r[1], asset_class="equity", risk_bucket="risky",
                       leveraged="false", broad="false") for r in rows], columns=CAT_COLS).to_csv(path, index=False)


def test_us_etf_targets_maps_exchange(tmp_path):
    write_symbols(tmp_path, [("TQQQ", "Y")], [("SPY", "P", "Y"), ("DIA", "N", "Y")])
    cat = tmp_path / "cat.csv"
    write_category(cat, [("us", "TQQQ"), ("us", "SPY"), ("us", "DIA"), ("kr", "069500")])
    assert kis_prices.us_etf_targets(cat, tmp_path) == {"TQQQ": "NAS", "SPY": "AMS", "DIA": "NYS"}


def test_us_etf_targets_unknown_symbol_fails(tmp_path):
    write_symbols(tmp_path, [("TQQQ", "Y")], [("SPY", "P", "Y")])
    cat = tmp_path / "cat.csv"
    write_category(cat, [("us", "SPY"), ("us", "ZZZZ")])
    with pytest.raises(SystemExit, match="ZZZZ"):
        kis_prices.us_etf_targets(cat, tmp_path)


def test_us_etf_targets_not_etf_fails(tmp_path):
    write_symbols(tmp_path, [], [("SPY", "P", "Y"), ("AAA", "N", "N")])
    cat = tmp_path / "cat.csv"
    write_category(cat, [("us", "SPY"), ("us", "AAA")])
    with pytest.raises(SystemExit, match="AAA"):
        kis_prices.us_etf_targets(cat, tmp_path)


def test_us_etf_targets_unsupported_exchange_fails(tmp_path):
    # KIS 해외시세 거래소 코드(NAS·NYS·AMS)에 Cboe BZX가 없다
    write_symbols(tmp_path, [], [("SPY", "P", "Y"), ("ARKK", "Z", "Y")])
    cat = tmp_path / "cat.csv"
    write_category(cat, [("us", "SPY"), ("us", "ARKK")])
    with pytest.raises(SystemExit, match="ARKK"):
        kis_prices.us_etf_targets(cat, tmp_path)


def test_category_file_is_well_formed():
    cat = pd.read_csv(kis_prices.ETF_CATEGORY, dtype=str, keep_default_na=False)
    assert list(cat.columns) == CAT_COLS
    assert not cat.duplicated(["market", "symbol"]).any()
    assert set(cat.market) <= {"kr", "us"}
    assert set(cat.asset_class) <= {"equity", "bond", "commodity", "cash", "other"}
    assert set(cat.risk_bucket) <= {"safe", "risky"}
    assert set(cat.leveraged) <= {"true", "false"} and set(cat.broad) <= {"true", "false"}
    # 명세서 3.7: 레버리지·인버스는 늘 위험
    assert (cat.loc[cat.leveraged == "true", "risk_bucket"] == "risky").all()
    assert (cat.loc[cat.broad == "true", "asset_class"] == "equity").all()
    assert cat.loc[cat.market == "kr", "symbol"].str.fullmatch(r"\d{6}").all()
    # 목표 변동성의 지수 ETF와 조정안의 기준 채권 ETF(backend/risk/profiles.py)
    assert {("kr", "069500"), ("us", "SPY"), ("kr", "114260"), ("us", "AGG")} <= set(zip(cat.market, cat.symbol))
