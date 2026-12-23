"""뉴스 검색어와 무관 기사 거르기 규칙(명세서 2.2). 수집(news_naver.py)과 색인 정리(index_es.py news_prune)가 함께 쓴다.

다른 모듈을 부르지 않는다: pipelines/collect와 pipelines/spark에 같은 이름의 common.py가 있다.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

# 명세서 2.2: 기사에서 흔히 쓰는 이름(현대차, 애플)을 검색어로 쓰고, 그 이름들로 무관 기사를 거른다
ALIAS = Path(__file__).with_name("news_alias.csv")

KR_CORP = re.compile(r"\(주\)|㈜|주식회사")
# 나스닥 종목 마스터 이름에는 증권 종류가 붙어 온다("Apple Inc. - Common Stock", "Sponsored ADR (Japan)").
# 괄호를 지우고 첫 증권 종류 낱말부터 끝까지 자른 뒤 법인 표기를 뗀다
US_PAREN = re.compile(r"\([^)]*\)")
US_SECURITY = re.compile(r"(\s+-)?\s+(class [a-z]\b|(new )?common\b|ordinary\b|sponsored|american deposit|ads\b|adr\b|ny registry|"
                         r"new york registry|registered\b|capital stock|subordinate|pfd|series [a-z]\b|depositary|due [a-z]).*$", re.I)
US_PREFIX = re.compile(r"^(d/b/a|dba|the)\s+", re.I)
# 법인 표기가 붙으면 기사 제목과 맞지 않는다. 끝에서부터 반복해서 뗀다(Inc. Class B, Group Inc)
US_SUFFIX = re.compile(r"[\s,.]+(inc|incorporated|corp|corporation|co|company|ltd|limited|holdings?|group|plc|p\.l\.c|"
                       r"class [a-z]|se|ag|n\.?v|s\.?a|asa|a/s|l\.?p|n\.?a|tbk|s\.p\.a)\.?$|\s+(&|and)$", re.I)
SPACE = re.compile(r"\s+")
# DART 이름은 영문 약자를 한글로 적는다(에이치엘비, 피아이첨단소재). 기사는 HLB·PI첨단소재로 쓴다.
# 긴 이름부터 맞춰야 에이치를 에이+치로 읽지 않는다
LETTERS = sorted({"에이": "A", "비": "B", "씨": "C", "디": "D", "이": "E", "에프": "F", "지": "G", "에이치": "H", "아이": "I",
                  "제이": "J", "케이": "K", "엘": "L", "엠": "M", "엔": "N", "오": "O", "피": "P", "큐": "Q", "알": "R",
                  "에스": "S", "티": "T", "유": "U", "브이": "V", "더블유": "W", "엑스": "X", "와이": "Y", "제트": "Z"}.items(),
                 key=lambda kv: -len(kv[0]))


def query_name(market: str, name: str) -> str:
    if market == "kr":
        return " ".join(KR_CORP.sub(" ", name).split())
    name = US_PREFIX.sub("", US_SECURITY.sub("", US_PAREN.sub(" ", name)).strip())
    name = " ".join(name.split())
    while (shorter := US_SUFFIX.sub("", name)) != name:
        name = shorter
    return name.strip(" ,.")


def load_alias(path: Path = ALIAS) -> dict[tuple[str, str], tuple[str, list[str]]]:
    """(market, symbol) → (검색어, 거를 때 함께 볼 이름들). aliases는 |로 나눈다."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    return {(r.market, r.symbol): (r.query, [a for a in r.aliases.split("|") if a]) for r in df.itertuples()}


def kr_legal_names(universe: Path) -> dict[tuple[str, str], str]:
    """국내 유니버스의 (kr, 종목코드) → DART 법인명. 파일이 없으면 빈 dict."""
    if not universe.exists():
        return {}
    df = pd.read_csv(universe, dtype=str, keep_default_na=False)
    return {("kr", r.stock_code): r.corp_name for r in df.itertuples() if r.corp_name}


def latin_variants(name: str) -> list[str]:
    """앞쪽 한글 약자를 두 글자 이상 영문으로 바꾼 이름들. 에이치엘비글로벌 → HL비글로벌, HLB글로벌."""
    out, latin, rest = [], "", name
    while (hit := next(((k, v) for k, v in LETTERS if rest.startswith(k)), None)):
        latin, rest = latin + hit[1], rest[len(hit[0]):]
        if len(latin) >= 2:
            out.append(latin + rest)
    return out


def match_terms(market: str, name: str, alias: tuple[str, list[str]] | None) -> list[str]:
    base = query_name(market, name or "")
    terms = [alias[0], *alias[1], base] if alias else [base]
    # 검색어로는 쓰지 않고 비교에만 쓴다. 잘못 바꾼 이름(에이치디씨 → HD씨)은 어느 기사에도 맞지 않을 뿐이다
    if market == "kr":
        terms += latin_variants(_norm(base))
    return list(dict.fromkeys(_norm(x) for x in terms if _norm(x)))


def _norm(text: str) -> str:
    # 기사마다 띄어쓰기가 달라서(LG 에너지솔루션, Bank of America) 공백을 빼고 비교한다
    return SPACE.sub("", text).lower()


def relevant(row: dict, terms: list[str]) -> bool:
    # 네이버 검색은 검색어를 형태소로 쪼개 맞춰서(서울평가정보 → '정보') 이름이 없는 기사도 돌려준다
    # 제목 끝과 설명 앞이 붙어 우연히 이름이 되지 않게 나눈다(공백은 _norm이 지운다)
    text = _norm(row["title"]) + "|" + _norm(row["description"])
    return any(t in text for t in terms)
