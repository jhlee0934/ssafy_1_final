"""뉴스 탭 시각화 세 안(이야기 버블·종목 이름 구름·워드 클라우드)을 실제 데이터로 견주려고 ES에서 재료를 꺼낸다.

비교용 시험판이다. 서비스가 쓰는 토픽 낱말 계산은 backend/feed/topics.py이고(명세서 4.4), 그쪽은 용언 품사 검사(PRED)를 뺐다.

읽기만 한다. build.py가 backend 컨테이너의 `manage.py shell`에 넣어 돌리고, '@@JSON@@'로 시작하는 줄을
template.html에 넣어 index.html을 만든다.
"""
import json
import re
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone

from django.conf import settings

from feed import es
from market.models import Instrument

# 개편 시안(2026-12-22-frontend-redesign/src/news.html)의 예시 보유·즐겨찾기와 같은 종목
PAIRS = [("kr", "000660"), ("kr", "035420"), ("kr", "005380"), ("us", "NVDA"), ("kr", "005930"), ("kr", "035720"),
         ("us", "AAPL"), ("kr", "373220"), ("us", "MSFT"), ("kr", "069500"), ("us", "TLT")]
STORY_N = 14
NAME_N = 40
WORD_N = 70
LIST_N = 700
# 토픽 낱말: 오늘 기사 3건 이상에 나오고, 이야기 수로 센 오늘 비율이 직전 30일 평소 비율의 5배를 넘는 낱말만 남긴다.
# 2배로는 '출시·최대·내년'이 남았다(보도자료가 몰린 날은 이런 말이 평소의 2~4배가 된다)
TOPIC_MIN = 3
TOPIC_LIFT = 5.0
TOPIC_POOL = 300
TOPIC_N = 60
TOPIC_DAYS = 30
# 같은 기사들에 함께 나오는 낱말(겹침 60% 이상)은 한 토픽으로 보고 기사 많은 순으로 2개까지만 쓴다
# (큰 보도자료 하나의 낱말이 구름을 다 채우지 않게)
TOPIC_PER_TOPIC = 2
TOPIC_OVERLAP = 0.6
# 서비스 규칙(매수·매도 신호를 내지 않는다)에 걸리는 말은 비율과 상관없이 뺀다
BAN = {"매수", "매도", "급등", "급락", "상승", "하락", "강세", "약세", "호조", "상한가", "하한가", "목표가", "폭등", "폭락", "사자", "팔자"}
# 통계로 다 걸러지지 않는 보도 상투어·시점 말. 짧게 유지한다(대부분은 평소 비율 비교가 거른다)
STOP = {"예고", "전망", "공개", "출시", "최대", "최초", "돌파", "내년", "올해", "국내", "상반기", "하반기", "연말", "차세대", "본격", "확대",
        "강화", "추진", "개최", "기대", "기대감", "우려", "관심", "주목", "눈길", "속도", "박차", "턱밑"}

now = datetime.now(timezone.utc)
end = es.anchor(now)
client = es._client(settings.ELASTICSEARCH_URL)
NAMES = {(i.market, i.symbol): i.name for i in Instrument.objects.all().only("market", "symbol", "name")}
name_of = lambda m, s: NAMES.get((m, s)) or s
TAGS = ["E", "IC", "J", "MAG", "MAJ", "MM", "NA", "NNB", "NNBC", "NNG", "NNP", "NP", "NR", "SC", "SE", "SF", "SH", "SL", "SN",
        "SP", "SSC", "SSO", "SY", "UNA", "UNKNOWN", "VA", "VCN", "VCP", "VSV", "VV", "VX", "XPN", "XR", "XSA", "XSN", "XSV"]


def analyze(texts, keep):
    """제목 목록 → 제목마다 [(시작, 끝, 토큰)] (위치는 그 제목 안의 UTF-16 단위). keep 품사만 남긴다.
    _analyze는 배열을 한 글로 이어 붙여 주므로(사이 1칸) 시작 위치로 제목을 되찾는다."""
    out = [[] for _ in texts]
    stop = [t for t in TAGS if t not in keep]
    for i in range(0, len(texts), 200):
        chunk = texts[i:i + 200]
        starts, pos = [], 0
        for t in chunk:
            starts.append(pos)
            pos += len(t.encode("utf-16-le")) // 2 + 1
        res = client.indices.analyze(tokenizer={"type": "nori_tokenizer", "decompound_mode": "none"},
                                     filter=[{"type": "nori_part_of_speech", "stoptags": stop}], text=chunk)
        for tok in res["tokens"]:
            j = bisect_right(starts, tok["start_offset"]) - 1
            out[i + j].append((tok["start_offset"] - starts[j], tok["end_offset"] - starts[j], tok["token"]))
    return out


