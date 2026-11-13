"""미국 종목 마스터: Nasdaq Trader 공식 심볼 디렉터리 + SEC 티커·CIK 매핑.

- nasdaqlisted.txt : 나스닥 상장 종목 (ETF·테스트 종목 구분 포함)
- otherlisted.txt  : NYSE·NYSE American·NYSE Arca·Cboe 등 상장 종목
- company_tickers_exchange.json : SEC의 티커 ↔ CIK ↔ 거래소 매핑

출력: data/raw/us/symbols/universe.csv  (보통주 후보 + CIK)
"""
from __future__ import annotations

import io
import re

import pandas as pd

from common import load_env, log, raw_dir, session, write_meta

OUT = raw_dir("us", "symbols")
EXCH = {"A": "NYSE American", "N": "NYSE", "P": "NYSE Arca", "Z": "Cboe BZX", "V": "IEX"}
# 보통주가 아닌 증권을 이름으로 거른다
NON_COMMON = re.compile(r"\b(?:Warrants?|Units?|Rights?|Preferred|Depositary Shares|Notes? due|"
                        r"Debentures?|Trust Preferred|Subordinated|% )", re.I)


def read_pipe(text: str) -> pd.DataFrame:
    lines = [l for l in text.splitlines() if not l.startswith("File Creation Time")]
    return pd.read_csv(io.StringIO("\n".join(lines)), sep="|", dtype=str, keep_default_na=False)  # 티커 NA 보존


def main() -> None:
    s = session()
    nas = read_pipe(s.get("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt", timeout=60).text)
    oth = read_pipe(s.get("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", timeout=60).text)
    nas.to_csv(OUT / "nasdaqlisted.csv", index=False)
    oth.to_csv(OUT / "otherlisted.csv", index=False)

    a = pd.DataFrame({"symbol": nas["Symbol"], "name": nas["Security Name"], "exchange": "NASDAQ",
                      "etf": nas["ETF"], "test": nas["Test Issue"]})
    b = pd.DataFrame({"symbol": oth["ACT Symbol"], "name": oth["Security Name"],
                      "exchange": oth["Exchange"].map(EXCH).fillna(oth["Exchange"]),
                      "etf": oth["ETF"], "test": oth["Test Issue"]})
    allsym = pd.concat([a, b], ignore_index=True)
    common = allsym[(allsym["etf"] == "N") & (allsym["test"] == "N")
                    & ~allsym["name"].str.contains(NON_COMMON, na=False)].copy()
    common["is_adr"] = common["name"].str.contains(r"ADS|American Depositary|ADR", case=False, na=False)

    ua = load_env().get("SEC_USER_AGENT")
    sec = session({"User-Agent": ua}).get("https://www.sec.gov/files/company_tickers_exchange.json", timeout=60).json()
    sec_df = pd.DataFrame(sec["data"], columns=sec["fields"]).rename(columns={"ticker": "symbol", "exchange": "sec_exchange"})
    sec_df["cik"] = sec_df["cik"].astype(int).map(lambda x: f"{x:010d}")
    sec_df.to_csv(OUT / "sec_company_tickers.csv", index=False)

    # 표기 차이 보정: Nasdaq Trader는 BRK.B, SEC는 BRK-B
    common["sec_symbol"] = common["symbol"].str.replace(".", "-", regex=False)
    uni = common.merge(sec_df[["symbol", "cik", "sec_exchange"]].rename(columns={"symbol": "sec_symbol"}),
                       on="sec_symbol", how="left")
    uni["market"] = "US"
    uni["currency"] = "USD"
    uni = uni[["market", "currency", "symbol", "name", "exchange", "is_adr", "cik", "sec_exchange"]]
    uni.to_csv(OUT / "universe.csv", index=False)

    info = {"source": "Nasdaq Trader Symbol Directory + SEC company_tickers_exchange",
            "all_listed": len(allsym), "common_candidates": len(uni),
            "with_cik": int(uni["cik"].notna().sum()), "adr": int(uni["is_adr"].sum()),
            "by_exchange": uni["exchange"].value_counts().to_dict()}
    write_meta("us", "symbols", info)
    log(f"미국 상장 {len(allsym)}개 → 보통주 후보 {len(uni)}개 (CIK 매칭 {info['with_cik']}개) {info['by_exchange']}")


if __name__ == "__main__":
    main()
