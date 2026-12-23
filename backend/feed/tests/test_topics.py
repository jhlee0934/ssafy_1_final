"""토픽 낱말: 낱말 고르기는 손으로 만든 입력으로, 분석·질의는 실제 ES 임시 색인(없으면 건너뜀)으로 보고,
뷰는 topics.snapshot을 목으로 바꾼다."""
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from feed import es as feed_es
from feed import topics
from feed.tests.test_news import EsCase
from market.models import Instrument, Watchlist
from portfolio.models import Holding, Portfolio
from risk.tests.test_evaluate import LOCMEM


class WordsOfTests(SimpleTestCase):
    def test_missplit_proper_noun_stays_whole(self):
        # nori가 사전에 없는 이름을 조사와 토막으로 자른 모양 그대로다. 뒤의 조사만 떼고 앞·가운데는 붙인다
        title = "엔비디아가 보팡글루타이드 승인"
        tokens = [(0, 1, "J"), (1, 4, "NNG"), (4, 5, "J"),
                  (6, 7, "NNP"), (7, 8, "NNP"), (8, 9, "NNG"), (9, 10, "J"), (10, 13, "NNG"), (14, 16, "NNG")]
        assert topics.words_of(title, tokens) == {"엔비디아": "엔비디아", "보팡글루타이드": "보팡글루타이드", "승인": "승인"}

    def test_verb_tagged_piece_inside_a_name(self):
        # 같은 이름이 다른 문장에서는 동사·부사 토막으로 잘린다(실제 nori 결과). 그래도 한 낱말이다
        tokens = [(0, 1, "VV"), (1, 2, "MAG"), (2, 4, "MAG"), (4, 7, "NNG"), (8, 10, "NNG")]
        assert topics.words_of("보팡글루타이드 계약", tokens) == {"보팡글루타이드": "보팡글루타이드", "계약": "계약"}

    def test_drops_predicates_and_number_units(self):
        title = "손잡고 5290선 HBM4 12억 제11"
        tokens = [(0, 2, "VV"), (2, 3, "E"), (4, 8, "SN"), (8, 9, "NNG"), (10, 13, "SL"), (13, 14, "SN"),
                  (15, 17, "SN"), (17, 18, "NR"), (19, 20, "XPN"), (20, 22, "SN")]
        # 표기는 원문 대소문자 그대로, 키는 소문자
        assert topics.words_of(title, tokens) == {"hbm4": "HBM4"}

    def test_suffix(self):
        # 낱말을 만드는 접미사는 남기고('초박형'), 덧붙기만 하는 접미사('용', '들')와 단위 뒤 접미사('여')는 뗀다
        title = "초박형 OLED용 주주들이 3개월여"
        tokens = [(0, 2, "NNG"), (2, 3, "XSN"), (4, 8, "SL"), (8, 9, "XSN"), (10, 12, "NNG"), (12, 13, "XSN"), (13, 14, "J"),
                  (15, 16, "SN"), (16, 18, "NNBC"), (18, 19, "XSN")]
        assert topics.words_of(title, tokens) == {"초박형": "초박형", "oled": "OLED", "주주": "주주"}


    def test_last_syllable_tagged_as_prefix_stays(self):
        # 접두사·관형사는 어절 끝에 올 수 없다. nori가 낱말의 끝 글자를 그렇게 태깅한 것이라 떼지 않는다
        title = "동서울변환소 상폐 숙대입구역세권"
        tokens = [(0, 2, "NNG"), (2, 3, "J"), (3, 5, "NNG"), (5, 6, "XPN"), (7, 8, "NNG"), (8, 9, "XPN"),
                  (10, 12, "NNP"), (12, 14, "NNG"), (14, 15, "NNG"), (15, 16, "MM"), (16, 17, "XSN")]
        # 뒤를 떼다 드러난 관형사('세')는 끝 토큰이 아니었으므로 함께 뗀다
        assert set(topics.words_of(title, tokens).values()) == {"동서울변환소", "상폐", "숙대입구역"}

    def test_last_syllable_tagged_as_particle(self):
        title = "재건축 인허가는 삼성전자가 대전의"
        tokens = [(0, 3, "NNG"), (4, 6, "NNG"), (6, 7, "J"), (7, 8, "J"), (9, 13, "NNP"), (13, 14, "J"), (15, 17, "NNP"), (17, 18, "J")]
        doubt = set()
        # 문장 안에서는 '인허가'의 '가'와 '삼성전자가'의 '가'를 가를 수 없다. 둘 다 떼고, 따로 분석해 볼 어절을 모아 준다.
        # 조사로만 쓰이는 글자('의')는 모으지 않는다
        assert set(topics.words_of(title, tokens, doubt=doubt).values()) == {"재건축", "인허", "삼성전자", "대전"}
        assert doubt == {"인허가", "삼성전자가"}
        # 따로 분석해 한 낱말로 나온 어절만 붙여 둔다
        assert set(topics.words_of(title, tokens, frozenset({"인허가"})).values()) == {"재건축", "인허가", "삼성전자", "대전"}

    def test_glued_particle_cannot_hide_a_banned_word(self):
        # 사전에 '붕괴도'가 한 낱말로 있다. 붙이면 '붕괴'(금지어)가 걸러지지 않으므로 조사를 뗀다
        title = "코스피 붕괴도 지속"
        tokens = [(0, 3, "NNP"), (4, 6, "NNG"), (6, 7, "J"), (8, 10, "NNG")]
        assert set(topics.words_of(title, tokens, frozenset({"붕괴도"})).values()) == {"코스피", "붕괴", "지속"}

    def test_verb_ending_tagged_as_determiner_is_cut(self):
        # '투자한'의 '한'은 어미인데 nori가 관형사로 태깅한다. 끝의 관형사라도 남기지 않는다
        assert topics.words_of("투자한 삼성", [(0, 2, "NNG"), (2, 3, "MM"), (4, 6, "NNP")]) == {"투자": "투자", "삼성": "삼성"}


