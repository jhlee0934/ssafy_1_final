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
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from common import get_with_key, load_env, log, raw_dir, session, write_meta
from make_calendar import END as CALENDAR_END

# V2 주소. 구버전(…/service/GetStockSecuritiesInfoService/getStockPriceInfo)은 지금 활용신청한 키로 SERVICE_KEY_IS_NOT_REGISTERED_ERROR가 난다
URL = "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V2/getStockPriceInfo_V2"
CALENDAR = Path(__file__).with_name("calendar_kr.csv")
PAGE = 5000  # 하루 전 종목(약 2,800행)이 한 쪽에 들어오게


def fetch_day(s, key: str, day: str) -> list[dict]:
    rows, page = [], 1
    while True:
        j = get_with_key(s, URL, {"serviceKey": key, "resultType": "json", "numOfRows": PAGE,
                                  "pageNo": page, "basDt": day}, key, timeout=60).json()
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


def trading_days(start: str, today: date | None = None) -> dict[str, list[str]]:
    """{YYYYMM: [YYYYMMDD, ...]} 오늘까지의 거래일."""
    cal = pd.read_csv(CALENDAR, dtype=str)
    days = cal["date"].str.replace("-", "")
    day = today or date.today()
    end = f"{day:%Y%m%d}"
    # 캘린더 끝을 지나면 새 거래일이 목록에 없어 아무것도 받지 않고 성공한다. 캘린더를 늘리라고 실패시킨다.
    # 캘린더에는 거래일만 있어 마지막 행 대신 만든 범위 끝(make_calendar.END)과 비교한다(끝이 휴장일이어도 그날까지는 정상)
    if day > CALENDAR_END:
        raise RuntimeError(f"{CALENDAR.name}가 {CALENDAR_END}까지만 있다. make_calendar.py의 END를 늘려야 한다")
    # END만 늘리고 CSV를 다시 만들지 않은 경우를 잡는다. 10일은 가장 긴 연휴(추석·대체휴일)보다 길게 잡은 여유다
    if days.max() < f"{CALENDAR_END - timedelta(days=10):%Y%m%d}":
        raise RuntimeError(f"{CALENDAR.name}가 {days.max()}에서 끝나 END({CALENDAR_END})보다 짧다. make_calendar.py를 다시 돌려야 한다")
    days = days[(days >= f"{start}01") & (days <= end)]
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
