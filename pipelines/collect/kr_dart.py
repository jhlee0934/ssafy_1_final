"""DART Open API: 기업 목록·기업개황, 공시 목록, 분기 재무(주요계정).

사용법:
    python kr_dart.py corps         # 고유번호 목록 + 상장사 기업개황(시장·업종)
    python kr_dart.py disclosures   # 정기공시(A)·주요사항보고(B) 목록 2015~
    python kr_dart.py financials    # 다중회사 주요계정 2015~ (분기·반기·사업보고서)
    python kr_dart.py events        # 받은 공시로 희석성 이벤트 표만 다시 만들기 (API 호출 없음)
    python kr_dart.py all

일일 호출 한도(20,000회) 안에서 돌도록 초당 호출을 제한하고, 이미 받은 조각은 건너뛴다.
"""
from __future__ import annotations

import io
import re
import sys
import time
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree as ET

import pandas as pd

from common import RateLimiter, get_with_key, load_env, log, raw_dir, session, write_meta

API = "https://opendart.fss.or.kr/api"
OUT = raw_dir("kr", "dart")
KEY = load_env().get("DART_API_KEY", "")
S = session()
RL = RateLimiter(per_sec=6)

# 이벤트 갈래: 주주에게 불리한 희석성 공시 (무상증자는 제외)
EVENT_PATTERNS = {
    "rights_offering": r"유상증자결정",
    "cb": r"전환사채권발행결정",
    "bw": r"신주인수권부사채권발행결정",
    "eb": r"교환사채권발행결정",
}


class DartError(RuntimeError):
    pass


def call(path: str, **params) -> dict:
    RL.wait()
    r = get_with_key(S, f"{API}/{path}", {"crtfc_key": KEY, **params}, KEY, timeout=60)
    j = r.json()
    status = j.get("status")
    if status == "020":  # 요청 제한 초과
        raise DartError("DART 일일/분당 호출 한도 초과(020). 내일 다시 실행하면 이어서 받습니다.")
    if status not in ("000", "013"):  # 013 = 조회된 데이터 없음
        raise DartError(f"{path} {status} {j.get('message')}")
    return j


# ---------------------------------------------------------------- corps
def corps() -> pd.DataFrame:
    RL.wait()
    r = get_with_key(S, f"{API}/corpCode.xml", {"crtfc_key": KEY}, KEY, timeout=120)
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        xml = z.read(z.namelist()[0])
    rows = [{c.tag: (c.text or "").strip() for c in el} for el in ET.fromstring(xml).iter("list")]
    allc = pd.DataFrame(rows)
    allc.to_csv(OUT / "corp_codes_all.csv", index=False)
    listed = allc[allc["stock_code"].str.len() == 6].copy()
    log(f"고유번호 {len(allc)}개 중 종목코드 보유 {len(listed)}개")

    info_path = OUT / "company_info.csv"
    done = pd.read_csv(info_path, dtype=str) if info_path.exists() else pd.DataFrame()
    have = set(done.get("corp_code", []))
    new_rows = []
    todo = [c for c in listed["corp_code"] if c not in have]
    for i, code in enumerate(todo, 1):
        j = call("company.json", corp_code=code)
        if j.get("status") == "000":
            new_rows.append({k: j.get(k, "") for k in (
                "corp_code", "corp_name", "corp_name_eng", "stock_name", "stock_code", "corp_cls",
                "induty_code", "est_dt", "acc_mt", "jurir_no", "bizr_no", "hm_url")})
        if i % 500 == 0 or i == len(todo):
            pd.concat([done, pd.DataFrame(new_rows)]).to_csv(info_path, index=False)
            log(f"기업개황 {i}/{len(todo)}")
    info = pd.read_csv(info_path, dtype=str)
    cls = info["corp_cls"].value_counts().to_dict()
    write_meta("kr", "dart", {"corps": {"all": len(allc), "with_stock_code": len(listed),
                                         "company_info": len(info), "corp_cls": cls}})
    log(f"시장 구분: {cls}  (Y=코스피, K=코스닥, N=코넥스, E=기타)")
    return info