K = ("kr", "005380")


class OwnNameTests(SimpleTestCase):
    def test_frequent(self):
        # 8건 중 8건에 나온 말만 후보다(5건은 '5건 초과'가 아니다). 이름인지 사건인지는 여기서 가르지 않는다
        keys_of = {f"d{i}": [K] for i in range(8)}
        words = {d: {"현대차": "현대차", "편광필름": "편광필름"} for d in keys_of}
        for d in list(words)[:5]:
            words[d]["신차"] = "신차"
        assert topics.frequent(keys_of, words) == {(K, "현대차"): "현대차", (K, "편광필름"): "편광필름"}

    def test_alias_today(self):
        us = ("us", "NVDA")
        keys_of = {f"d{i}": [us] for i in range(8)}
        # 제목에 종목 이름(nvidia)이 없는 7건은 별칭으로 걸린 기사다. 그 7건 모두에 나온 말이 별칭이다
        words = {d: {"엔비디아": "엔비디아"} for d in list(keys_of)[:7]}
        words["d7"] = {"nvidia": "NVIDIA", "출하량": "출하량"}
        for d in ("d0", "d1", "d2"):
            words[d]["출하량"] = "출하량"
        titles = dict.fromkeys(keys_of, "엔비디아 소식")
        assert topics.alias_today(keys_of, words, titles, {us: "nvidiacorporation-commonstock"}) == {(us, "엔비디아")}

    def test_alias_today_needs_titles_without_the_name(self):
        # 제목마다 종목 이름이 있으면 별칭으로 걸린 기사가 없다. 모든 기사에 나온 '편광필름'은 별칭이 아니라 그날의 사건이다
        keys_of = {f"d{i}": [K] for i in range(8)}
        words = {d: {"신화인터텍": "신화인터텍", "편광필름": "편광필름"} for d in keys_of}
        titles = dict.fromkeys(keys_of, "신화인터텍, 편광필름 공급")
        assert topics.alias_today(keys_of, words, titles, {K: "신화인터텍"}) == set()
        # nori가 이름을 낱말로 내지 못해도('휴젤') 제목 원문에 이름이 있으면 별칭으로 걸린 기사가 아니다
        words = {d: {"부패방지": "부패방지"} for d in keys_of}
        titles = dict.fromkeys(keys_of, "휴젤, 부패방지 인증 획득")
        assert topics.alias_today(keys_of, words, titles, {K: "휴젤"}) == set()


