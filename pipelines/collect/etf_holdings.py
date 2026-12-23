"""ETF 구성종목과 비중 (etf_category.csv의 주식 ETF, 인버스 제외).

사용법:
    python etf_holdings.py kr     # 국내: KIS ETF 구성종목시세. 국내 상장 종목만, 비중 상위 30종목까지 온다
    python etf_holdings.py us     # 미국: SEC N-PORT 최신 분기 공시의 보유 종목 전체
    python etf_holdings.py all

출력: data/raw/{kr,us}/etf_holdings/{YYYYMMDD}/{ETF}.csv와 같은 폴더의 _meta.json
    받은 날짜(KST)별 스냅샷이다. 리밸런싱 전후를 비교하려고 쌓는다(monthly_etf DAG가 월말마다 부른다).
    같은 날 다시 돌리면 그날 폴더를 덮어쓴다. ETF가 하나라도 실패하면 메타를 남긴 뒤 종료 코드 1로 끝난다(Airflow 재시도).
    weight_pct는 ETF 순자산 대비 %다. 국내는 받은 30종목의 합이 100보다 작을 수 있다(_meta.json의 weight_sum).
    국내 해외주식 ETF(TIGER 미국S&P500·나스닥100)는 KIS가 해외 종목을 주지 않아 빈 파일이다(_meta.json의 total_count와 비교).
    미국은 증권대여 담보 재투자(assetCat=STIV)·파생상품이 함께 있어 합이 100을 넘거나 음수 비중이 있다.
    미국은 N-PORT 기준일(period_end)의 값이라 공시 지연으로 2~3개월 전 구성이다.
    레버리지 ETF의 비중은 노출이 아니다(스왑은 평가손익만, 국내 선물은 빠진다).
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from common import RateLimiter, load_env, log, raw_dir, session, write_meta

# kis_prices.ETF_CATEGORY를 가져오면 kis_prices가 kis를 불러와 us 모드도 KIS 설정에 묶인다
ETF_CATEGORY = Path(__file__).with_name("etf_category.csv")

SOURCE = "etf_holdings"


def _today():
    # 컨테이너 시계는 UTC라 KST 오전에 돌리면 전날이 된다
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def _snapshot() -> str:
    # 국내 구성은 그날 값이라 과거를 다시 받을 수 없다. 날짜 폴더로 쌓아 덮어쓰지 않는다
    return f"{SOURCE}/{_today():%Y%m%d}"


# 주식 ETF 중 주식 없이 선물 매도·스왑만 들고 있는 인버스 ETF. 분류표에 인버스 표시가 없어 따로 적는다
INVERSE = {"114800", "252670", "SQQQ"}


def _etfs(market: str) -> list[str]:
    """주식으로 구성된 ETF만. 채권·현금성·원자재(asset_class가 equity가 아님)와 인버스는 뺀다."""
    cat = pd.read_csv(ETF_CATEGORY, dtype=str, keep_default_na=False)
    rows = cat[(cat["market"] == market) & (cat["asset_class"] == "equity") & ~cat["symbol"].isin(INVERSE)]
    return rows["symbol"].tolist()


def _out(market: str, snap: str):
    out = raw_dir(market, snap)
    # 같은 날 다시 돌리면 그날 폴더를 통째로 다시 쓴다. 대상에서 빠진 ETF 파일이 남지 않게 먼저 지운다
    for f in out.glob("*"):
        f.unlink()
    return out


def _weight_sum(df: pd.DataFrame) -> float:
    # 빈 값·이상한 값 하나로 시장 전체가 멈추지 않게 숫자가 아니면 빼고 더한다
    return round(float(pd.to_numeric(df["weight_pct"], errors="coerce").sum()), 2)


def kr() -> list[str]:
    # us 모드는 KIS가 필요 없다. kis는 import할 때 .env를 읽고 세션을 만든다
    import kis

    snap = _snapshot()
    out = _out("kr", snap)
    info, fails = {}, []
    for code in _etfs("kr"):
        try:
            head, rows = kis.kr_etf_components(code)
        except Exception as e:  # 한 ETF 실패로 전체를 멈추지 않는다
            log(f"  {code} 실패: {e}")
            fails.append(code)
            continue
        df = pd.DataFrame([{
            "code": r.get("stck_shrn_iscd"), "name": r.get("hts_kor_isnm"),
            "weight_pct": r.get("etf_cnfg_issu_rlim"),
            # 설정단위(CU) 1개에 든 주식 수와 그 평가금액(원)
            "cu_shares": r.get("etf_cu_unit_scrt_cnt"), "cu_value": r.get("etf_cnfg_issu_avls"),
        } for r in rows], columns=["code", "name", "weight_pct", "cu_shares", "cu_value"])
        df.to_csv(out / f"{code}.csv", index=False, encoding="utf-8")
        wsum = _weight_sum(df)
        info[code] = {"total_count": int(head.get("etf_cnfg_issu_cnt") or 0), "rows": len(df), "weight_sum": wsum}
        log(f"  {code}: {len(df)}/{info[code]['total_count']}종목, 비중 합 {wsum}%")
    write_meta("kr", snap, {"source": "KIS ETF 구성종목시세(FHKST121600C0), 비중 상위 30종목까지",
                              "etfs": info, "failed": fails})
    return fails


# N-PORT XML 태그에서 남길 값 (원천 이름 그대로)
NPORT_FIELDS = ["name", "title", "cusip", "assetCat", "issuerCat", "invCountry", "curCd",
                "balance", "units", "valUSD", "pctVal", "payoffProfile"]
# 보유 종목마다 있는 태그가 달라 열을 고정한다. 안 그러면 파일마다 열 순서·구성이 달라진다
NPORT_COLUMNS = ["name", "title", "cusip", "isin", "ticker", "assetCat", "issuerCat", "invCountry", "curCd",
                 "balance", "units", "valUSD", "weight_pct", "payoffProfile"]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_nport(xml: bytes) -> tuple[str, str, pd.DataFrame]:
    """(seriesId, 기준일, 보유 종목) — 기준일은 repPdDate."""
    root = ET.fromstring(xml)
    series = period = ""
    rows = []
    for e in root.iter():
        t = _local(e.tag)
        if t == "seriesId":
            series = (e.text or "").strip()
        elif t == "repPdDate":
            period = (e.text or "").strip()
        elif t == "invstOrSec":
            r = {}
            for c in e:
                k = _local(c.tag)
                if k in NPORT_FIELDS:
                    r[k] = (c.text or "").strip()
                elif k == "identifiers":
                    # isin·ticker는 값이 속성으로 온다. 없는 보유 종목도 많다
                    for g in c:
                        if _local(g.tag) in ("isin", "ticker"):
                            r[_local(g.tag)] = g.get("value", "")
            rows.append(r)
    df = pd.DataFrame(rows).rename(columns={"pctVal": "weight_pct"}).reindex(columns=NPORT_COLUMNS)
    return series, period, df


def us() -> list[str]:
    ua = load_env().get("SEC_USER_AGENT", "")
    if not ua:
        sys.exit("SEC_USER_AGENT가 .env에 없습니다.")
    s = session({"User-Agent": ua})
    rl = RateLimiter(per_sec=5)  # SEC 한도 10회/초보다 낮게

    def get(url, **kw):
        rl.wait()
        r = s.get(url, timeout=120, **kw)
        r.raise_for_status()
        return r

    # 티커 → (CIK, 시리즈 ID). 등록 투자회사(40-Act)만 들어 있다
    mf = {row[3]: (row[0], row[1]) for row in get("https://www.sec.gov/files/company_tickers_mf.json").json()["data"]}
    snap = _snapshot()
    out = _out("us", snap)
    info, skipped, fails = {}, {}, []
    today = _today()
    start = (today - timedelta(days=400)).isoformat()
    for sym in _etfs("us"):
        if sym not in mf:
            # SPY는 UIT라 N-PORT를 내지 않는다
            skipped[sym] = "SEC 투자회사 티커 목록에 없음(UIT라 N-PORT 미제출)"
            log(f"  {sym}: 건너뜀 ({skipped[sym]})")
            continue
        _, series = mf[sym]
        try:
            # 신탁 하나가 시리즈 수백 개의 N-PORT를 내므로 전문검색으로 시리즈 ID가 든 공시만 찾는다
            hits = get("https://efts.sec.gov/LATEST/search-index", params={
                "q": f'"{series}"', "forms": "NPORT-P", "dateRange": "custom",
                "startdt": start, "enddt": today.isoformat()}).json()["hits"]["hits"]
            if not hits:
                raise RuntimeError("최근 400일 NPORT-P 없음")
            src = max(hits, key=lambda h: (h["_source"].get("period_ending", ""), h["_source"].get("file_date", "")))
            acc, doc = src["_id"].split(":")
            cik = int(src["_source"]["ciks"][0])
            xml = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}").content
            got_series, period, df = _parse_nport(xml)
            if got_series != series:
                raise RuntimeError(f"시리즈 불일치: {got_series} != {series}")
        except Exception as e:  # 한 ETF 실패로 전체를 멈추지 않는다
            log(f"  {sym} 실패: {e}")
            fails.append(sym)
            continue
        df.to_csv(out / f"{sym}.csv", index=False, encoding="utf-8")
        wsum = _weight_sum(df)
        info[sym] = {"series_id": series, "accession": acc, "period_end": period,
                     "filed": src["_source"].get("file_date"), "rows": len(df), "weight_sum": wsum}
        log(f"  {sym}: {len(df)}건, 기준일 {period}, 비중 합 {wsum}%")
    write_meta("us", snap, {"source": "SEC EDGAR N-PORT(NPORT-P) 최신 기준일", "etfs": info,
                              "skipped": skipped, "failed": fails})
    return fails


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    if arg not in ("kr", "us", "all"):
        sys.exit(__doc__)
    fails = []
    if arg in ("kr", "all"):
        log("국내 ETF 구성종목")
        fails += kr()
    if arg in ("us", "all"):
        log("미국 ETF 보유 종목(N-PORT)")
        fails += us()
    # 실패를 삼키면 Airflow가 재시도하지 않아 다시 받을 수 없는 그달 국내 스냅샷을 잃는다
    if fails:
        sys.exit(f"실패 {len(fails)}건: {fails}")