def nouns(texts):
    """이전 방식: 명사 토큰을 낱개로."""
    return [{t.lower() for _, _, t in toks if len(t) >= 2} for toks in analyze(texts, {"NNG", "NNP", "SL"})]


NOUN = {"NNG", "NNP", "SL", "SN", "SH"}
PRED = {"VV", "VA", "VX", "VCP", "VCN", "EP"}
# 숫자에 짧은 단위만 붙은 것(5290선, 1130km, 12억)은 낱말로 치지 않는다. '2차전지'처럼 글자가 긴 것은 남긴다
NUMUNIT = re.compile(r"^[\d.,]+[가-힣A-Za-z%]{0,2}$")


def tagged(texts):
    """제목 목록 → 제목마다 [(시작, 끝, 품사)]. 모든 토큰을 품사와 함께 받는다."""
    out = [[] for _ in texts]
    for i in range(0, len(texts), 200):
        chunk = texts[i:i + 200]
        starts, pos = [], 0
        for t in chunk:
            starts.append(pos)
            pos += len(t.encode("utf-16-le")) // 2 + 1
        res = client.indices.analyze(tokenizer={"type": "nori_tokenizer", "decompound_mode": "none"}, explain=True,
                                     attributes=["leftPOS"], text=chunk)
        for tok in res["detail"]["tokenizer"]["tokens"]:
            j = bisect_right(starts, tok["start_offset"]) - 1
            out[i + j].append((tok["start_offset"] - starts[j], tok["end_offset"] - starts[j], tok["leftPOS"].split("(")[0]))
    return out


def phrases(texts):
    """고친 방식: 형태소 토막이 아니라 어절(띄어쓰기·문장부호로 끊긴 덩어리)을 낱말로 쓴다. 뒤에 붙은 조사·어미만 떼고
    앞과 가운데는 그대로 둔다. nori는 사전에 없는 고유명사를 '엔/조사+비디아', '보팡글+루/조사+타이드'처럼 잘못 자르기 때문이다.
    용언이 낀 어절('밝혔다')은 버린다. 제목마다 {소문자 키: 원문 표기}."""
    out = []
    for text, toks in zip(texts, tagged(texts)):
        raw = text.encode("utf-16-le")
        words = []
        for tok in toks:
            if words and words[-1][-1][1] == tok[0]:
                words[-1].append(tok)
            else:
                words.append([tok])
        found = {}
        for w in words:
            while w and w[-1][2] not in NOUN:
                w.pop()
            if not w or any(tag in PRED for _, _, tag in w):
                continue
            surface = raw[2 * w[0][0]:2 * w[-1][1]].decode("utf-16-le").strip()
            # 글자가 둘은 있어야 낱말로 친다('제11', '8조1374' 같은 숫자 토막을 버린다)
            if len(re.findall(r"[가-힣A-Za-z]", surface)) >= 2 and not NUMUNIT.match(surface):
                found.setdefault(surface.lower(), surface)
        out.append(found)
    return out


