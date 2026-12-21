"""NAVER API HUB 뉴스 검색: 종목명으로 최신 기사 제목·요약·링크를 받는다(명세서 2.2).

    python news_naver.py hot   # 보유·관심 종목(서비스 DB). hourly_news가 매시 부른다
    python news_naver.py all   # 국내 전체 + 미국 총자산 상위 300 + 보유·관심. 01시 회차

본문은 받지 않는다. 출력은 회차마다 새 파일 data/raw/{market}/news/{YYYYMMDDTHHMM}.csv.gz.
"""
from __future__ import annotations

import hashlib
import html
import os
import re
import sys
import time
from datetime import datetime
from email.utils import parsedate_to_datetime

import pandas as pd

from common import RAW, RateLimiter, load_env, log, raw_dir, session, write_meta
# 거르기 규칙은 index_es.py(news_prune)도 쓴다. 그쪽은 spark/common.py와 이름이 겹쳐 이 파일을 불러올 수 없다
from news_match import kr_legal_names, load_alias, match_terms, query_name, relevant

URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"
# 명세서 2.2: 하루 25,000회. 01시 전체 회차(약 2,900)가 가장 크고, 나머지 23회는 보유·관심 종목만 돈다.
# 한 회차가 이보다 크면 유니버스나 보유 목록이 비정상으로 커진 것이라 부르기 전에 멈춘다
MAX_CALLS = 3500
US_TOP = 300
UNIVERSE = {"kr": RAW / "kr" / "kis_daily" / "_universe.csv", "us": RAW / "us" / "kis_daily" / "_universe.csv"}
COLUMNS = ["doc_id", "market", "symbol", "title", "description", "link", "originallink", "published_at"]
TAG = re.compile(r"<[^>]+>")


def doc_id(link: str) -> str:
    return hashlib.sha1(link.encode("utf-8")).hexdigest()


def _clean(text: str) -> str:
    # 검색어 강조용 <b> 태그와 &quot; 같은 엔티티가 섞여 온다
    return html.unescape(TAG.sub("", text or "")).strip()


def parse_items(market: str, symbol: str, items: list[dict]) -> list[dict]:
    return [{
        "doc_id": doc_id(it["link"]), "market": market, "symbol": symbol,
        "title": _clean(it.get("title")), "description": _clean(it.get("description")),
        "link": it["link"], "originallink": it.get("originallink") or "",
        "published_at": parsedate_to_datetime(it["pubDate"]).isoformat(),
    } for it in items]


def check_budget(targets: list[tuple]) -> None:
    if len(targets) > MAX_CALLS:
        sys.exit(f"대상 {len(targets)}종목이 회차 한도 {MAX_CALLS}회를 넘는다. 하루 25,000회 예산을 확인한다")


# 수집 태스크는 호출 예산 때문에 Airflow 재시도를 끈다(hourly_news). 그래서 호출 전 단계인 DB 조회만 여기서 다시 해 본다:
# 01시 회차가 DB 순간 끊김으로 실패하면 그날 전 종목 뉴스가 통째로 빠진다
DB_ATTEMPTS = 3
DB_RETRY_SEC = 30


def targets_hot(attempts: int = DB_ATTEMPTS, wait: float = DB_RETRY_SEC) -> list[tuple[str, str, str]]:
    import psycopg2

    for k in range(1, attempts + 1):
        try:
            rows = _query_hot()
            # DB 이름은 종목명(JYP Ent.)이라 기사 표기와 맞지 않는 종목이 있다. 검색어·거르기 규칙은 법인명을 받는다(명세서 2.2)
            legal = kr_legal_names(UNIVERSE["kr"])
            return [(m, s, legal.get((m, s), n)) for m, s, n in rows]
        except psycopg2.OperationalError as e:
            if k == attempts:
                raise
            log(f"DB 조회 실패({k}/{attempts}), {wait:.0f}초 뒤 다시: {e}")
            time.sleep(wait)