class TallyTests(SimpleTestCase):
    def test_drops_banned_and_own_name(self):
        a, b = ("kr", "005930"), ("kr", "000660")
        keys_of = {"d1": [a], "d2": [b]}
        words = {"d1": {w: w for w in ("삼성전자", "삼성", "급등", "순매수", "산타랠리", "출시", "파운드리", "삼전")},
                 "d2": {w: w for w in ("삼성전자", "hbm4")}}
        t = topics.tally(keys_of, words, {}, {a: "삼성전자", b: ""}, {(a, "삼전")})
        # 금지어('순매수'는 '매수'를, '산타랠리'는 '랠리'를 품는다)·상투어는 빠지고, 종목 이름과 별칭은 그 종목 기사에서만 빠진다
        assert t["where"] == {"파운드리": {"d1"}, "삼성전자": {"d2"}, "hbm4": {"d2"}}
        assert t["stocks"]["hbm4"] == {b} and t["label"]["hbm4"] == "hbm4"

    def test_same_story_counts_once(self):
        keys_of = {"d1": [K], "d2": [K], "d3": [K]}
        words = {d: {"수소전기": "수소전기"} for d in keys_of}
        t = topics.tally(keys_of, words, {"d1": 0, "d2": 0}, {K: ""}, set())
        assert len(t["where"]["수소전기"]) == 3 and len(t["stories"]["수소전기"]) == 2


class UnusualTests(SimpleTestCase):
    T = {"where": {"반도체": set(range(5)), "수출통제법": set(range(10, 15)), "드문말": {20}},
         "label": {"반도체": "반도체", "수출통제법": "수출통제법", "드문말": "드문말"}, "n_stories": 100}
    T["stories"] = T["where"]

    def test_usual_words_dropped(self):
        with mock.patch("feed.es.phrase_counts", return_value=(10_000, [300, 10])) as m:
            reason, ok = topics.unusual(self.T, NOW, "news")
        # 반도체: 오늘 5% ÷ 평소 3% = 1.7배. 수출통제법: 5% ÷ 0.1% = 48배. 3건 미만인 낱말은 배경을 묻지도 않는다
        assert (reason, ok) == (None, {"수출통제법": 10}) and m.call_args.args[0] == ["반도체", "수출통제법"]

    def test_few_background(self):
        with mock.patch("feed.es.phrase_counts", return_value=(999, [0, 0])):
            assert topics.unusual(self.T, NOW, "news") == ("few_background", {})


