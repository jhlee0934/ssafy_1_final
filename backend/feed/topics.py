"""뉴스 탭 워드 클라우드의 토픽 낱말(명세서 4.4): 오늘 기사 제목에서 평소보다 유난히 많이 나온 낱말.

낱말 빈도만 세면 '최대·돌파·내년' 같은 보도 상투어와 형태소 토막('사랑', '닉스')이 크게 뜬다(2026-12-22 실제 기사로 견줌,
docs/mockups/2026-12-22-news-viz). 그래서 어절을 낱말로 쓰고, 평소 비율과 견주고, 같은 기사들의 낱말은 묶는다.
"""
import hashlib
import re
from collections import Counter
from datetime import datetime, timedelta

from django.core.cache import cache

from feed import es, summary
from market.models import Instrument

METHOD = "news-topics@1"
# 응답에 싣는 칸. 스냅숏의 나머지(낱말별 기사, 시장 판정 결과)는 서버만 쓴다
PUBLIC = ("results", "count", "reason", "scope", "from", "to", "capped", "method")
TOPIC_N = 45
# 오늘 기사 3건 이상에 나오고, 이야기 수로 센 오늘 비율이 평소 비율의 5배 이상인 낱말만 남긴다.
# 2배로는 '출시·최대·내년'이 남았다(보도자료가 몰린 날은 이런 말이 평소의 2~4배가 된다)
TOPIC_MIN = 3
TOPIC_LIFT = 5.0
TOPIC_DAYS = 30
# 평소는 창 끝에서 3일을 띄운 그 앞 30일이다. 오늘 창 바로 앞까지 붙이면 회차가 한 시간만 넘어가도 이야기의 첫 기사들이
# 평소로 세어진다(12/22 10시에 나온 '편광필름'이 11시 회차에 평소 21건이 되어 빠졌다). 사흘 넘게 이어지는 이야기는 평소가 된다
TOPIC_GAP_DAYS = 3
# 배경을 묻는 낱말 수. 기사 많은 순으로 이만큼만 평소 건수를 센다(질의 하나에 필터가 이만큼 들어가고, ES의 필터 수 상한이
# 1024다). 300으로는 기사가 많은 날 3건짜리 낱말이 판정 없이 잘려 내 종목 범위에서 빠졌다
TOPIC_POOL = 600
# 배경 기사가 이보다 적으면 평소 비율을 믿을 수 없어 낱말을 내지 않는다(수집을 막 시작한 색인)
TOPIC_BG_MIN = 1000
# 기사나 이야기가 60% 이상 겹치는 낱말은 한 토픽으로 보고 기사 많은 순으로 2개까지만 쓴다.
# 큰 보도자료 하나의 낱말(수소전기·광역버스·저상·충전)이 구름을 다 채우지 않게 한다
TOPIC_PER_TOPIC = 2
TOPIC_OVERLAP = 0.6
TOPIC_ARTICLES = 30
ALIAS_SHARE = 0.5
# 1장 표현 원칙: 매수·매도 신호나 주가 방향으로 읽힐 말은 비율과 상관없이 뺀다. 이 말이 든 낱말('순매수', '급등주', '산타랠리')도 뺀다
BAN_PARTS = ("매수", "매도", "급등", "급락", "폭등", "폭락", "상승", "하락", "반등", "랠리", "강세", "약세", "불기둥", "상한가", "하한가",
             "목표가", "목표주가", "저평가", "고평가", "추천", "최선호", "유망주", "수혜주", "투자의견", "비중확대", "비중축소")
# 다른 낱말의 일부로는 흔한 말이라('사자성어') 낱말 전체가 같을 때만 뺀다
BAN_WORDS = {"사자", "팔자", "호조", "탈환", "안착", "붕괴"}
# 평소 비율 비교로 다 걸러지지 않는 보도 상투어·시점 말. 짧게 유지한다(대부분은 비율 비교가 거른다)
STOP = {"예고", "전망", "공개", "출시", "최대", "최초", "돌파", "내년", "올해", "국내", "상반기", "하반기", "연말", "차세대", "본격", "확대",
        "강화", "추진", "개최", "기대", "기대감", "우려", "관심", "주목", "눈길", "속도", "박차", "턱밑", "창사", "이래"}

