"""장중 10분마다 DART 공시 목록을 받아 처음 보는 접수번호만 `disclosure.new`로 보낸다 (명세서 2.6).

값은 배치(silver.disclosure → load_service_db)가 batch_disclosure에 넣는 값과 같게 만든다. 알림 컨슈머가 이 값을
그대로 넣어도 다음 날 배치 병합((instrument, source_id))과 어긋나지 않게 하기 위해서다.

사용법:
    python dart_poll.py          # 상시 실행. 장중에만 조회한다
    python dart_poll.py --once   # 시간과 관계없이 한 번만 조회한다
"""
from __future__ import annotations

import argparse
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from streamlib import KST, Sender, heartbeat, iso_utc, previous_trading_day, trading_window

import kr_dart  # noqa: E402  (streamlib가 pipelines/collect를 경로에 넣는다)
from common import DATA, log  # noqa: E402

MARKET = "kr"
SEEN = DATA / "stream" / "dart_seen.txt"
POLL_SEC = 600
KEEP_DAYS = 7
# 배치의 disclosure가 정기공시(A)·주요사항보고(B)만 받는다(kr_dart.disclosures). 같은 범위로 맞춘다
TYPES = ("A", "B")
LISTED = {"Y", "K"}


def _form(report_nm: str) -> str:
    # silver.disclosure와 같은 규칙: "[기재정정]분기보고서 (2026.09)"에서 앞뒤 괄호를 뗀다
    return re.sub(r"\([^)]*\)\s*$", "", re.sub(r"^\[[^\]]*\]", "", report_nm)).strip()


def to_message(item: dict) -> dict | None:
    code = (item.get("stock_code") or "").strip()
    if item.get("corp_cls") not in LISTED or not re.fullmatch(r"\d{6}", code):
        return None
    title = item["report_nm"]
    # 배치(silver.EVENT_TYPE)에서 국내 희석성 갈래는 모두 dilution이고, 정정·첨부 공시는 이벤트로 세지 않는다
    dilution = kr_dart.dilution_etype(title) is not None and not kr_dart.is_correction(title)
    # DART 목록에는 접수 시각이 없다. 배치처럼 접수일의 KST 0시로 둔다
    filed = datetime.strptime(item["rcept_dt"], "%Y%m%d").replace(tzinfo=KST)
    return {
        "market": MARKET, "symbol": code, "source_id": item["rcept_no"], "form": _form(title), "title": title,
        "event_type": "dilution" if dilution else None, "filed_at": iso_utc(filed),
        "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={item['rcept_no']}",
    }


def select_new(items: list[dict], seen: set[str]) -> list[dict]:
    out, picked = [], set()
    for it in items:
        no = it["rcept_no"]
        # 같은 공시가 유형 A·B 조회에 함께 나올 수 있다
        if no in seen or no in picked:
            continue
        msg = to_message(it)
        if msg is not None:
            out.append(msg)
            picked.add(no)
    return out


def prune(seen: set[str], today: date) -> set[str]:
    # 접수번호 앞 8자리가 접수일이다. 조회 구간(직전 거래일~오늘)보다 넉넉히 남긴다
    cutoff = f"{today - timedelta(days=KEEP_DAYS):%Y%m%d}"
    return {no for no in seen if no[:8] >= cutoff}


def fetch(bgn: date, end: date) -> list[dict]:
    rows: list[dict] = []
    for ty in TYPES:
        page = 1
        while True:
            j = kr_dart.call("list.json", bgn_de=f"{bgn:%Y%m%d}", end_de=f"{end:%Y%m%d}", pblntf_ty=ty,
                             page_no=page, page_count=100)
            rows += j.get("list", [])
            if page >= int(j.get("total_page", 0) or 0):
                break
            page += 1
    return rows


def poll_once(sender: Sender, today: date, fetch=fetch, seen_path: Path = SEEN) -> int:
    """한 번 조회해 보낸 건수를 돌려준다. DART·네트워크 오류는 이 회차만 건너뛴다."""
    # 장 마감 뒤나 금요일 저녁에 나온 공시를 다음 거래일 첫 조회에서 놓치지 않게 직전 거래일부터 본다
    try:
        items = fetch(previous_trading_day(MARKET, today), today)
    except (kr_dart.DartError, requests.RequestException, ValueError) as e:
        log(f"DART 조회 실패, 다음 회차에 다시: {type(e).__name__} {e}")
        return 0
    first_run = not seen_path.exists()
    seen = set(seen_path.read_text(encoding="utf-8").split()) if not first_run else set()
    new = select_new(items, seen)
    if first_run:
        # seen 파일이 없을 때 보내면 어제·오늘 공시가 한꺼번에 알림으로 나간다. 이번 목록은 본 것으로만 적는다
        log(f"처음 실행: {len(new)}건을 본 것으로 적고 보내지 않는다")
    else:
        for msg in new:
            sender.send("disclosure.new", msg)
        left = sender.flush()
        if left:
            # 못 보낸 공시를 본 것으로 적으면 다시 보내지 않는다
            log(f"Kafka 전송 실패 {left}건. 다음 회차에 다시 보낸다")
            return 0
        if new:
            log(f"새 공시 {len(new)}건 보냄")
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    seen_path.write_text("\n".join(sorted(prune(seen | {m["source_id"] for m in new}, today))), encoding="utf-8")
    return 0 if first_run else len(new)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--once", action="store_true", help="시간과 관계없이 한 번만 조회한다")
    args = p.parse_args(argv)
    sender = Sender()
    if args.once:
        poll_once(sender, datetime.now(KST).date())
        return
    while True:
        heartbeat("dart_poll")
        now = datetime.now(timezone.utc)
        today = now.astimezone(KST).date()
        win = trading_window(MARKET, today)
        if win is not None and win[0] <= now <= win[1]:
            poll_once(sender, today)
            time.sleep(POLL_SEC)
        else:
            time.sleep(300)


if __name__ == "__main__":
    main()