class ChooseTests(SimpleTestCase):
    def pick(self, where, stories=None, stocks=None):
        return topics.choose(list(where), where, stories or where, stocks or {w: {K} for w in where})

    def test_same_topic_two_words(self):
        docs = set(range(6))
        where = {"수소전기": docs, "광역버스": docs, "저상": docs, "충전": docs - {5}, "금정역": {10, 11, 12}}
        assert self.pick(where) == ["수소전기", "광역버스", "금정역"]

    def test_linked_by_story_and_through_dropped_word(self):
        # 매체마다 제목 낱말이 달라 '차단'과 '침해'는 기사가 절반만 겹치지만 같은 이야기다.
        # '권리'는 밀려난 '제재'하고만 겹친다. 그래도 같은 토픽이다
        where = {"차단": {1, 2, 3, 4}, "침해": {3, 4, 5, 6}, "제재": {5, 6, 7}, "권리": {6, 7}, "금정역": {20, 21, 22}}
        stories = {"차단": {"a", "b"}, "침해": {"a", "b"}, "제재": {"b"}, "권리": {"b"}, "금정역": {"x"}}
        assert self.pick(where, stories) == ["차단", "침해", "금정역"]

    def test_other_story_of_same_company_is_its_own_topic(self):
        # '당뇨병'은 출시 기사와 임상 기사에 다 나온다. 그 낱말 하나로 두 이야기가 한 토픽이 되면 임상 쪽이 통째로 밀려난다.
        # 묶음에 들려면 이미 고른 낱말 모두와 이야기를 하나는 나눠야 한다
        where = {"당뇨병": set(range(10)), "엠파가드": set(range(5)), "보팡글루타이드": set(range(5, 10)), "승인": set(range(5, 10))}
        stories = {"당뇨병": {"출시", "임상"}, "엠파가드": {"출시"}, "보팡글루타이드": {"임상"}, "승인": {"임상"}}
        assert self.pick(where, stories) == ["당뇨병", "엠파가드", "보팡글루타이드", "승인"]

    def test_part_of_chosen_word_dropped(self):
        # 낱말이 어절 단위라 두 낱말의 기사는 겹치지 않는다. 같은 종목 기사면 같은 말로 본다
        where = {"도시정비사업": {1, 2, 3}, "정비사업": {4, 5, 6}}
        assert self.pick(where) == ["도시정비사업"]
        other = ("kr", "047040")
        assert self.pick(where, stocks={"도시정비사업": {K}, "정비사업": {other}}) == ["도시정비사업", "정비사업"]


NOW = datetime.now(timezone.utc)


def doc(i, symbol, title, days_ago=0.0, market="kr"):
    t = NOW - timedelta(days=days_ago, minutes=i + 1)
    return {"doc_id": f"{symbol}-{days_ago}-{i}", "market": market, "symbol": symbol, "title": title, "description": "",
            "link": f"https://n.news.naver.com/{symbol}/{i}", "originallink": "", "published_at": t.isoformat(), "title_hit": True}