# nori 품사: 일반·고유 명사, 외국어, 숫자, 한자
NOUN = {"NNG", "NNP", "SL", "SN", "SH"}
# 이 품사 바로 뒤에 붙은 명사 접미사(XSN)는 낱말의 일부다('초박'+'형', '상용'+'화', '점유'+'율'). 단위 뒤('3개월'+'여')는 아니다
STEM = {"NNG", "NNP", "SL", "SH"}
# 낱말을 만들지 않고 덧붙기만 하는 접미사는 뗀다('주주들' → '주주', 'OLED용' → 'OLED', '혁신적' → '혁신')
LOOSE_SUFFIX = {"들", "용", "적", "님", "측", "간", "별", "씩", "쯤", "경", "여", "상"}
# 관형사·접두사는 어절 끝에 올 수 없다. 명사 뒤 끝에 있으면 nori가 낱말의 끝 글자를 잘못 태깅한 것이라 떼지 않는다
# ('동서울변환'+'소', '상'+'폐')
NEVER_LAST = {"XPN", "MM"}
# 조사로만 쓰이는 글자. 끝 글자가 이것이면 어절을 따로 분석해 보지 않고 조사로 뗀다. nori 사전에는 '대전의'·'이상이'·'품은'
# 같은 표제어가 있어, 이 글자까지 따로 분석해 붙이면 조사가 붙은 낱말이 생긴다
ONLY_PARTICLE = set("의이은는을를에와로서엔께")
_LETTER = re.compile(r"[가-힣A-Za-z]")
# 숫자에 짧은 단위만 붙은 것(5290선, 1130km, 12억)은 낱말로 치지 않는다. '2차전지'처럼 글자가 긴 것은 남긴다
_NUMUNIT = re.compile(r"^[\d.,]+[가-힣A-Za-z%]{0,2}$")


def words_of(title: str, tokens: list[tuple[int, int, str]], whole: frozenset[str] = frozenset(),
             doubt: set[str] | None = None) -> dict[str, str]:
    """제목과 그 nori 토큰(es.title_tokens) → {소문자 키: 원문 표기}.

    형태소 토막이 아니라 어절(띄어쓰기·문장부호로 끊긴 덩어리)을 낱말로 쓰고, 뒤에 붙은 조사·어미만 뗀다. nori는 사전에 없는
    고유명사를 '엔/조사+비디아', '보/동사+팡+글루+타이드'처럼 잘못 자르고 그 모양이 문장마다 달라서, 앞과 가운데는 품사를 보지
    않고 그대로 둔다. 용언 어절('밝혔다', '손잡고')은 명사로 끝나지 않아 뒤를 떼면 남는 것이 없다.

    nori는 낱말의 끝 글자를 조사로 잘못 떼기도 한다('인허'+'가', '공매'+'도'). 문장 안에서는 가릴 수 없어, 한 글자 조사를 뗄
    때마다 그 글자까지 붙인 어절을 doubt에 모아 주고, 부르는 쪽이 그 어절만 따로 분석해 한 낱말로 나온 것을 whole(소문자)로
    다시 넘기면 떼지 않는다."""
    raw = title.encode("utf-16-le")

    def text(s: int, e: int) -> str:
        return raw[2 * s:2 * e].decode("utf-16-le")

    def ends(run: list, last: bool) -> bool:
        s, e, tag = run[-1]
        after_noun = len(run) > 1 and run[-2][2] in NOUN
        if tag == "J" and e - s == 1 and after_noun and text(s, e) not in ONLY_PARTICLE:
            # 조사를 뗀 말이 금지어·상투어면 붙이지 않는다. 사전에 '붕괴도'·'주목도'가 한 낱말로 있어, 붙이면 낱말 전체가
            # 같을 때만 거르는 목록(BAN_WORDS, STOP)을 빠져나간다
            if banned(text(run[0][0], s).lower()):
                return False
            word = text(run[0][0], e)
            if doubt is not None:
                doubt.add(word)
            return word.lower() in whole
        # NEVER_LAST는 어절의 원래 끝 토큰일 때만 본다. 뒤를 떼다 드러난 것까지 남기면 '숙대입구역세권'이 '숙대입구역세'가 된다
        # '한'은 '투자한'·'반응한'의 어미가 관형사로 태깅된 것이라 남기지 않는다
        return (tag in NOUN or (tag in NEVER_LAST and after_noun and last and text(s, e) != "한")
                or (tag == "XSN" and len(run) > 1 and run[-2][2] in STEM and text(s, e) not in LOOSE_SUFFIX))
    runs = []
    for tok in tokens:
        if runs and runs[-1][-1][1] == tok[0]:
            runs[-1].append(tok)
        else:
            runs.append([tok])
    found = {}
    for run in runs:
        tail = run[-1]
        while run and not ends(run, run[-1] is tail):
            run.pop()
        if not run:
            continue
        surface = text(run[0][0], run[-1][1]).strip()
        # 글자가 둘은 있어야 낱말로 친다('제11', '8조1374' 같은 숫자 토막을 버린다)
        if len(_LETTER.findall(surface)) >= 2 and not _NUMUNIT.match(surface):
            found.setdefault(surface.lower(), surface)
    return found