def topics(docs, groups, fg_end):
    """오늘 기사 제목의 낱말 중 평소(직전 30일)보다 유난히 많이 나온 것. (남긴 낱말, 흔해서 뺀 낱말, 같은 토픽이라 뺀 낱말)"""
    ids = list(docs)
    # 같은 이야기(비슷한 제목 묶음)는 하나로 센다. 묶이지 않은 기사는 저마다 한 이야기다
    grouped = {d: i for i, g in enumerate(groups) for d in g["members"]}
    sid = lambda d: grouped.get(d, d)
    n_stories = len({sid(d) for d in ids})
    found = phrases([docs[d]["row"]["title"] for d in ids])
    # 한 종목 기사 30% 넘게 나오는 낱말(그 종목 이름·별칭)은 뺀다. story_groups의 STORY_COMMON과 같은 기준
    per_key = Counter(k for d in ids for k in docs[d]["keys"])
    key_df = Counter((k, w) for d, f in zip(ids, found) for k in docs[d]["keys"] for w in f)
    own = {(k, w) for (k, w), c in key_df.items() if c > max(per_key[k] * es.STORY_COMMON, es.STORY_COMMON_MIN)}
    art, shown, stories, where = Counter(), {}, {}, {}
    for d, f in zip(ids, found):
        for key, surface in f.items():
            if key in BAN or key in STOP or any((k, key) in own for k in docs[d]["keys"]):
                continue
            art[key] += 1
            shown.setdefault(key, Counter())[surface] += 1
            stories.setdefault(key, set()).add(sid(d))
            where.setdefault(key, set()).add(d)
    pool = [w for w, c in art.most_common(TOPIC_POOL) if c >= TOPIC_MIN]
    if not pool:
        return [], [], [], {}
    label = {w: shown[w].most_common(1)[0][0] for w in pool}
    # 배경: 범위와 상관없이 색인 전체의 직전 30일(오늘 창 바로 앞). 종목마다 따로 색인되므로 doc_id로 센다
    res = es.search(es.NEWS, {"size": 0, "query": {"range": {"published_at": {
        "gte": (fg_end - timedelta(days=TOPIC_DAYS + 1)).isoformat(), "lt": (fg_end - timedelta(days=1)).isoformat()}}},
        "aggs": {"n": {"cardinality": {"field": "doc_id"}},
                 "w": {"filters": {"filters": {w: {"match_phrase": {"title": label[w]}} for w in pool}},
                       "aggs": {"u": {"cardinality": {"field": "doc_id"}}}}}})
    n_bg = res["aggregations"]["n"]["value"]
    passed, common = [], []
    for w in pool:
        bg = res["aggregations"]["w"]["buckets"][w]["u"]["value"]
        # 배경에 한 번도 없던 낱말도 0으로 나누지 않게 반 건을 더한다
        lift = (len(stories[w]) / n_stories) / ((bg + 0.5) / (n_bg + 1))
        r = {"text": label[w], "count": art[w], "stories": len(stories[w]), "prev": bg, "lift": round(lift, 1), "key": w}
        (passed if lift >= TOPIC_LIFT else common).append(r)
    kept, capped, heads = [], [], []
    for r in passed:
        mine = where[r["key"]]
        for head, members in heads:
            if len(mine & head) / min(len(mine), len(head)) >= TOPIC_OVERLAP:
                # 이미 든 낱말의 일부이거나 그것을 품은 낱말('정비사업'과 '도시정비사업')은 같은 말이라 더하지 않는다
                same = any(r["key"] in m or m in r["key"] for m in members)
                if len(members) < TOPIC_PER_TOPIC and not same:
                    members.append(r["key"])
                    kept.append(r)
                else:
                    capped.append(r)
                break
        else:
            heads.append((mine, [r["key"]]))
            kept.append(r)
    strip = lambda rs: [{k: v for k, v in r.items() if k != "key"} for r in rs]
    return strip(kept[:TOPIC_N]), strip(common[:40]), strip(capped[:40]), {
        "articles": len(ids), "stories": n_stories, "background": n_bg}