class BuildTests(EsCase):
    docs = (
        # 오늘: 한 이야기 5건(낱말 넷이 같은 기사들에 있다), 흔한 낱말 4건, 금지어가 든 이야기 4건
        [doc(i, "000660", f"엔비디아가 보팡글루타이드 계약 체결 {x}") for i, x in enumerate(["속보", "종합", "상보", "해설", "분석"])]
        + [doc(i, "005930", f"반도체 {x}") for i, x in enumerate(["수요 점검", "재고 흐름", "설비 계획", "인력 채용"])]
        + [doc(i, "035420", f"수출통제법 급등 {x}") for i, x in enumerate(["개장", "오전", "오후", "마감"])]
        # 한 종목의 오늘 기사마다 나오는 두 낱말: 평소에도 늘 나오던 별칭과 오늘만 나온 사건
        + [doc(i, "005380", f"현대차 편광필름 {x}") for i, x in enumerate(["공장", "노조", "임금", "수출", "환율", "부품", "물류", "채용"])]
        # 그 사건은 창이 시작하기 전(1.5일 전)에 터졌다. 이 기사들을 그 종목의 평소로 세면 '편광필름'이 별칭이 된다
        + [doc(i, "005380", f"현대차 편광필름 착공 {i}", days_ago=1.5) for i in range(60, 66)]
        # 제목에 종목 이름이 없는 기사는 읽지 않는다
        + [{**doc(i, "000660", "방류수 점검 결과 발표"), "title_hit": False} for i in range(20, 24)]
        # 평소(3일을 띄운 그 앞 30일): 다섯에 둘은 '반도체'가 있다
        + [doc(i, "005930", f"반도체 업황 {i}", days_ago=5 + i % 20) for i in range(20)]
        + [doc(i, "035420", f"기타 소식 {i}", days_ago=5 + i % 20) for i in range(20, 40)]
        + [doc(i, "005380", f"현대차 실적 발표 {i}", days_ago=5 + i % 20) for i in range(40, 50)]
    )
    PAIRS = [("kr", "000660"), ("kr", "005930"), ("kr", "035420"), ("kr", "005380")]
    NAMES = {("kr", "000660"): "SK하이닉스", ("kr", "005380"): "현대자동차"}

    def build(self, pairs=PAIRS, market=None):
        rows = feed_es.topic_rows(pairs, NOW, index=self.index)
        return topics.build(rows, NOW, self.NAMES, market, index=self.index)

    def test_topics(self):
        with mock.patch.object(topics, "TOPIC_BG_MIN", 10):
            out = self.build()
        assert out["count"] == 21 and out["reason"] is None
        # 토막('비디아', '타이드')이 아니라 온 낱말이고, 같은 토픽은 2개까지('계약', '체결'은 빠진다), 평소에도 많은 '반도체'와
        # 금지어 '급등'은 없다. 종목 표에 없는 별칭 '현대차'는 빠지고 같은 기사들의 '편광필름'은 남는다
        assert [(r["text"], r["count"], r["prev"]) for r in out["results"]] == [
            ("편광필름", 8, 0), ("엔비디아", 5, 0), ("보팡글루타이드", 5, 0), ("수출통제법", 4, 0)]
        # 밀려난 낱말도 평소보다 많이 나온 낱말이다(내 종목 범위가 쓴다)
        assert {"계약", "체결"} <= set(out["unusual"]) and "반도체" not in out["unusual"]
        rows = out["articles"]["엔비디아"]
        assert len(rows) == 5 and rows[0]["title"].endswith("속보")
        assert rows[0]["symbols"] == [{"market": "kr", "symbol": "000660", "name": "SK하이닉스"}]
        assert set(rows[0]) == {"title", "url", "published_at", "doc_id", "symbols"}

    def test_mine_uses_market_judgement(self):
        with mock.patch.object(topics, "TOPIC_BG_MIN", 10):
            market = self.build()
            # 내 종목 기사만으로 비율을 재면 '반도체'(9건 중 4건)도 5배를 넘는다. 시장 판정을 쓰므로 빠진다
            out = self.build([("kr", "000660"), ("kr", "005930")], market)
        assert out["count"] == 9
        assert [(r["text"], r["count"]) for r in out["results"]] == [("엔비디아", 5), ("보팡글루타이드", 5)]

    def test_few_background(self):
        out = self.build()
        assert out["results"] == [] and out["reason"] == "few_background" and out["count"] == 21
        # 시장 쪽이 낱말을 못 내면 내 종목도 같은 까닭으로 못 낸다
        mine = self.build([("kr", "000660")], out)
        assert mine["results"] == [] and mine["reason"] == "few_background"

    def test_no_rows(self):
        assert topics.build([], NOW, {}, index=self.index) == {"results": [], "count": 0, "reason": None, "articles": {}, "unusual": {}}