def whole_words(doubt: set[str]) -> frozenset[str]:
    """doubt(끝 글자를 조사로 뗀 어절) 가운데 따로 분석하면 사전의 한 낱말로 나오는 것(소문자)."""
    asked = sorted(doubt)
    return frozenset(w.lower() for w, toks in zip(asked, es.title_tokens(asked) if asked else [])
                     if len(toks) == 1 and toks[0][2] in ("NNG", "NNP"))


def banned(word: str) -> bool:
    return word in BAN_WORDS or word in STOP or any(b in word for b in BAN_PARTS)


def frequent(keys_of: dict[str, list[tuple[str, str]]], words: dict[str, dict[str, str]]) -> dict[tuple, str]:
    """한 종목의 오늘 기사 30% 넘게(5건 초과) 나온 낱말 {(종목, 낱말): 표기}. 그 종목 이름·별칭('현대차')이거나 그날 그 종목의
    큰 사건('편광필름')이다. 둘은 오늘 기사만으로는 가를 수 없어 read가 평소 기사로 가른다. 기준은 story_groups(STORY_COMMON)와 같다."""
    per_key = Counter(k for keys in keys_of.values() for k in keys)
    df, surface = Counter(), {}
    for d, keys in keys_of.items():
        for w, s in words[d].items():
            surface.setdefault(w, s)
            df.update((k, w) for k in keys)
    return {kw: surface[kw[1]] for kw, c in df.items() if c > max(per_key[kw[0]] * es.STORY_COMMON, es.STORY_COMMON_MIN)}


def _flat(names: dict[tuple[str, str], str], keys_of: dict[str, list[tuple[str, str]]]) -> dict[tuple, str]:
    """종목 → 띄어쓰기를 뺀 소문자 이름. 낱말이 이 안에 들면 그 종목 이름의 일부다('삼성', 'nvidia')."""
    return {k: re.sub(r"\s", "", (names.get(k) or "").lower()) for keys in keys_of.values() for k in keys}


def _squash(text: str) -> str:
    return re.sub(r"\s", "", text.lower())


