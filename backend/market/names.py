"""화면과 같은 짧은 이름. AI 해설·진단 문장이 화면 표기와 다른 이름을 쓰지 않게 frontend의 규칙을 옮겼다
(frontend/src/stocks.js shortName, frontend/src/copy.js groupName·GROUP_NAMES). 한쪽을 고치면 함께 고친다."""
import re

# 미국 종목명은 Nasdaq 목록 그대로 'Apple Inc. - Common Stock'처럼 증권 종류가 붙어 있다
SHARE_KIND = re.compile(r"\b(Stock|Shares?|ADS|Units?|Warrants?|Rights?|Fund|Interests?)\b", re.I)
SHARE_TAIL = re.compile(r"\s+(?:New\s+)?(?:Class ([A-Z])\s+)?(?:Common Stock|Ordinary Shares?|Common Shares?|"
                        r"American Deposit[ao]ry Shares?)$", re.I)
# DART 법인명은 '(주)케이씨텍', '주식회사 탑엔지니어링'처럼 회사 형태가 붙어 온다
KR_FORM = re.compile(r"^\s*(\(주\)|주식회사)\s*|\s*(\(주\)|주식회사)\s*$")
# 명세서 3.5의 대체 묶음 asset-<asset_class>는 이름이 없다
GROUP_NAMES = {"equity": "주식 ETF", "index": "시장 지수 ETF", "bond": "채권", "commodity": "원자재", "cash": "현금",
               "other": "기타"}


def short_name(name: str | None, market: str | None) -> str | None:
    if name and market == "kr":
        return KR_FORM.sub("", name).strip() or name
    if not name or market != "us":
        return name
    base, cls = name, None
    dash = name.rfind(" - ")
    if dash > 0 and SHARE_KIND.search(name[dash + 3:]):
        base = name[:dash]
        # Liberty Media(FWONA·FWONK)처럼 Class 대신 Series로 가르는 회사도 있다
        m = re.search(r"\b(?:Class|Series) ([A-Z])\b", name[dash + 3:])
        cls = m.group(1) if m else None
    elif m := SHARE_TAIL.search(name):
        base, cls = name[:m.start()], m.group(1)
    base = base.strip()
    if not base:
        return name
    return f"{base} ({cls})" if cls else base


def group_parts(cluster_id: str, name: str | None) -> tuple[str, str | None]:
    """(짧은 묶음 이름, 대표 종목). 군집 이름은 '반도체·전자 · A, B, C'처럼 업종 뒤에 대표 종목이 붙어 있다."""
    if not name:
        return GROUP_NAMES.get(cluster_id.removeprefix("asset-"), GROUP_NAMES["other"]), None
    if "-solo-" in cluster_id:
        # 업종 없는 주식 한 종목짜리 묶음이라 이름이 종목명이다(risk/groups.py fallback_group)
        return short_name(name, cluster_id.split("-")[0]), None
    head, _, members = name.partition(" · ")
    return head.strip() or name, members.strip() or None


MARKET_NAMES = {"kr": "국내", "us": "미국"}


def group_labels(clusters: list[dict]) -> dict[str, tuple[str, str | None]]:
    """묶음 ID → (이름, 대표 종목). 군집에 없는 종목의 업종 묶음(kr-sector-…)은 군집과 이름이 같을 수 있어,
    같은 응답 안에 이름이 겹치면 시장을 붙인다(copy.js groupLabel)."""
    parts = {c["cluster_id"]: group_parts(c["cluster_id"], c["name"]) for c in clusters}
    out = {}
    for cid, (name, members) in parts.items():
        market = MARKET_NAMES.get(cid.split("-")[0])
        clash = any(other != cid and n == name for other, (n, _) in parts.items())
        out[cid] = (f"{name} ({market})" if clash and market else name, members)
    return out