class AliasTests(EsCase):
    docs = (
        # 평소 기사가 없는 종목(수집을 막 시작한 미국 종목): 이름은 영문인데 제목은 모두 별칭으로 쓴다
        [doc(i, "NVDA", f"엔비디아 메가스피드 {x}", market="us") for i, x in enumerate(["조사", "제재", "수출", "공급"])]
        + [doc(i, "NVDA", f"엔비디아 {x}", market="us") for i, x in enumerate(["실적", "배당", "인수", "증설"], 10)]
        # 평소 제목에 별칭이 다른 낱말의 일부로만 나오는 종목('네이버페이', '팀네이버')
        + [doc(i, "035420", f"네이버 클립 {x}") for i, x in enumerate(["개편", "광고", "창작자", "수익"])]
        + [doc(i, "035420", f"네이버 {x}") for i, x in enumerate(["검색", "지도", "웹툰", "쇼핑"], 10)]
        + [doc(i, "035420", f"네이버페이 혜택 {i}", days_ago=5 + i) for i in range(3)]
        + [doc(i, "035420", f"팀네이버 발표 {i}", days_ago=5 + i) for i in range(3, 6)]
        + [doc(i, "005930", f"기타 소식 {i}", days_ago=5 + i % 20) for i in range(40)])
    NAMES = {("us", "NVDA"): "NVIDIA Corporation - Common Stock", ("kr", "035420"): "NAVER"}

    def words(self, key):
        rows = feed_es.topic_rows([key], NOW, index=self.index)
        with mock.patch.object(topics, "TOPIC_BG_MIN", 10):
            out = topics.build(rows, NOW, self.NAMES, index=self.index)
        return out["count"], [(r["text"], r["count"]) for r in out["results"]]

    def test_alias_dropped_without_background(self):
        assert self.words(("us", "NVDA")) == (8, [("메가스피드", 4)])

    def test_alias_counted_in_raw_usual_titles(self):
        # 평소 제목을 낱말이나 구문 검색으로 세면 '네이버'가 0건이라 별칭이 아닌 것이 되어 가장 큰 낱말로 뜬다.
        # 실제 색인에서 낱말로는 100건 중 29건, 원문으로는 98건이었다
        assert self.words(("kr", "035420")) == (8, [("클립", 4)])


class WholeWordTests(EsCase):
    docs = ([doc(i, "015760", f"한전 동서울변환소 인허가 절차 {x}") for i, x in enumerate(["착수", "지연", "협의", "완료"])]
            + [doc(i, "015760", f"삼성전자가 주가 방어 {x}") for i, x in enumerate(["총력", "나서", "선언"], 10)]
            + [doc(i, "005930", f"기타 소식 {i}", days_ago=5 + i % 20) for i in range(40)])

    def test_whole_words_from_dictionary(self):
        # 실제 nori: '인허가'와 '주가'는 따로 분석하면 한 낱말이고 '삼성전자가'는 낱말+조사다
        assert topics.whole_words({"인허가", "주가", "삼성전자가", "대전의"}) >= {"인허가", "주가"}
        assert "삼성전자가" not in topics.whole_words({"삼성전자가"})

    def test_last_syllable_not_cut(self):
        rows = feed_es.topic_rows([("kr", "015760")], NOW, index=self.index)
        with mock.patch.object(topics, "TOPIC_BG_MIN", 10):
            out = topics.build(rows, NOW, {}, index=self.index)
        # 고르기 전(평소보다 많이 나온 낱말 전부)에 온 낱말이 있고 토막은 없다
        assert {"동서울변환소", "인허가", "주가", "삼성전자"} <= set(out["unusual"])
        assert not {"동서울변환", "인허", "삼성전자가"} & set(out["unusual"])


BUILT = {"results": [{"text": "HBM4", "count": 5, "prev": 1}], "count": 40, "reason": None,
         "articles": {"hbm4": [{"title": "t", "url": "u", "published_at": "p", "doc_id": "d", "symbols": []}]}, "unusual": {"hbm4": 1}}