def alias_today(keys_of: dict[str, list[tuple[str, str]]], words: dict[str, dict[str, str]], titles: dict[str, str],
                flat: dict[tuple, str]) -> set[tuple]:
    """평소 기사 없이 오늘 기사만으로 가린 별칭 {(종목, 낱말)}. 읽는 기사는 모두 제목에 그 종목의 이름이나 별칭이 있으므로,
    제목에 종목 이름이 없는 기사는 별칭으로 걸린 기사다. 그런 기사 절반 넘게(5건 초과) 나온 낱말을 별칭으로 본다."""
    bare, df = Counter(), Counter()
    for d, keys in keys_of.items():
        for k in keys:
            # 이름은 낱말(이름의 일부 'nvidia')과 원문 둘 다로 찾는다. nori가 낱말로 내지 못하는 이름('휴젤')이 있다
            if not (any(w in flat[k] for w in words[d]) or (flat[k] and flat[k] in _squash(titles[d]))):
                bare[k] += 1
                df.update((k, w) for w in words[d])
    return {kw for kw, c in df.items() if c > max(bare[kw[0]] * ALIAS_SHARE, es.STORY_COMMON_MIN)}


def tally(keys_of: dict[str, list[tuple[str, str]]], words: dict[str, dict[str, str]], story_of: dict[str, int],
          flat: dict[tuple, str], own: set[tuple]) -> dict:
    """기사별 종목(keys_of)·낱말(words) → 낱말마다 든 기사(where)·든 이야기(stories)·걸린 종목(stocks)·가장 많이 쓰인 표기(label).
    금지어·상투어와, 그 기사가 걸린 종목의 이름에 든 말·own(그 종목의 이름·별칭으로 가려진 말)은 세지 않는다."""
    where, stories, stocks, shown = {}, {}, {}, {}
    for d, keys in keys_of.items():
        for w, surface in words[d].items():
            if banned(w) or any((k, w) in own or w in flat[k] for k in keys):
                continue
            where.setdefault(w, set()).add(d)
            # 같은 이야기(비슷한 제목 묶음)는 하나로 센다. 묶이지 않은 기사는 저마다 한 이야기다
            stories.setdefault(w, set()).add(story_of.get(d, d))
            stocks.setdefault(w, set()).update(keys)
            shown.setdefault(w, Counter())[surface] += 1
    return {"where": where, "stories": stories, "stocks": stocks, "label": {w: c.most_common(1)[0][0] for w, c in shown.items()}}


def choose(order: list[str], where: dict[str, set], stories: dict[str, set], stocks: dict[str, set]) -> list[str]:
    """기사 많은 순 낱말(order)에서 같은 토픽은 TOPIC_PER_TOPIC개까지만 골라 TOPIC_N개."""
    def near(a: str, b: str) -> bool:
        # 같은 보도자료도 매체마다 제목 낱말이 달라 기사끼리는 덜 겹친다. 이야기(제목 묶음)로도 본다
        return any(len(x[a] & x[b]) / min(len(x[a]), len(x[b])) >= TOPIC_OVERLAP for x in (where, stories))
    kept, groups = [], []
    for w in order:
        # 이미 고른 낱말의 일부이거나 그것을 품은 낱말('정비사업'과 '도시정비사업')이 같은 종목 기사에 있으면 같은 말이다.
        # 낱말이 어절 단위라 두 낱말의 기사는 겹치지 않으므로 종목으로 본다
        if any((w in k or k in w) and stocks[w] & stocks[k] for k in kept):
            continue
        for g in groups:
            # 묶음의 어느 낱말과든 겹치면(밀려난 낱말 포함) 같은 토픽 후보다. 다만 그 묶음에서 고른 낱말 모두와 이야기를 하나는
            # 나눠야 한다. 이 조건이 없으면 공통 낱말 하나('당뇨병')로 한 회사의 다른 이야기(출시와 임상 승인)가 한 토픽이 되어
            # 둘째 이야기가 통째로 밀려난다
            if any(near(w, m) for m in g["words"]) and all(stories[w] & stories[k] for k in g["kept"]):
                g["words"].append(w)
                if len(g["kept"]) < TOPIC_PER_TOPIC:
                    g["kept"].append(w)
                    kept.append(w)
                break
        else:
            groups.append({"words": [w], "kept": [w]})
            kept.append(w)
    return kept[:TOPIC_N]


