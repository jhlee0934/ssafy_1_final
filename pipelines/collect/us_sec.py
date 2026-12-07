"""SEC EDGAR 벌크 데이터: 재무(companyfacts)·공시 이력(submissions).

SEC 공정 접근 규정: User-Agent에 연락처 필수, 초당 10회 이하. 벌크 zip 2개만 받으므로 호출은 몇 번뿐이다.

출력 (data/raw/us/sec/):
  companyfacts.zip, submissions.zip   원본 (데이터 레이크 보관)
  facts_major.csv.gz                  보통주 후보 종목의 주요 재무 계정 (long 형식)
  company_profile.csv                 SIC 업종, 결산월, 법인 소재지 등
  filings.csv.gz                      2015년 이후 주요 서류 목록
  events.csv                          위험 이벤트로 쓸 서류 (증자·상장폐지 경고 등)

사용법: python us_sec.py [download|facts|filings|all|daily]
  daily: submissions.zip만 다시 받고 filings를 만든다(daily_us DAG). 재무(companyfacts.zip)는 받지 않는다.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pandas as pd

from common import load_env, log, raw_dir, session, write_meta

OUT = raw_dir("us", "sec")
UA = load_env().get("SEC_USER_AGENT", "")
BULK = {
    "companyfacts.zip": "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip",
    "submissions.zip": "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip",
}

CONCEPTS = {
    "us-gaap": [
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense", "OperatingIncomeLoss",
        # 은행·보험처럼 영업이익을 내지 않는 회사의 대체 값(명세서 2.3 우선순위 맨 뒤). 회사마다 세전이익 태그가 둘로 갈린다
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments", "NetIncomeLoss", "Assets", "Liabilities", "StockholdersEquity",
        "LiabilitiesAndStockholdersEquity", "EarningsPerShareDiluted",
        "CashAndCashEquivalentsAtCarryingValue", "LongTermDebt",
    ],
    "ifrs-full": ["Revenue", "ProfitLossFromOperatingActivities", "ProfitLoss", "Assets", "Liabilities", "Equity"],
    "dei": ["EntityCommonStockSharesOutstanding"],
}
# 명세서 2.2: 회사 재편으로 CIK가 바뀐 종목의 옛 CIK. silver가 새 CIK의 첫 기간보다 이른 기간에 쓴다
CIK_ALIAS = Path(__file__).with_name("sec_cik_alias.csv")
FACT_FORMS = {"10-K", "10-Q", "20-F", "40-F", "10-K/A", "10-Q/A", "20-F/A"}

FILING_FORMS = {"10-K", "10-Q", "8-K", "20-F", "40-F", "6-K", "S-1", "S-3", "S-3ASR", "F-1", "F-3",
                "424B1", "424B2", "424B3", "424B4", "424B5", "SC 13D", "NT 10-K", "NT 10-Q", "25-NSE"}
# 국내 '희석성 공시'에 대응하는 미국 이벤트
EVENT_RULES = [
    # 424B2는 은행 구조화채권, 424B3는 재매도·계속공모 위주라 희석성 증자 신호에서 뺀다
    ("offering", lambda f, it: f in {"424B1", "424B4", "424B5"}),
    ("shelf", lambda f, it: f in {"S-3", "S-3ASR", "F-3"}),
    ("unregistered_equity", lambda f, it: f == "8-K" and "3.02" in it),
    ("delisting_notice", lambda f, it: (f == "8-K" and "3.01" in it) or f == "25-NSE"),
    ("bankruptcy", lambda f, it: f == "8-K" and "1.03" in it),
    ("non_reliance_restatement", lambda f, it: f == "8-K" and "4.02" in it),
    ("auditor_change", lambda f, it: f == "8-K" and "4.01" in it),
    ("late_filing", lambda f, it: f in {"NT 10-K", "NT 10-Q"}),
]


def download(names: list[str] = list(BULK)) -> None:
    s = session({"User-Agent": UA})
    for name in names:
        url, dst = BULK[name], OUT / name
        r = s.head(url, timeout=30)
        size = int(r.headers.get("content-length", 0))
        if dst.exists() and dst.stat().st_size == size:
            log(f"{name} 이미 있음 ({size / 1e9:.2f} GB)")
            continue
        log(f"{name} 내려받는 중 ({size / 1e9:.2f} GB)")
        with s.get(url, stream=True, timeout=120) as resp, open(dst.with_suffix(".part"), "wb") as fh:
            resp.raise_for_status()
            done = 0
            for chunk in resp.iter_content(chunk_size=1 << 22):
                fh.write(chunk)
                done += len(chunk)
                if done // (1 << 28) != (done - len(chunk)) // (1 << 28):
                    log(f"  {name} {done / 1e9:.2f}/{size / 1e9:.2f} GB")
        dst.with_suffix(".part").replace(dst)
    write_meta("us", "sec", {"bulk": {n: (OUT / n).stat().st_size for n in BULK if (OUT / n).exists()}})


def universe_ciks() -> set[str]:
    uni = pd.read_csv(raw_dir("us", "symbols") / "universe.csv", dtype=str)
    return set(uni["cik"].dropna())


def fact_ciks(universe: set[str]) -> set[str]:
    """재무를 받을 CIK: 유니버스와, 유니버스에 있는 새 CIK의 옛 CIK."""
    alias = pd.read_csv(CIK_ALIAS, dtype=str)
    return universe | set(alias.loc[alias["cik"].isin(universe), "old_cik"])


def facts() -> None:
    ciks = fact_ciks(universe_ciks())
    rows, n = [], 0
    with zipfile.ZipFile(OUT / "companyfacts.zip") as z:
        for name in z.namelist():
            cik = name.removeprefix("CIK").removesuffix(".json")
            if cik not in ciks:
                continue
            j = json.loads(z.read(name))
            n += 1
            for tax, concepts in CONCEPTS.items():
                block = j.get("facts", {}).get(tax, {})
                for c in concepts:
                    for unit, items in block.get(c, {}).get("units", {}).items():
                        for it in items:
                            if it.get("form") in FACT_FORMS and it.get("end", "") >= "2012-01-01":
                                rows.append((cik, tax, c, unit, it.get("start"), it["end"], it["val"],
                                             it.get("fy"), it.get("fp"), it["form"], it.get("filed"),
                                             it.get("frame"), it.get("accn")))
            if n % 1000 == 0:
                log(f"재무 {n}개사 처리, {len(rows):,}행")
    df = pd.DataFrame(rows, columns=["cik", "taxonomy", "concept", "unit", "start", "end", "val", "fy", "fp",
                                     "form", "filed", "frame", "accn"])
    df.to_csv(OUT / "facts_major.csv.gz", index=False, compression="gzip")
    write_meta("us", "sec", {"facts": {"companies": n, "rows": len(df),
                                        "concept_counts": df["concept"].value_counts().to_dict()}})
    log(f"재무 완료: {n}개사 {len(df):,}행")


def filings() -> None:
    ciks = universe_ciks()
    prof, rows = [], []
    with zipfile.ZipFile(OUT / "submissions.zip") as z:
        names = [nm for nm in z.namelist() if "-submissions-" not in nm]
        for i, name in enumerate(names, 1):
            cik = name.removeprefix("CIK").removesuffix(".json")
            if cik not in ciks:
                continue
            j = json.loads(z.read(name))
            prof.append({"cik": cik, "name": j.get("name"), "tickers": "|".join(j.get("tickers", [])),
                         "exchanges": "|".join(x or "" for x in j.get("exchanges", [])),
                         "sic": j.get("sic"), "sic_desc": j.get("sicDescription"),
                         "category": j.get("category"), "fiscal_year_end": j.get("fiscalYearEnd"),
                         "state_inc": j.get("stateOfIncorporation"),
                         "country": (j.get("addresses", {}).get("business", {}) or {}).get("stateOrCountryDescription")})
            r = j.get("filings", {}).get("recent", {})
            for k in range(len(r.get("form", []))):
                form, fdate = r["form"][k], r["filingDate"][k]
                if form in FILING_FORMS and fdate >= "2015-01-01":
                    rows.append((cik, form, fdate, r["reportDate"][k], r["accessionNumber"][k],
                                 r.get("items", [""] * (k + 1))[k], r["primaryDocument"][k]))
            if i % 20000 == 0:
                log(f"공시 이력 {i}/{len(names)} 파일 확인")
    pd.DataFrame(prof).to_csv(OUT / "company_profile.csv", index=False)
    fl = pd.DataFrame(rows, columns=["cik", "form", "filing_date", "report_date", "accession", "items", "primary_doc"])
    fl.to_csv(OUT / "filings.csv.gz", index=False, compression="gzip")

    ev = []
    for f, it, idx in zip(fl["form"], fl["items"].fillna(""), fl.index):
        for etype, rule in EVENT_RULES:
            if rule(f, it):
                ev.append((idx, etype))
    evdf = fl.loc[[i for i, _ in ev]].assign(etype=[e for _, e in ev]).sort_values("filing_date")
    evdf.to_csv(OUT / "events.csv", index=False)
    write_meta("us", "sec", {"filings": {"companies": len(prof), "rows": len(fl),
                                          "first": fl["filing_date"].min(), "last": fl["filing_date"].max(),
                                          "form_counts": fl["form"].value_counts().head(20).to_dict()},
                              "events": evdf["etype"].value_counts().to_dict()})
    log(f"공시 이력 완료: {len(prof)}개사 {len(fl):,}건, 이벤트 {evdf['etype'].value_counts().to_dict()}")


if __name__ == "__main__":
    if not UA:
        sys.exit("SEC_USER_AGENT가 .env에 없습니다.")
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    # SEC가 벌크 zip을 매일 새로 만들어 크기가 바뀌므로, download는 둘 다 매일 다시 받는다(약 3GB).
    # 재무는 분기마다면 충분해 daily는 공시 이력 zip만 받는다.
    if what == "daily":
        download(["submissions.zip"])
        filings()
    if what in ("download", "all"):
        download()
    if what in ("facts", "all"):
        facts()
    if what in ("filings", "all"):
        filings()
