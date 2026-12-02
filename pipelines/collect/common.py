"""수집 스크립트 공통 유틸: .env 읽기, 저장 경로, 재시도 세션, 수집 메타 기록."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, quote_plus

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"

def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip("'\"")
    return env


def raw_dir(market: str, source: str) -> Path:
    """data/raw/{market}/{source}/ — 시장 구분을 경로에 넣어 미국 확장에 대비한다."""
    p = RAW / market / source
    p.mkdir(parents=True, exist_ok=True)
    return p


def session(headers: dict | None = None) -> requests.Session:
    s = requests.Session()
    retry = Retry(total=5, backoff_factor=1.5, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET",))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    if headers:
        s.headers.update(headers)
    return s


def get_with_key(s: requests.Session, url: str, params: dict | None, key: str, **kw) -> requests.Response:
    """키를 URL에 넣는 API(DART·공공데이터포털은 쿼리, ECOS는 경로)용 GET. 요청 예외 메시지에서 키를 가린다."""
    # urllib3는 다시 시도할 때마다 키가 든 URL을 WARNING으로 남긴다. 키를 URL에 넣는 요청을 하는 프로세스에서만 끈다
    # (수집 스크립트는 따로 실행되므로 KIS·SEC 스크립트의 재시도 경고는 남는다)
    logging.getLogger("urllib3.connectionpool").setLevel(logging.ERROR)
    try:
        return s.get(url, params=params, **kw)
    except requests.RequestException as e:
        # 연결 실패·재시도 소진 예외는 메시지에 키가 든 URL을 담아 Airflow 로그에 남긴다.
        # 원 예외를 잇지 않는다(from None): 이으면 traceback에 원래 메시지가 그대로 찍힌다
        msg = str(e)
        for k in {key, quote(key, safe=""), quote_plus(key)}:
            msg = msg.replace(k, "***")
        raise requests.RequestException(msg) from None


class RateLimiter:
    """초당 호출 수 제한 (스레드 안전). SEC는 10회/초 이하, KIS 실전은 약 20회/초."""

    def __init__(self, per_sec: float):
        self.gap = 1.0 / per_sec
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next)
            self.next = slot + self.gap
        if slot > now:
            time.sleep(slot - now)


def write_meta(market: str, source: str, info: dict) -> None:
    """data/raw/{market}/{source}/_meta.json 에 수집 시각·범위·건수를 남긴다."""
    p = raw_dir(market, source) / "_meta.json"
    meta = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    meta.update(info)
    meta["collected_at"] = datetime.now().isoformat(timespec="seconds")
    p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)