def _at(row: dict) -> datetime:
    return datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))


def read(rows: list[dict], end: datetime, names: dict[tuple[str, str], str], index: str) -> dict:
    """기사 행(es.market_rows·topic_rows) → 기사(docs, 최신순)와 tally 결과, 이야기 수(n_stories)."""
    rows = sorted(rows, key=_at, reverse=True)
    # 한 기사가 두 종목 검색에 걸리면 종목마다 따로 색인된다(index_es.py). 기사 하나로 모으고 종목은 모두 남긴다
    docs = {}
    for r in rows:
        docs.setdefault(r["doc_id"], {"row": r, "keys": []})["keys"].append((r["market"], r["symbol"]))
    ids = list(docs)
    titles = [docs[d]["row"]["title"] for d in ids]
    tokens = es.title_tokens(titles) if ids else []
    doubt: set[str] = set()
    for title, t in zip(titles, tokens):
        words_of(title, t, doubt=doubt)
    whole = whole_words(doubt)
    words = {d: words_of(title, t, whole) for d, title, t in zip(ids, titles, tokens)}
    keys_of = {d: x["keys"] for d, x in docs.items()}
    story_of = {d: i for i, g in enumerate(es.story_groups(rows, top=len(rows))) for d in g["members"]}
    flat = _flat(names, keys_of)
    often = frequent(keys_of, words)
    own = set()
    if often:
        usual = {k: [_squash(t) for t in ts]
                 for k, ts in es.stock_titles(sorted({k for k, _ in often}), *_background(end), index).items()}
        guess = alias_today(keys_of, words, {d: x["row"]["title"] for d, x in docs.items()}, flat)
        for (k, w), surface in often.items():
            past, needle = usual[k], _squash(surface)
            # 그 종목의 평소 기사 제목에도 30% 넘게 나오던 말이면 이름·별칭이라 뺀다. 오늘만 많은 말은 그날의 사건이라 남긴다
            # (오늘 기사만 보고 뺐더니 신화인터텍 66건 중 63건에 나온 '편광필름'이 빠졌다). 평소 기사가 5건 미만인 종목(수집을 막
            # 시작한 종목)은 평소로 가를 수 없어 오늘 기사로 가린 별칭만 뺀다
            if (sum(needle in t for t in past) > len(past) * es.STORY_COMMON if len(past) >= es.STORY_COMMON_MIN
                    else (k, w) in guess):
                own.add((k, w))
    return {"docs": docs, "n_stories": len({story_of.get(d, d) for d in ids}), **tally(keys_of, words, story_of, flat, own)}


def _background(end: datetime) -> tuple[datetime, datetime]:
    """평소: 창 끝에서 TOPIC_GAP_DAYS일을 띄운 그 앞 TOPIC_DAYS일."""
    return end - timedelta(days=TOPIC_GAP_DAYS + TOPIC_DAYS), end - timedelta(days=TOPIC_GAP_DAYS)


def _pool(t: dict) -> list[str]:
    return sorted((w for w in t["where"] if len(t["where"][w]) >= TOPIC_MIN), key=lambda w: -len(t["where"][w]))


def unusual(t: dict, end: datetime, index: str) -> tuple[str | None, dict[str, int]]:
    """(낱말을 못 내는 까닭, 평소보다 유난히 많이 나온 낱말 → 평소 구간 기사 수(기사 많은 순))."""
    pool = _pool(t)[:TOPIC_POOL]
    if not pool:
        return None, {}
    # 배경은 색인 전체다(제목에 종목 이름이 없는 기사도 센다)
    n_prev, counts = es.phrase_counts([t["label"][w] for w in pool], *_background(end), index)
    if n_prev < TOPIC_BG_MIN:
        return "few_background", {}
    # 오늘 쪽을 기사가 아니라 이야기로 세는 까닭: 같은 보도자료 55건이 그 제목의 '출시'를 평소의 몇 배로 부풀린다.
    # 0으로 나누지 않게 배경에 반 건을 더한다
    return None, {w: bg for w, bg in zip(pool, counts)
                  if (len(t["stories"][w]) / t["n_stories"]) / ((bg + 0.5) / (n_prev + 1)) >= TOPIC_LIFT}


