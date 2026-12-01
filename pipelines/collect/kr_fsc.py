"""공공데이터포털 금융위원회_주식시세정보: 국내 상장종목의 일별 상장주식수·시가총액.

쓰이는 곳: 종목 대시보드 가격 수준 카드의 시가총액·PER·PBR(명세서 3.3, 5.4)과 그 5년 범위.
시가총액(mrktTotAmt)은 그날의 실제 주식수 × 실제 종가라서 수정주가 문제 없이 과거 값을 그대로 쓸 수 있다.

사용법:
    python kr_fsc.py            # 2020-01부터 이번 달까지
    python kr_fsc.py 202401     # 시작 월 지정

API 하나에 날짜 하나를 주면 전 종목(코스피·코스닥·코넥스)이 온다. 거래일은 calendar_kr.csv에서 읽는다.
월별 파일(data/raw/kr/fsc_stock/YYYYMM.csv.gz)로 저장하고, 지난 달 파일이 그 달 마지막 거래일까지 들어 있으면 건너뛴다
(월말 며칠이 빠진 파일과 이번 달은 다시 받는다).
응답 필드는 원천 이름 그대로 남긴다(basDt, srtnCd, isinCd, itmsNm, mrktCtg, clpr, lstgStCnt, mrktTotAmt 등).
data.go.kr에서 '금융위원회_주식시세정보' 활용신청이 되어 있어야 한다(키 하나로 서비스마다 따로 신청).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

from common import load_env, log, raw_dir, session, write_meta

URL = "https://apis.data.go.kr/1160100/service/GetStockSecuritiesInfoService/getStockPriceInfo"
CALENDAR = Path(__file__).with_name("calendar_kr.csv")
PAGE = 5000  # 하루 전 종목(약 2,800행)이 한 쪽에 들어오게


def fetch_day(s, key: str, day: str) -> list[dict]:
    rows, page = [], 1
    while True:
        j = s.get(URL, params={"serviceKey": key, "resultType": "json", "numOfRows": PAGE,
                               "pageNo": page, "basDt": day}, timeout=60).json()
        if "response" not in j:  # 키 미등록·한도 초과는 OpenAPI_ServiceResponse로 온다
            head = j.get("OpenAPI_ServiceResponse", {}).get("cmmMsgHeader", j)
            raise RuntimeError(f"{head.get('errMsg', head)} {head.get('returnAuthMsg', '')}")
        hdr, body = j["response"]["header"], j["response"]["body"]
        if hdr.get("resultCode") != "00":
            raise RuntimeError(f"{hdr.get('resultCode')} {hdr.get('resultMsg')}")
        items = body.get("items") or {}
        got = items.get("item", []) if isinstance(items, dict) else []
        rows += got if isinstance(got, list) else [got]
        total = int(body.get("totalCount", 0))
        # 서버가 numOfRows를 더 작게 잘라 줄 수 있어, 쪽 크기가 아니라 받은 행 수로 끝을 판단한다
        if not got or len(rows) >= total:
            if len(rows) != total:
                raise RuntimeError(f"{day}: totalCount {total}행 중 {len(rows)}행만 받음")
            return rows
        page += 1


def is_complete(path: Path, days: list[str]) -> bool:
    """월 파일에 그 달 마지막 거래일까지 들어 있으면 True. 월말 며칠이 빠진 채 확정되지 않게 한다."""
    if not path.exists():
        return False
    have = pd.read_csv(path, dtype=str, usecols=["basDt"])["basDt"]
    return not have.empty and have.max() >= days[-1]


def trading_days(start: str) -> dict[str, list[str]]:
    """{YYYYMM: [YYYYMMDD, ...]} 오늘까지의 거래일."""
    cal = pd.read_csv(CALENDAR, dtype=str)
    days = cal["date"].str.replace("-", "")
    days = days[(days >= f"{start}01") & (days <= f"{date.today():%Y%m%d}")]
    return {m: list(g) for m, g in days.groupby(days.str[:6])}


def main(start: str = "202001") -> None:
    key = load_env().get("DATA_GO_KR_KEY")
    if not key:
        sys.exit("DATA_GO_KR_KEY가 .env에 없습니다.")
    out = raw_dir("kr", "fsc_stock")
    this_month = f"{date.today():%Y%m}"
    s = session()
    summary = {}
    for month, days in trading_days(start).items():
        path = out / f"{month}.csv.gz"
        if month < this_month and is_complete(path, days):
            continue
        frames = []
        for d in days:
            rows = fetch_day(s, key, d)
            if rows:  # 아직 올라오지 않은 날(보통 다음 영업일 오후 공개)은 비어 있다
                frames.append(pd.DataFrame(rows, dtype=str))
        if not frames:
            log(f"{month}: 받은 행 없음")
            continue
        df = pd.concat(frames, ignore_index=True)
        tmp = path.with_suffix(".tmp")
        df.to_csv(tmp, index=False, compression="gzip")
        tmp.replace(path)
        summary[month] = {"days": df["basDt"].nunique(), "rows": len(df)}
        log(f"{month}: {df['basDt'].nunique()}일 {len(df)}행")
    files = sorted(p.name for p in out.glob("*.csv.gz"))
    write_meta("kr", "fsc_stock", {"source": "공공데이터포털 금융위원회_주식시세정보", "files": len(files),
                                   "first": files[0][:6] if files else None, "last": files[-1][:6] if files else None,
                                   "this_run": summary})


if __name__ == "__main__":
    main(*sys.argv[1:])