# ---------------------------------------------------------------- disclosures
def _quarters(start: date, end: date):
    cur = start
    while cur <= end:
        nxt = min(date(cur.year + (cur.month + 2) // 12, (cur.month + 2) % 12 + 1, 1) - timedelta(days=1), end)
        yield cur, nxt
        cur = nxt + timedelta(days=1)


def disclosures(start: str = "2015-01-01") -> None:
    ddir = OUT / "disclosures"
    ddir.mkdir(exist_ok=True)
    today = date.today()
    for ty in ("B", "A"):
        for a, b in _quarters(date.fromisoformat(start), today):
            f = ddir / f"{ty}_{a:%Y%m%d}_{b:%Y%m%d}.csv"
            if f.exists() and b < today - timedelta(days=7):
                continue
            rows, page = [], 1
            while True:
                j = call("list.json", bgn_de=f"{a:%Y%m%d}", end_de=f"{b:%Y%m%d}", pblntf_ty=ty,
                         page_no=page, page_count=100)
                rows += j.get("list", [])
                if page >= int(j.get("total_page", 0) or 0):
                    break
                page += 1
            pd.DataFrame(rows).to_csv(f, index=False)
            log(f"공시 {ty} {a}~{b}: {len(rows)}건")

    frames = [pd.read_csv(p, dtype=str) for p in sorted(ddir.glob("*.csv")) if p.stat().st_size > 5]
    allx = pd.concat(frames).drop_duplicates("rcept_no")
    allx.to_csv(OUT / "disclosures_AB.csv.gz", index=False, compression="gzip")
    write_meta("kr", "dart", {"disclosures": {"rows": len(allx), "first": allx["rcept_dt"].min(),
                                               "last": allx["rcept_dt"].max()}})
    log(f"공시 합계 {len(allx)}건")
    events()


# 정정·첨부 공시는 같은 결정을 다시 낸 것이라 이벤트 건수에서 뺀다
CORRECTION = r"^\[(?:기재정정|첨부정정|첨부추가|발행조건확정|정정명령부과|연장결정)\]"


def dilution_etype(report_nm: str) -> str | None:
    """공시 제목의 희석성 이벤트 갈래(EVENT_PATTERNS의 키). 배치(events)와 실시간 폴링(pipelines/stream/dart_poll.py)이 함께 쓴다."""
    if not isinstance(report_nm, str) or re.search("자회사|종속회사", report_nm):
        return None
    return next((etype for etype, pat in EVENT_PATTERNS.items() if re.search(pat, report_nm)), None)


def is_correction(report_nm: str) -> bool:
    return isinstance(report_nm, str) and re.search(CORRECTION, report_nm) is not None


def events() -> None:
    """disclosures_AB.csv.gz 에서 희석성 이벤트를 뽑는다 (API 호출 없음).

    is_correction: 정정·첨부 공시 여부 / listed: 코스피(Y)·코스닥(K) 여부.
    위험 점수 이벤트 갈래는 listed & ~is_correction 행만 센다.
    """
    allx = pd.read_csv(OUT / "disclosures_AB.csv.gz", dtype=str)
    events = allx.assign(etype=allx["report_nm"].map(dilution_etype)).dropna(subset=["etype"])
    events = events[["rcept_dt", "corp_code", "corp_name", "stock_code", "corp_cls", "etype", "report_nm", "rcept_no"]]
    events["is_correction"] = events["report_nm"].map(is_correction)
    events["listed"] = events["corp_cls"].isin(["Y", "K"])
    events = events.sort_values("rcept_dt")
    events.to_csv(OUT / "events_dilution.csv", index=False)
    use = events[events["listed"] & ~events["is_correction"]]
    write_meta("kr", "dart", {"events_dilution": {
        "all": events["etype"].value_counts().to_dict(),
        "listed_original": use["etype"].value_counts().to_dict()}})
    log(f"희석성 이벤트 전체 {len(events)}건 → 상장사·원공시 {len(use)}건 {use['etype'].value_counts().to_dict()}")


# ---------------------------------------------------------------- financials
REPORTS = {"11013": "Q1", "11012": "H1", "11014": "Q3", "11011": "FY"}


def financials(start_year: int = 2015) -> None:
    info_path = OUT / "company_info.csv"
    if not info_path.exists():
        corps()
    info = pd.read_csv(info_path, dtype=str)
    codes = info[info["corp_cls"].isin(["Y", "K"])]["corp_code"].tolist()
    fdir = OUT / "financials"
    fdir.mkdir(exist_ok=True)
    batches = [codes[i:i + 100] for i in range(0, len(codes), 100)]
    this_year = date.today().year
    for year in range(start_year, this_year + 1):
        for rc, rname in REPORTS.items():
            f = fdir / f"{year}_{rname}.csv"
            if f.exists() and year < this_year - 1:
                continue
            rows = []
            for bt in batches:
                j = call("fnlttMultiAcnt.json", corp_code=",".join(bt), bsns_year=str(year), reprt_code=rc)
                rows += j.get("list", [])
            if rows:
                pd.DataFrame(rows).to_csv(f, index=False)
            log(f"재무 {year} {rname}: {len(rows)}행 ({len({r['corp_code'] for r in rows})}개사)")
    frames = [pd.read_csv(p, dtype=str) for p in sorted(fdir.glob("*.csv"))]
    allf = pd.concat(frames)
    allf.to_csv(OUT / "financials_major.csv.gz", index=False, compression="gzip")
    write_meta("kr", "dart", {"financials": {"rows": len(allf), "corps": allf["corp_code"].nunique(),
                                              "years": f"{start_year}~{this_year}"}})


if __name__ == "__main__":
    if not KEY:
        sys.exit("DART_API_KEY가 .env에 없습니다.")
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    t0 = time.time()
    try:
        if what in ("corps", "all"):
            corps()
        if what in ("disclosures", "all"):
            disclosures()
        if what == "events":
            events()
        if what in ("financials", "all"):
            financials()
    except DartError as e:
        log(str(e))
        sys.exit(1)
    log(f"완료 ({time.time() - t0:.0f}초)")