def _query_hot() -> list[tuple[str, str, str]]:
    import psycopg2

    # Airflow 컨테이너는 env_file로 받고, 손으로 돌릴 때는 .env에서 읽는다
    env = {**load_env(), **os.environ}
    conn = psycopg2.connect(host=env["POSTGRES_HOST"], port=env["POSTGRES_PORT"], dbname=env["POSTGRES_DB"],
                            user=env["POSTGRES_USER"], password=env["POSTGRES_PASSWORD"])
    try:
        with conn.cursor() as cur:
            # 상장폐지(active = false) 종목은 화면이 더 다루지 않는데 매시 호출 예산만 쓴다(kis_ws 구독 대상과 같은 조건)
            cur.execute("""
                SELECT DISTINCT i.market, i.symbol, i.name FROM batch_instrument i
                WHERE i.active AND i.id IN (SELECT instrument_id FROM portfolio_holding WHERE instrument_id IS NOT NULL
                                            UNION SELECT instrument_id FROM watchlist)
                ORDER BY i.market, i.symbol""")
            return [tuple(r) for r in cur.fetchall()]
    finally:
        conn.close()


def targets_all() -> list[tuple[str, str, str]]:
    kr = pd.read_csv(UNIVERSE["kr"], dtype=str, keep_default_na=False)
    us = pd.read_csv(UNIVERSE["us"], dtype={"symbol": str}, keep_default_na=False)
    us = us.assign(assets=pd.to_numeric(us["assets"], errors="coerce")).nlargest(US_TOP, "assets")
    out = [("kr", r.stock_code, r.corp_name) for r in kr.itertuples()]
    out += [("us", r.symbol, r.name) for r in us.itertuples()]
    seen = {(m, s) for m, s, _ in out}
    out += [t for t in targets_hot() if (t[0], t[1]) not in seen]
    return out


def fetch(s, limiter: RateLimiter, query: str) -> list[dict]:
    limiter.wait()
    r = s.get(URL, params={"query": query, "display": 100, "sort": "date"}, timeout=10)
    r.raise_for_status()
    return r.json().get("items", [])


def main(mode: str) -> None:
    env = load_env()
    key_id, key = env.get("NAVER_CLIENT_ID"), env.get("NAVER_CLIENT_SECRET")
    if not key_id or not key:
        sys.exit("NAVER_CLIENT_ID/SECRET이 .env에 없습니다.")
    targets = targets_hot() if mode == "hot" else targets_all()
    check_budget(targets)
    if not targets:
        log("news: 대상 종목이 없다")
        return
    s = session({"X-NCP-APIGW-API-KEY-ID": key_id, "X-NCP-APIGW-API-KEY": key})
    limiter = RateLimiter(10)
    aliases = load_alias()
    rows, failed, dropped = {"kr": [], "us": []}, [], {"kr": 0, "us": 0}
    for market, symbol, name in targets:
        alias = aliases.get((market, symbol))
        try:
            terms = match_terms(market, name, alias)
            items = parse_items(market, symbol, fetch(s, limiter, alias[0] if alias else query_name(market, name or "")))
        except Exception as e:  # 한 종목 실패로 회차 전체를 버리지 않는다
            failed.append(f"{market}:{symbol}")
            log(f"news: {market}:{symbol} 실패 {type(e).__name__}")
            continue
        kept = [r for r in items if relevant(r, terms)]
        dropped[market] += len(items) - len(kept)
        rows[market] += kept
    stamp = datetime.now().strftime("%Y%m%dT%H%M")
    for market, part in rows.items():
        n_targets = sum(1 for t in targets if t[0] == market)
        if not n_targets:
            continue
        if part:
            # 색인은 *.csv.gz만 고르므로 다 쓴 뒤 이름을 바꾼다. 도중에 죽어 잘린 gz가 남으면 색인이 그 파일에서 계속 실패한다
            out = raw_dir(market, "news") / f"{stamp}.csv.gz"
            tmp = out.with_name(out.name + ".tmp")
            pd.DataFrame(part, columns=COLUMNS).to_csv(tmp, index=False, compression="gzip")
            os.replace(tmp, out)
        write_meta(market, "news", {"mode": mode, "calls": n_targets, "rows": len(part), "dropped": dropped[market],
                                    "failed": [f for f in failed if f.startswith(market)]})
    log(f"news: {mode} 대상 {len(targets)} 실패 {len(failed)} 기사 {sum(map(len, rows.values()))} "
        f"거름 {sum(dropped.values())}")
    # 대부분이 실패면 키·한도 문제라 실패로 끝내 Airflow 화면에 드러낸다(hourly_news는 재시도하지 않는다)
    if failed and len(failed) > len(targets) / 2:
        sys.exit(f"{len(failed)}/{len(targets)} 종목이 실패했다")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("hot", "all"):
        sys.exit("사용법: python news_naver.py {hot|all}")
    main(sys.argv[1])