def build(rows: list[dict], end: datetime, names: dict[tuple[str, str], str], market: dict | None = None,
          index: str = es.NEWS) -> dict:
    """기사 행 → {results, count, reason, articles, unusual}.

    market이 없으면 시장 전체다: 평소와 견주어 낱말을 고르고, 그 판정(unusual)을 함께 준다. market(시장 전체의 build 결과)을 주면
    내 종목이다: 평소와 견주기는 시장 전체의 판정을 그대로 쓰고 그중 내 종목 기사에 3건 이상 나온 낱말만 고른다. 내 종목 기사만으로
    비율을 재면 분모가 작아 3건만 나와도 어느 낱말이든 5배를 넘는다.
    articles는 낱말(소문자)마다 그 낱말이 제목에 든 기사(최신순 TOPIC_ARTICLES건)이고 응답에는 넣지 않는다."""
    t = read(rows, end, names, index)
    docs = t["docs"]
    reason, ok = (market["reason"], market["unusual"]) if market else unusual(t, end, index)
    out = {"results": [], "count": len(docs), "reason": reason, "articles": {}, "unusual": ok}
    for w in choose([w for w in _pool(t) if w in ok], t["where"], t["stories"], t["stocks"]):
        out["results"].append({"text": t["label"][w], "count": len(t["where"][w]), "prev": ok[w]})
        out["articles"][w] = [{"title": docs[d]["row"]["title"], "url": docs[d]["row"]["url"],
                               "published_at": docs[d]["row"]["published_at"], "doc_id": d,
                               "symbols": [{"market": m, "symbol": s, "name": names.get((m, s))} for m, s in docs[d]["keys"]]}
                              for d in docs if d in t["where"][w]][:TOPIC_ARTICLES]
    return out


def _names(rows: list[dict]) -> dict[tuple[str, str], str]:
    keys = {(r["market"], r["symbol"]) for r in rows}
    return {(i.market, i.symbol): i.name for i in Instrument.objects.filter(
        market__in={m for m, _ in keys}, symbol__in={s for _, s in keys}) if (i.market, i.symbol) in keys}


def snapshot(scope: str, pairs: list[tuple[str, str]], now: datetime) -> dict:
    """그 회차의 토픽 낱말(build 결과에 범위·창을 붙인 것). 처음 부르면 만들어 다음 회차까지 캐시한다.
    창은 시장 브리핑과 같다(summary_slot까지 24시간). FeedUnavailable은 캐시하지 않고 그대로 올린다."""
    end = summary.summary_slot(now)

    def cached(who: str, make) -> dict:
        key = f"news-topics:{who}:{end:%Y-%m-%dT%H}"
        got = cache.get(key)
        if got is None:
            built, capped = make()
            got = {**built, "scope": who.split(":")[0], "from": (end - timedelta(hours=24)).isoformat(),
                   "to": end.isoformat(), "capped": capped, "method": METHOD}
            cache.set(key, got, summary.slot_expire(end, now))
        return got

    def make_market():
        parts = [es.market_rows(m, end) for m in summary.MARKET_NAME]
        rows = [r for p in parts for r in p]
        return build(rows, end, _names(rows)), any(len(p) >= es.BRIEFING_POOL for p in parts)

    def make_mine():
        rows = es.topic_rows(pairs, end)
        return build(rows, end, _names(rows), market), len(rows) >= es.FEED_STORY_POOL
    market = cached("market", make_market)
    if scope == "market":
        return market
    # 내 종목은 종목 구성이 같은 사용자끼리 같은 결과라 사용자가 아니라 구성으로 키를 잡는다(보유가 바뀌면 바로 새로 만든다)
    return cached("mine:" + hashlib.md5(repr(pairs).encode()).hexdigest(), make_mine)