def scope(rows, counts, fg_end, topic_rows=None):
    """rows: 최신순 기사 행(종목마다 한 줄). counts: (market, symbol, 24시간 건수, 그 전 7일 건수)."""
    rows = sorted(rows, key=lambda r: r["published_at"], reverse=True)
    docs = {}
    for r in rows:
        docs.setdefault(r["doc_id"], {"row": r, "keys": []})["keys"].append((r["market"], r["symbol"]))

    groups = es.story_groups(rows, top=STORY_N)
    story_of = {d: g["doc_id"] for g in groups for d in g["members"]}
    stories = [{"id": g["doc_id"], "title": g["title"], "url": g["url"], "count": g["count"],
                "who": [name_of(x["market"], x["symbol"]) for x in g["symbols"]]} for g in groups]
    # 묶음 크기 분포: 2건 이상 묶인 이야기가 몇 개나 되는지 본다(버블이 채워지는지)
    all_groups = es.story_groups(rows, top=10 ** 6)

    names = sorted(({"name": name_of(m, s), "market": m, "symbol": s, "count_24h": c24, "ratio": es.ratio_of(c24, prev)}
                    for m, s, c24, prev in counts), key=lambda r: -r["ratio"])

    ids = list(docs)
    toks = nouns([docs[d]["row"]["title"] for d in ids])
    # 그 기사가 걸린 종목의 이름에 든 낱말은 뺀다(삼성전자 기사에는 늘 '삼성전자'가 있다)
    keys = sorted({k for x in docs.values() for k in x["keys"]})
    own = {k: ws | {name_of(*k).lower()} for k, ws in zip(keys, nouns([name_of(*k) for k in keys]))}
    df = Counter()
    for d, ws in zip(ids, toks):
        drop = set().union(*(own[k] for k in docs[d]["keys"]))
        df.update(ws - drop)
    words = [{"text": w, "count": c} for w, c in df.most_common(WORD_N)]
    # 토픽 낱말은 제목에 종목 이름이 있는 기사만 쓴다(본문에만 이름이 스친 기사의 낱말이 섞이지 않게)
    if topic_rows is None:
        kept, common, capped, totals = topics(docs, all_groups, fg_end)
    else:
        hit = {}
        for r in sorted(topic_rows, key=lambda r: r["published_at"], reverse=True):
            hit.setdefault(r["doc_id"], {"row": r, "keys": []})["keys"].append((r["market"], r["symbol"]))
        kept, common, capped, totals = topics(hit, es.story_groups(topic_rows, top=10 ** 6), fg_end)
        # 낱말을 눌렀을 때 목록 건수가 맞도록, 토픽을 뽑은 기사도 목록에 넣는다
        for d, x in hit.items():
            docs.setdefault(d, x)
        ids = list(docs)

    keep = [d for d in ids if d in story_of][:LIST_N] + [d for d in ids if d not in story_of][:LIST_N]
    keep.sort(key=lambda d: docs[d]["row"]["published_at"], reverse=True)
    items = [{"title": docs[d]["row"]["title"], "url": docs[d]["row"]["url"], "at": docs[d]["row"]["published_at"],
              "who": [name_of(*k) for k in docs[d]["keys"]], "story": story_of.get(d)} for d in keep]
    return {"articles": len(docs), "stories": stories, "story_sizes": sorted((g["count"] for g in all_groups), reverse=True)[:40],
            "names": names, "words": words, "topics": kept, "common": common, "capped": capped, "totals": totals, "items": items}


def window_counts(extra):
    body = {"size": 0, "query": es._window_query(end, extra), "aggs": {
        "by": {"multi_terms": {"terms": [{"field": "market"}, {"field": "symbol"}], "size": 20000},
               "aggs": {"recent": es._window_aggs(end)["recent"]}}}}
    return {(b["key"][0], b["key"][1]): (b["recent"]["doc_count"], b["doc_count"] - b["recent"]["doc_count"])
            for b in es.search(es.NEWS, body)["aggregations"]["by"]["buckets"]}


mine_counts = window_counts([es._pairs_query(PAIRS)])
mine = scope(es._rows(es._pairs_query(PAIRS), now, es.FEED_STORY_POOL, es.NEWS, es._STORY_SOURCE),
             [(m, s, *mine_counts.get((m, s), (0, 0))) for m, s in PAIRS], now,
             es._rows({"bool": {"filter": [es._pairs_query(PAIRS), {"term": {"title_hit": True}}]}}, now, es.FEED_STORY_POOL,
                      es.NEWS, es._STORY_SOURCE))

all_counts = window_counts([])
ranked = sorted(((m, s, c24, prev) for (m, s), (c24, prev) in all_counts.items() if c24 >= es.MIN_24H),
                key=lambda c: -es.ratio_of(c[2], c[3]))[:NAME_N]
market = scope(es.market_rows("kr", end) + es.market_rows("us", end), ranked, end)

print("@@JSON@@" + json.dumps({"now": now.isoformat(timespec="seconds"), "anchor": end.isoformat(timespec="seconds"),
                               "mine": mine, "market": market}))
