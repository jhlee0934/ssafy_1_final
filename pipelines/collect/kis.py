"""한국투자증권 KIS Developers REST 클라이언트 (시세 조회 전용 — 주문 API는 쓰지 않는다).

접근 토큰은 24시간 유효하고 재발급 빈도 제한이 있어 data/.kis_token.json 에 저장해 재사용한다.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from common import DATA, RateLimiter, load_env

ENV = load_env()
PAPER = ENV.get("KIS_IS_PAPER", "false").lower() == "true"
BASE = ("https://openapivts.koreainvestment.com:29443" if PAPER
        else "https://openapi.koreainvestment.com:9443")
TOKEN_FILE = DATA / ".kis_token.json"
# KIS는 초당 한도 초과를 HTTP 500 + msg_cd EGW00201 로 돌려준다.
# 공통 세션의 500 자동 재시도는 오히려 한도를 더 밀어붙이므로 끄고 get()에서 직접 처리한다.
S = requests.Session()
S.mount("https://", HTTPAdapter(pool_maxsize=32, max_retries=Retry(total=3, connect=3, read=3, status=0,
                                                                   backoff_factor=1)))
RL = RateLimiter(per_sec=2 if PAPER else 10)


_TOKEN: dict = {}
_LOCK = threading.Lock()


def token() -> str:
    with _LOCK:
        if _TOKEN.get("exp", datetime.min) > datetime.now() + timedelta(minutes=10):
            return _TOKEN["tok"]
        tok = _token_from_file_or_issue()
        _TOKEN.update(tok=tok, exp=datetime.fromisoformat(json.loads(TOKEN_FILE.read_text(encoding="utf-8"))["expires"]))
        return tok


def _token_from_file_or_issue() -> str:
    if TOKEN_FILE.exists():
        t = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        if t.get("base") == BASE and datetime.fromisoformat(t["expires"]) > datetime.now() + timedelta(minutes=10):
            return t["access_token"]
    r = S.post(f"{BASE}/oauth2/tokenP", json={"grant_type": "client_credentials",
                                              "appkey": ENV["KIS_APP_KEY"], "appsecret": ENV["KIS_APP_SECRET"]},
               timeout=30)
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError(f"KIS 토큰 발급 실패: {j.get('error_code', r.status_code)} {j.get('error_description', j.get('msg1', ''))}")
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(json.dumps({"base": BASE, "access_token": j["access_token"],
                                      "expires": (datetime.now() + timedelta(seconds=int(j["expires_in"]))).isoformat()}),
                          encoding="utf-8")
    return j["access_token"]


def approval_key() -> str:
    """실시간(WebSocket) 접속키. pipelines/stream/kis_ws.py가 시세 구독에만 쓴다."""
    r = S.post(f"{BASE}/oauth2/Approval", json={"grant_type": "client_credentials",
                                                "appkey": ENV["KIS_APP_KEY"], "secretkey": ENV["KIS_APP_SECRET"]},
               timeout=30)
    try:
        j = r.json()
    except ValueError:
        j = {}
    if "approval_key" not in j:
        raise RuntimeError(f"KIS 접속키 발급 실패: HTTP {r.status_code} {j.get('error_code', '')} "
                           f"{j.get('error_description', j.get('msg1', ''))}")
    return j["approval_key"]


def get(path: str, tr_id: str, params: dict) -> dict:
    last = ""
    for attempt in range(8):
        RL.wait()
        r = S.get(f"{BASE}{path}", params=params, timeout=30, headers={
            "authorization": f"Bearer {token()}", "appkey": ENV["KIS_APP_KEY"],
            "appsecret": ENV["KIS_APP_SECRET"], "tr_id": tr_id, "custtype": "P"})
        try:
            j = r.json()
        except ValueError:
            j = {}
        if j.get("msg_cd") == "EGW00201" or (r.status_code >= 500 and j.get("rt_cd") != "0"):
            last = f"HTTP {r.status_code} {j.get('msg_cd', '')}"
            time.sleep(min(1.0 * (attempt + 1), 5))  # 한도 초과·일시 오류: 점점 길게 쉰다
            continue
        if j.get("rt_cd") != "0":
            raise RuntimeError(f"KIS {tr_id} 실패: {j.get('msg_cd')} {j.get('msg1')}")
        return j
    raise RuntimeError(f"KIS {tr_id}: 재시도 8회 실패 ({last})")


def kr_daily(code: str, start: str, end: str, adj: bool = True) -> list[dict]:
    """국내주식 기간별 시세(일봉). 한 번에 최대 100개 영업일."""
    j = get("/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", "FHKST03010100", {
        "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": start,
        "FID_INPUT_DATE_2": end, "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0" if adj else "1"})
    return [x for x in j.get("output2", []) if x.get("stck_bsop_date")]


def us_daily(symbol: str, excd: str, end: str = "", adj: bool = True) -> list[dict]:
    """해외주식 기간별 시세(일봉). end 기준 과거로 최대 100개. excd: NAS / NYS / AMS."""
    j = get("/uapi/overseas-price/v1/quotations/dailyprice", "HHDFS76240000", {
        "AUTH": "", "EXCD": excd, "SYMB": symbol, "GUBN": "0", "BYMD": end, "MODP": "1" if adj else "0"})
    return [x for x in j.get("output2", []) if x.get("xymd")]


def kr_quote(code: str) -> dict:
    """국내주식 현재가 시세. 상장주수(lstn_stcn)·시가총액(hts_avls, 억원)·PER·PBR·EPS·BPS 현재값."""
    return get("/uapi/domestic-stock/v1/quotations/inquire-price", "FHKST01010100", {
        "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})["output"]


def kr_etf_components(code: str) -> tuple[dict, list[dict]]:
    """국내 ETF 구성종목시세. (ETF 요약, 구성종목 목록)을 돌려준다.
    구성종목은 비중 상위 30개까지만 오고 연속조회도 없다. 전체 수는 요약의 etf_cnfg_issu_cnt."""
    j = get("/uapi/etfetn/v1/quotations/inquire-component-stock-price", "FHKST121600C0", {
        "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_COND_SCR_DIV_CODE": "11216"})
    return j.get("output1") or {}, j.get("output2") or []


def us_quote(symbol: str, excd: str) -> dict:
    """해외주식 현재가상세. 상장주수(shar)·시가총액(tomv)·PER·PBR·EPS·BPS 현재값. 클래스주는 클래스별 주수다."""
    return get("/uapi/overseas-price/v1/quotations/price-detail", "HHDFS76200200", {
        "AUTH": "", "EXCD": excd, "SYMB": symbol})["output"]


def kr_short_sale(code: str, start: str, end: str) -> list[dict]:
    """국내주식 공매도 일별추이. 기간(YYYYMMDD)을 받는다. 일별 행(output2)만 돌려준다."""
    j = get("/uapi/domestic-stock/v1/quotations/daily-short-sale", "FHPST04830000", {
        "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": start, "FID_INPUT_DATE_2": end})
    return [x for x in j.get("output2", []) if x.get("stck_bsop_date")]


def kr_investor_daily(code: str, day: str) -> list[dict]:
    """종목별 투자자매매동향(일별). day(YYYYMMDD) 기준 과거로 일별 행(output2)을 준다."""
    j = get("/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily", "FHPTJ04160001", {
        "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": day,
        "FID_ORG_ADJ_PRC": "", "FID_ETC_CLS_CODE": ""})
    return [x for x in j.get("output2", []) if x.get("stck_bsop_date")]