@override_settings(CACHES=LOCMEM)
class SnapshotTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_market_built_once_per_slot(self):
        now = datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc)  # 10:30 KST → 10시까지 24시간
        with mock.patch("feed.es.market_rows", return_value=[]) as rows, \
                mock.patch("feed.topics.build", return_value=dict(BUILT)) as build:
            a = topics.snapshot("market", [], now)
            b = topics.snapshot("market", [], now + timedelta(minutes=20))
        assert a == b and build.call_count == 1 and {c.args[0] for c in rows.call_args_list} == {"kr", "us"}
        assert (a["scope"], a["method"], a["capped"]) == ("market", "news-topics@1", False)
        assert (a["from"], a["to"]) == ("2026-12-21T10:00:00+09:00", "2026-12-22T10:00:00+09:00")

    def test_mine_keyed_by_holdings(self):
        now = datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc)
        with mock.patch("feed.es.market_rows", return_value=[]), mock.patch("feed.es.topic_rows", return_value=[]) as rows, \
                mock.patch("feed.topics.build", return_value=dict(BUILT)) as build:
            a = topics.snapshot("mine", [("kr", "005930")], now)
            topics.snapshot("mine", [("kr", "005930")], now)
            # 보유가 바뀌면 캐시를 기다리지 않고 새로 만든다
            topics.snapshot("mine", [("kr", "005930"), ("us", "AAPL")], now)
        # 시장 전체 한 번(내 종목이 그 판정을 쓴다) + 종목 구성마다 한 번
        assert build.call_count == 3 and rows.call_args_list[0].args[0] == [("kr", "005930")]
        assert a["scope"] == "mine" and build.call_args_list[1].args[3]["scope"] == "market"

    def test_unavailable_not_cached(self):
        now = datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc)
        with mock.patch("feed.es.market_rows", side_effect=feed_es.FeedUnavailable("x")):
            with self.assertRaises(feed_es.FeedUnavailable):
                topics.snapshot("market", [], now)
        with mock.patch("feed.es.market_rows", return_value=[]), mock.patch("feed.topics.build", return_value=dict(BUILT)):
            assert topics.snapshot("market", [], now)["results"] == BUILT["results"]


SNAP = {**BUILT, "scope": "market", "from": "f", "to": "t", "capped": False, "method": "news-topics@1"}


class TopicViewTests(TestCase):
    def test_market_without_login(self):
        with mock.patch("feed.topics.snapshot", return_value=SNAP) as m:
            r = self.client.get("/api/news/topics")
        assert r.status_code == 200 and m.call_args.args[:2] == ("market", [])
        # 낱말별 기사와 시장 판정은 응답에 싣지 않는다
        assert r.json() == {k: SNAP[k] for k in topics.PUBLIC} and "articles" not in r.json() and "unusual" not in r.json()

    def test_mine_needs_login(self):
        assert self.client.get("/api/news/topics", {"scope": "mine"}).status_code in (401, 403)
        assert self.client.get("/api/news/topics/articles", {"scope": "mine", "word": "HBM4"}).status_code in (401, 403)

    def test_mine_uses_holdings_and_watchlist(self):
        user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        held = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")
        watched = Instrument.objects.create(market="us", symbol="AAPL", currency="USD", name="Apple Inc.")
        p = Portfolio.objects.create(user=user)
        Holding.objects.create(portfolio=p, instrument=held, quantity=1)
        Holding.objects.create(portfolio=p, cash_currency="KRW", quantity=1000)
        Watchlist.objects.create(user=user, instrument=watched)
        self.client.force_login(user)
        with mock.patch("feed.topics.snapshot", return_value={**SNAP, "scope": "mine"}) as m:
            r = self.client.get("/api/news/topics", {"scope": "mine"})
        assert r.status_code == 200 and m.call_args.args[:2] == ("mine", [("kr", "005930"), ("us", "AAPL")])

    def test_bad_scope(self):
        assert self.client.get("/api/news/topics", {"scope": "all"}).status_code == 400

    def test_articles(self):
        with mock.patch("feed.topics.snapshot", return_value=SNAP):
            # 화면은 응답의 표기('HBM4')를 그대로 보낸다
            r = self.client.get("/api/news/topics/articles", {"word": "HBM4"})
            missing = self.client.get("/api/news/topics/articles", {"word": "없는낱말"})
        assert r.status_code == 200
        assert r.json() == {"results": BUILT["articles"]["hbm4"], "word": "HBM4", "scope": "market", "to": "t"}
        assert missing.status_code == 404

    def test_es_down(self):
        down = feed_es.FeedUnavailable("뉴스 검색 서버에 연결할 수 없습니다.")
        with mock.patch("feed.topics.snapshot", side_effect=down):
            for path in ("/api/news/topics", "/api/news/topics/articles?word=x"):
                r = self.client.get(path)
                assert r.status_code == 503 and r.json() == {"detail": "뉴스 검색 서버에 연결할 수 없습니다."}
