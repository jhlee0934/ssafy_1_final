"""서비스 DB에 새로 들어온 미국 공시 → Kafka `disclosure.new` (명세서 2.6). daily_us에서 load_service_db 뒤 한 번 돈다.

SEC 공시는 하루 한 번 벌크 zip으로만 받으므로 국내처럼 상시 폴링하지 않는다. 값은 batch_disclosure 행을 그대로 읽어
보내므로 배치 값과 같다(희석성 판정은 load_service_db가 이벤트 유형 여럿 중 dilution을 남긴 결과).
'새 공시'는 지난 회차에 본 batch_disclosure.id보다 큰 행이다. 적재는 ON CONFLICT DO UPDATE라 기존 행은 id가 바뀌지 않는다.

실행 예(airflow 컨테이너 안): cd /opt/project/pipelines/stream && python sec_publish.py
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from streamlib import DATA, Sender, env, iso_utc, log

MARKET = "us"
TOPIC = "disclosure.new"
STATE = DATA / "stream" / "sec_last_id.txt"
# 새로 편입된 종목은 load_service_db가 과거 공시 전체를 넣어 id가 새로 붙는다. 그 행을 알림으로 보내지 않게
# 최근 접수분만 보낸다. 7일은 dart_poll의 seen 보존·토픽 보존과 같다
RECENT_DAYS = 7
# 은행 구조화 채권·상품 공시. 최근 7일 미국 공시의 대부분이고 JPM은 주 400건이 넘는데 희석성 이벤트는 0건이다
# (us_sec.EVENT_RULES도 424B2·424B3를 뺀다). FWP는 지금 us_sec.FILING_FORMS에 없어 들어오지 않지만
# 공시 색인(index_es.NOISE_FORMS, JMC-63)과 같은 목록으로 둔다
NOISE_FORMS = {"424B2", "424B3", "FWP"}

ROWS_SQL = """
SELECT d.id, i.market, i.symbol, d.source_id, d.form, d.title, d.event_type, d.filed_at, d.url
FROM batch_disclosure d JOIN batch_instrument i ON i.id = d.instrument_id
WHERE i.market = %s AND d.id > %s
ORDER BY d.id
"""
MAX_SQL = "SELECT coalesce(max(d.id), 0) FROM batch_disclosure d JOIN batch_instrument i ON i.id = d.instrument_id WHERE i.market = %s"


def to_message(row: tuple) -> dict:
    _, market, symbol, source_id, form, title, event_type, filed_at, url = row
    return {"market": market, "symbol": symbol, "source_id": source_id, "form": form, "title": title,
            "event_type": event_type, "filed_at": iso_utc(filed_at), "url": url}


def publish_once(sender: Sender, rows_after, max_id, state_path: Path = STATE, now: datetime | None = None) -> int:
    """보낸 건수를 돌려준다. Kafka 전송이 실패하면 기준 id를 남겨 두고 SystemExit로 태스크를 실패시킨다(다음 회차가 다시 보낸다)."""
    now = now or datetime.now(timezone.utc)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    last = int(state_path.read_text(encoding="utf-8").strip()) if state_path.exists() else None
    top = max_id()
    # 처음부터 보내면 미국 공시 이력 전체가 알림으로 나간다. 지금 끝 id만 적는다.
    # 기준 id가 DB 끝보다 크면 DB를 새로 만든 것이다(pgdata를 지우거나 data/를 다른 PC에서 가져옴). 그대로 두면
    # 새 id가 예전 값을 넘을 때까지 태스크가 성공으로 끝나며 아무것도 보내지 않는다
    if last is None or last > top:
        state_path.write_text(str(top), encoding="utf-8")
        log(f"{'처음 실행' if last is None else f'기준 id {last}가 DB 끝 {top}보다 커 DB가 바뀐 것으로 본다'}: "
            f"기준 id {top}만 적고 보내지 않는다")
        return 0
    rows = rows_after(last)
    if not rows:
        log("새 미국 공시 없음")
        return 0
    since = now - timedelta(days=RECENT_DAYS)
    # SQL이 아니라 여기서 거른다: 기준 id가 걸러진 행까지 포함한 마지막 행으로 올라가 다음 회차에 다시 읽지 않는다.
    # 이벤트가 붙은 행은 양식과 관계없이 보낸다: 나중에 EVENT_RULES가 424B3 등을 잡게 돼도 알림이 말없이 빠지지 않는다
    msgs = [to_message(r) for r in rows if r[7] >= since and (r[4] not in NOISE_FORMS or r[6] is not None)]
    for m in msgs:
        sender.send(TOPIC, m)
    left = sender.flush()
    if left:
        raise SystemExit(f"sec_publish: {left}건을 보내지 못했다. realtime 프로필(kafka)이 떠 있는지 본다")
    state_path.write_text(str(rows[-1][0]), encoding="utf-8")
    log(f"새 미국 공시 {len(msgs)}건 보냄(새 행 {len(rows)}건 중 최근 {RECENT_DAYS}일, 구조화 채권 공시 제외)")
    return len(msgs)


def main() -> None:
    import psycopg

    e = env()
    with psycopg.connect(host=e["POSTGRES_HOST"], port=e.get("POSTGRES_PORT", "5432"), dbname=e["POSTGRES_DB"],
                         user=e["POSTGRES_USER"], password=e["POSTGRES_PASSWORD"], connect_timeout=10) as conn:
        publish_once(
            Sender(),
            rows_after=lambda last: conn.execute(ROWS_SQL, [MARKET, last]).fetchall(),
            max_id=lambda: conn.execute(MAX_SQL, [MARKET]).fetchone()[0],
        )


if __name__ == "__main__":
    main()
