# 검색·이름 버그 수정(JMC-101) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 한글 조합 중에도 종목 검색이 되고, 가입 화면이 지금 목표 변동성 모델과 맞는 설명을 보여 주고, 국내 종목 이름이 DART 종목명(`SK하이닉스`, `NAVER`)으로 나온다.

**Architecture:** 버그 셋은 독립이라 커밋을 나눈다. 1·2번은 프론트 한두 파일이다. 3번은 `_universe.csv`에 `stock_name`을 싣고 silver `instrument.name`을 종목명으로 바꾸되, 법인명은 silver 전용 열 `legal_name`으로 남겨 검색 색인의 검색 전용 필드로만 쓴다(서비스 DB와 API 응답에는 싣지 않는다). 뉴스 매칭은 법인명 기준인 지금 동작을 그대로 둔다.

**Tech Stack:** Vue 3(node --test), pandas, PySpark, Elasticsearch 8(nori), Django SimpleTestCase

**Spec:** 노션 JMC-101 카드(https://app.notion.com/p/43d6e11db44481cc8e3bf0cf1c23de3b), `docs/spec.md` 2.2·2.3·2.7·3.6·4.5·5장

## Global Constraints

- 브랜치 `fix/collect-search-name-bugs`. 커밋은 Task마다 하나, `fix(<영역>): <요약>` 형식(요약은 한글, "~수정"으로 끝, 마침표 없음).
- 화면 문구는 매수·매도 신호, '저평가·고평가', 수익 약속으로 읽히지 않는다(`copy.test.js`의 `BANNED_WORDS` 테스트가 지킨다).
- KIS는 부르지 않는다. 유니버스는 이미 받아 둔 DART `company_info.csv`로 다시 쓴다. `kis_*` 스크립트를 동시에 돌리지 않는다.
- 구현이 명세서와 달라지는 곳은 같은 Task에서 `docs/spec.md`도 고친다.
- 주석은 한글로, 코드만 봐서는 알 수 없는 이유만 쓴다.
- 테스트 실행(Git Bash에서는 앞에 `MSYS_NO_PATHCONV=1`):
  - 프론트: `cd frontend && npm test`
  - 수집: `docker exec -w /opt/project/pipelines/collect jmc-airflow-scheduler-1 python -m pytest tests -q`
  - Spark: `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 python -m pytest tests/test_silver.py tests/test_index_es.py -q` (로컬 `.venv`에는 pyspark가 없다)
  - 검색: `docker exec -w /opt/project/backend jmc-backend-1 python manage.py test market.test_search_es` (Elasticsearch가 떠 있어야 한다. 꺼져 있으면 건너뛰므로 출력에 `skipped`가 없는지 본다)

## 확인된 사실 (2026-12-21, `develop` 70bffb7)

- `company_info.csv`: 상장(Y·K)·스팩 제외 2,588행, `stock_name` 빈 값 0, 중복 0, `(주)`·`주식회사` 포함 0, 앞뒤 공백 0. 법인 표기를 떼고도 `corp_name`과 다른 행이 366개다(`(주)제이와이피엔터테인먼트` → `JYP Ent.`, `(주)넥스트엔터테인먼트월드` → `NEW`, `그레이트리치과기유한공사` → `GRT`).
- 가장 최근 `_universe.csv`(로컬과 HDFS `dt=2026-12-18`)의 열은 `stock_code,corp_code,corp_name,market,induty_code`다.
- `cluster_tree.short_name`은 국내 종목명 2,588개를 하나도 바꾸지 않는다(전수 확인). 고칠 것이 없다.
- 입력하면서 바로 검색하는 칸은 `SearchBox.vue` 하나다. 나머지 `v-model` 입력(닉네임, 포트폴리오 이름)은 제출할 때만 값을 쓴다.
- `news_alias.csv`(308행)에 `035420 → 네이버|NAVER`, `000660 → SK하이닉스|하이닉스`가 있지만 366개 전부를 덮지는 않는다.

## Decisions

1. **법인명은 `legal_name`으로 색인에만 싣는다.** `name`이 `NAVER`가 되면 `네이버` 검색이 안 맞는다. 색인 문서에 `legal_name`(국내 주식만, 나머지는 null)을 넣고 `name`과 같은 세 분석(형태소·접두어·그룹 음역)을 건다. 검색 응답 `FIELDS`와 `batch_instrument`에는 넣지 않는다(`industry_code`처럼 silver 전용 열).
2. **초성은 두 이름 모두 남긴다.** `name_chosung`을 문자열 배열로 넣는다(매핑은 그대로, ES text 필드는 배열을 받는다). `NAVER`는 한글이 없어 종목명 초성이 없고, `ㄴㅇㅂ`은 법인명에서만 나온다.
3. **뉴스 매칭은 법인명 기준을 유지한다.** `news_naver.py hot`과 `index_es.py news_prune`은 서비스 DB 이름을 쓰는데, 이름이 `JYP Ent.`가 되면 기사(`JYP엔터`)와 맞지 않아 보유 종목 뉴스가 걸러진다. 두 경로 모두 국내 주식은 `_universe.csv`의 `corp_name`으로 바꿔 쓴다. 종목명 기준으로 매칭을 더 좋게 만드는 일은 범위 밖이다.
4. **가입 문구에 숫자를 넣지 않는다.** 이 버그가 프론트에 베껴 둔 백엔드 숫자가 뒤처져 생겼다. 자산 비율(30/50/20)도 `profiles.TEMPLATES`의 사본이 되므로 문장으로만 쓴다.
5. **조합 중 Enter는 고르지 않는다.** 조합 중에도 결과가 뜨게 되면 조합 상태에서 Enter를 누를 수 있게 된다. 그때 고르면 입력 칸을 비운 뒤 IME가 마지막 글자를 다시 넣는다(한글 Enter 중복으로 알려진 동작). `e.isComposing`이면 Enter를 넘긴다.
6. **묶음 이름은 다시 계산하지 않는다.** `batch_cluster.cluster_name`·`parent_name`은 `monthly_cluster`가 군집을 계산할 때 중심 종목 이름으로 굳힌 문자열이다. 이름만 바꾸려고 군집을 다시 돌리면 묶음 구성도 바뀐다. 다음 `monthly_cluster` 회차에 새 이름이 된다. 묶음 화면의 종목 이름(`batch_instrument.name`)은 바로 바뀐다.

## Review Focus

1. 조합 상태에서 Enter → 종목이 한 번만 추가되고 입력 칸에 마지막 글자가 남지 않는다(Task 1, 실제 IME로 사용자가 확인).
2. `_universe.csv`가 옛 형식(`stock_name` 열 없음)이거나 `stock_name`이 공백인 행 → silver가 실패하지 않고 `corp_name`을 쓴다(Task 3 테스트).
3. 검색 색인이 옛 매핑(`legal_name` 없음)인데 백엔드가 새 질의를 보낸다(배포 직후, 재색인 전) → 오류 없이 기존 필드로 검색된다(Task 4 테스트).
4. silver의 한 시장 파티션에만 `legal_name`이 있다(`daily_kr`만 새 코드로 돈 뒤 `daily_us`의 `index_es`) → `documents()`가 실패하지 않는다(Task 4 테스트).
5. 종목명에 한글이 없는 국내 종목(`NAVER`, `NEW`, `GRT`) → 법인명 초성·한글 이름으로 찾을 수 있다(Task 4 테스트).

---

### Task 1: 검색창이 조합 중인 글자까지 검색한다

**Files:**
- Modify: `frontend/src/components/SearchBox.vue`

- [ ] **Step 1: 입력 바인딩을 바꾼다.** `<input v-model="q" …>`를 `:value="q"`와 `@input="q = $event.target.value"`로 바꾼다. 바로 위에 이유 주석 한 줄: v-model은 IME 조합이 끝날 때까지 값을 갱신하지 않아 '하이닉스'가 '하이닉'으로 나간다.
- [ ] **Step 2: 조합 중 Enter를 넘긴다.** `onKey`의 Enter 분기 조건에 `!e.isComposing`을 더한다(Decisions 5를 주석으로).
- [ ] **Step 3: 결과 줄 이름에 `shortName`을 쓴다.** `import { shortName } from '../stocks.js'`, `{{ item.name }}` → `{{ shortName(item.name, item.market) }}`. `emit('select', item)`이 넘기는 `item`은 그대로 둔다.
- [ ] **Step 4: 확인.** `cd frontend && npm test` 통과. 브라우저(`http://localhost` 프론트, 포트폴리오 → 보유 종목 편집 → 주식 검색 칸)에서 조합 이벤트를 흉내 낸다:

```js
const el = document.querySelector('input[type=search]')
el.focus(); el.dispatchEvent(new CompositionEvent('compositionstart'))
el.value = '하이닉스'; el.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true }))
```

Expected: 200ms 뒤 `/instruments/search?q=하이닉스` 요청이 나가고 목록에 000660이 보인다(고치기 전에는 요청이 나가지 않는다). 종목을 고르면 입력 칸이 빈다. 실제 IME로 '하이닉스' 입력 → 그대로 Enter를 눌렀을 때의 동작은 사용자에게 확인을 부탁한다(Review Focus 1).

- [ ] **Step 5: Commit** — `fix(frontend): 종목 검색창이 한글 조합 중인 글자를 빠뜨리는 문제 수정`

### Task 2: 가입 화면 투자성향 설명에서 고정 목표 변동성을 없앤다

**Files:**
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`, `frontend/src/views/SignupView.vue`, `docs/spec.md`(5장 `/signup` 행)

**Interfaces:**
- Produces: `PROFILES`의 항목은 `{ value, name, desc }`(`target` 없음), `PROFILE_NOTE: string`

- [ ] **Step 1: 실패하는 테스트.** `copy.test.js`의 '투자성향 3개와 목표 변동성(명세서 3.6)' 테스트를 바꾼다.

```js
test('투자성향 3개, 고정 목표 숫자는 두지 않는다(명세서 3.6)', () => {
  assert.deepEqual(PROFILES.map((p) => p.value), ['stable', 'neutral', 'aggressive'])
  // 목표 변동성은 시장 지수 예측 σ × 배수라 화면 상수로 둘 수 없다. 숫자를 베끼면 백엔드 변경에 뒤처진다
  for (const p of PROFILES) assert.ok(!('target' in p) && !/\d/.test(p.desc), p.value)
  assert.ok(!/\d/.test(PROFILE_NOTE))
})
```

'문구에 판정어가 없다' 테스트의 `all`에 `PROFILE_NOTE`를 더한다. `npm test` → FAIL(`PROFILE_NOTE` 없음).

- [ ] **Step 2: 문구를 바꾼다.** `copy.js`의 주석을 `// 명세서 3.6의 투자성향. 목표 변동성은 시장 지수 예측 변동성 × 배수(backend risk/profiles.py)라 여기에 숫자를 두지 않는다`로 고치고:

```js
export const PROFILES = [
  { value: 'stable', name: '안정형', desc: '시장 지수보다 덜 오르내리도록 맞추려는 성향입니다. 채권과 현금을 주식보다 많이 둡니다.' },
  { value: 'neutral', name: '중립형', desc: '시장 지수와 비슷하게 오르내리는 것을 받아들이는 성향입니다. 주식과 채권·현금을 고르게 둡니다.' },
  { value: 'aggressive', name: '공격형', desc: '시장 지수보다 크게 오르내리는 것도 받아들이는 성향입니다. 주식을 가장 많이 둡니다.' },
]
export const PROFILE_NOTE = '기준은 고정된 숫자가 아니라 시장 지수의 예상 변동성에 맞춰 달라집니다. 가입한 뒤 내 정보에서 바꿀 수 있습니다.'
```

- [ ] **Step 3: `SignupView.vue`.** `profile-target` span과 그 CSS 규칙을 지우고, 3택 목록 아래에 `PROFILE_NOTE`를 기존 보조 문구 스타일(`--text-muted`, `--fs-sm`)로 한 줄 둔다. `formatPct`를 이 파일에서 더 쓰지 않으면 import에서 뺀다. `grep -rn "\.target\b" frontend/src`에서 `PROFILES` 항목의 `target`을 읽는 곳이 남지 않았는지 본다(`$event.target`, `p.target_sigma`는 다른 것).
- [ ] **Step 4: 명세서 5장 `/signup` 행**의 '각각 목표 변동성을 쉬운 말로 설명'을 '각각 시장 지수에 견준 변동 폭을 쉬운 말로 설명(고정 %는 쓰지 않는다, 3.6)'으로 고친다.
- [ ] **Step 5: 확인.** `npm test` 통과. 브라우저 `/signup`에 `8%`·`14%`·`22%`가 없고 안내 한 줄이 보인다.
- [ ] **Step 6: Commit** — `fix(frontend): 가입 화면 투자성향 설명의 옛 고정 목표 변동성 수정`

### Task 3: 유니버스와 silver가 DART 종목명을 쓴다

**Files:**
- Modify: `pipelines/collect/kis_prices.py`(`kr_universe`), `pipelines/spark/silver.py`(`instrument`), `pipelines/collect/README.md`(`_universe.csv` 열이 적혀 있으면), `docs/spec.md`(2.3 `instrument` 행)
- Test: `pipelines/collect/tests/test_kis_update.py`, `pipelines/spark/tests/test_silver.py`

**Interfaces:**
- Produces: 국내 `_universe.csv` 열 `stock_code, corp_code, corp_name, stock_name, market, induty_code`. silver `instrument`에 열 `legal_name`(string, 국내 주식은 DART 법인명, 미국·ETF는 null)이 `industry_code` 뒤에 붙는다. `name`은 국내 주식이면 종목명.

- [ ] **Step 1: 실패하는 테스트(수집).** `test_kis_update.py`에:

```python
def test_kr_universe_keeps_stock_name(tmp_path, monkeypatch):
    (tmp_path / "company_info.csv").write_text(
        "corp_code,corp_name,stock_name,stock_code,corp_cls,induty_code\n"
        "00164779,에스케이하이닉스(주),SK하이닉스,000660,Y,2612\n"
        "00000001,케이비제1호기업인수목적(주),KB제1호스팩,400001,K,66199\n"
        "00000002,비상장회사(주),비상장회사,,E,1\n", encoding="utf-8")
    monkeypatch.setattr(kis_prices, "raw_dir", lambda market, source: tmp_path)
    u = kis_prices.kr_universe()
    assert list(u.columns) == ["stock_code", "corp_code", "corp_name", "stock_name", "market", "induty_code"]
    assert u.to_dict("records") == [{"stock_code": "000660", "corp_code": "00164779", "corp_name": "에스케이하이닉스(주)",
                                     "stock_name": "SK하이닉스", "market": "KOSPI", "induty_code": "2612"}]
```

- [ ] **Step 2: 실패하는 테스트(silver).** `test_silver.py`에 아래를 더하고, 기존 `test_instrument_kr_from_universe`(옛 열 형식)에 `assert r.name == "삼성전자" and r.legal_name == "삼성전자"`를, `test_us_etf_included_with_category`에 `assert r.legal_name is None`을 더한다.

```python
def test_instrument_kr_prefers_stock_name(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,stock_name,market,induty_code\n"
              "000660,00164779,에스케이하이닉스(주),SK하이닉스,KOSPI,2612\n"
              "035420,00266961,네이버(주), ,KOSPI,63120\n")
    got = {r.symbol: (r.name, r.legal_name) for r in silver.instrument(spark, raw_root(tmp_path), "kr").collect()}
    # 종목명이 비면 법인명으로 돌아간다
    assert got == {"000660": ("SK하이닉스", "에스케이하이닉스(주)"), "035420": ("네이버(주)", "네이버(주)")}
```

두 명령 모두 FAIL을 확인한다.

- [ ] **Step 3: 구현.** `kr_universe()`의 반환 열에 `stock_name`을 `corp_name` 뒤에 넣는다(스팩 거르기는 `corp_name` 그대로). `silver.instrument()`의 국내 분기는 `"stock_name" in uni.columns`일 때 `name = coalesce(nullif(trim(stock_name), ''), corp_name)`, 아니면 `corp_name`이고, `legal_name = corp_name`이다. 미국 분기와 ETF 행은 `legal_name`이 null 문자열 열이다. 마지막 `select`의 `industry_code` 뒤에 `legal_name`을 붙이고 주석을 단다: 수집을 다시 돌리기 전의 `_universe.csv`에는 `stock_name`이 없다 / `legal_name`은 검색 색인만 쓰고 DB에는 싣지 않는다(명세서 2.7).
- [ ] **Step 4: 통과 확인.** 수집·Spark 테스트 명령 → PASS.
- [ ] **Step 5: 명세서 2.3 `instrument` 행**에 `legal_name`을 더하고 국내 `name`의 출처를 'DART 기업개황의 종목명(`stock_name`), 없으면 법인명'으로 적는다. `pipelines/collect/README.md`의 출력 표에 `_universe.csv` 열이 있으면 맞춘다.
- [ ] **Step 6: Commit** — `fix(collect): 국내 종목 이름을 DART 법인명 대신 종목명으로 수정`

### Task 4: 검색 색인에 법인명을 검색 전용 필드로 싣는다

**Files:**
- Modify: `infra/elasticsearch/instrument.json`, `pipelines/spark/index_es.py`, `backend/market/search.py`, `docs/spec.md`(2.7 `instrument` 행)
- Test: `pipelines/spark/tests/test_index_es.py`, `backend/market/test_search_es.py`

**Interfaces:**
- Consumes: silver `instrument.legal_name`(Task 3)
- Produces: 색인 문서 필드 `legal_name`(text, null 가능), `name_chosung`(문자열 배열 또는 null). `index_es.chosungs(*names: str | None) -> list[str] | None`. 검색 응답 행의 모양(`search.FIELDS`)은 그대로다.

- [ ] **Step 1: 실패하는 테스트(색인).** `test_index_es.py`:

```python
def test_chosungs_cover_market_and_legal_names():
    assert index_es.chosungs("SK하이닉스", "에스케이하이닉스(주)") == ["SKㅎㅇㄴㅅ", "ㅇㅅㅋㅇㅎㅇㄴㅅ"]
    # 종목명에 한글이 없으면 법인명 초성만 남는다
    assert index_es.chosungs("NAVER", "네이버(주)") == ["ㄴㅇㅂ"]
    assert index_es.chosungs("삼성전자", "삼성전자(주)") == ["ㅅㅅㅈㅈ"]
    assert index_es.chosungs("Apple Inc.", None) is None
```

기존 `test_documents_drop_instruments_without_recent_prices`의 초성 단언을 `a["name_chosung"] == ["ㅅㅅㅈㅈ"]`로 바꾸고, 그 테스트의 instrument 표에 `legal_name` 열이 없는 채로 `a["legal_name"] is None`을 단언한다(Review Focus 4). `legal_name` 열이 있는 표로 `documents()`가 `"네이버(주) "`를 `"네이버(주)"`로 다듬어 싣는 단언을 하나 더한다.

- [ ] **Step 2: 실패하는 테스트(검색).** `test_search_es.py`의 `_doc`에 `legal=None` 인자를 더해 `"legal_name": legal`을 싣고, 국내 문서를 실제 모양으로 바꾼다(주석 '실제 국내 종목명은 DART 법인명이라…'도 고친다).

```python
_doc("068270", "셀트리온", ["ㅅㅌㄹㅇ"], 8, legal="(주)셀트리온"),
_doc("402340", "SK스퀘어", ["SKㅅㅋㅇ", "ㅇㅅㅋㅇㅅㅋㅇ"], 9, legal="에스케이스퀘어 주식회사"),
_doc("000660", "SK하이닉스", ["SKㅎㅇㄴㅅ", "ㅇㅅㅋㅇㅎㅇㄴㅅ"], 6, legal="에스케이하이닉스(주)"),
_doc("017670", "SK텔레콤", ["SKㅌㄹㅋ"], 10, legal="SK텔레콤(주)"),
_doc("373220", "LG에너지솔루션", ["LGㅇㄴㅈㅅㄹㅅ", "ㅇㅈㅇㄴㅈㅅㄹㅅ"], 11, legal="(주)엘지에너지솔루션"),
_doc("035420", "NAVER", ["ㄴㅇㅂ"], 12, legal="네이버(주)"),
```

나머지 문서의 초성은 한 원소 배열로 바꾼다. 새 테스트:

```python
def test_market_name_and_legal_name_both_match(self):
    for q in ("하이닉스", "SK하이닉스", "sk하이닉스", "SK 하이닉스", "에스케이하이닉스", "SKㅎㅇㄴ", "ㅇㅅㅋㅇㅎㅇ"):
        assert self.symbols(q)[0] == "000660", q
    for q in ("네이버", "naver", "NAVER", "ㄴㅇㅂ"):
        assert self.symbols(q)[0] == "035420", q
    for q in ("LG에너지", "lg에너지", "엘지에너지"):
        assert self.symbols(q)[0] == "373220", q

def test_index_without_legal_name_still_searches(self):
    # 배포 직후 재색인 전: 색인은 옛 매핑인데 질의는 legal_name을 본다
    body = json.loads(MAPPING.read_text(encoding="utf-8"))
    del body["mappings"]["properties"]["legal_name"]
    old = f"{self.index}-old"
    self.es.indices.create(index=old, **body)
    self.addCleanup(self.es.indices.delete, index=old)
    helpers.bulk(self.es, ({"_index": old, "_source": {k: v for k, v in d.items() if k != "legal_name"}} for d in DOCS), refresh=True)
    assert search.search("삼성", None, index=old)[0]["symbol"] == "005930"
```

기존 테스트(`test_corporate_markers_are_ignored`, `test_latin_group_names_match_hangul_transliteration`, `test_more_matched_fields_do_not_outrank_value_rank`, `test_row_shape`)는 단언을 바꾸지 않고 통과해야 한다: 거래대금 순 정렬, Skyworks가 `에스케이`에 안 맞음, `주식`이 402340에 안 맞음, 응답에 `legal_name` 없음.

- [ ] **Step 3: 구현.**
  - `instrument.json`: `properties`에 `legal_name`을 더한다. `name`과 같은 정의다(`analyzer: ko`, 하위 필드 `prefix`·`alias`, `norms: false`, `index_options: docs`).
  - `index_es.py`: `chosungs(*names)`는 이름마다 `chosung()`을 불러 None을 빼고 순서를 지켜 중복을 없앤 목록, 비면 None. `documents()`는 instrument 표에 `legal_name` 열이 없으면 null로 채워 고르고, 문서에 `legal_name`(앞뒤 공백 제거)과 `name_chosung = chosungs(name, legal_name)`을 넣는다. `chosung()`의 '국내 종목명은 DART 법인명이라' 주석을 '법인명(`legal_name`)에는'으로 고친다.
  - `search.py`: `FIELD_BOOSTS`에 `("legal_name.prefix", 4, {})`, `("legal_name.alias", 4, {})`, `("legal_name", 1, {"operator": "and"})`를 더하고 `_clause`의 음역 필드 판정을 `field.endswith(".alias")`로 바꾼다. `name.alias` 위 주석을 지금 사실로 고친다(종목명은 라틴, 법인명은 한글 음역). `FIELDS`는 그대로 둔다.
- [ ] **Step 4: 통과 확인.** Spark·검색 테스트 명령 → PASS, 검색 테스트 출력에 `skipped` 없음.
- [ ] **Step 5: 명세서 2.7 `instrument` 행.** '국내 종목명은 DART 법인명이라…' 문장을 고친다: `name`은 종목명이고 법인명은 검색 전용 `legal_name`(응답에는 없다), 법인 표기 제거는 `legal_name`의 분석과 초성에 쓴다, `name_chosung`은 두 이름의 초성 배열, 초성 예시는 `ㅎㅇㄴㅅ`으로는 SK하이닉스가 나오지 않는다.
- [ ] **Step 6: Commit** — `fix(backend): 종목명으로 바뀐 뒤에도 법인명·초성 검색이 맞도록 수정`

### Task 5: 뉴스 매칭은 법인명 기준을 유지한다

**Files:**
- Modify: `pipelines/collect/news_match.py`, `pipelines/collect/news_naver.py`(`targets_hot`), `pipelines/spark/index_es.py`(`main_news_prune`), `docs/spec.md`(2.2 뉴스 행에 한 구절)
- Test: `pipelines/collect/tests/test_news_naver.py`(새 파일)

**Interfaces:**
- Produces: `news_match.kr_legal_names(universe: Path) -> dict[tuple[str, str], str]` — `{("kr", stock_code): corp_name}`. 파일이 없으면 빈 dict.

- [ ] **Step 1: 실패하는 테스트.**

```python
def test_hot_targets_use_legal_name_for_kr_stocks(tmp_path, monkeypatch):
    uni = tmp_path / "_universe.csv"
    uni.write_text("stock_code,corp_code,corp_name,stock_name,market,induty_code\n"
                   "035900,00258689,(주)제이와이피엔터테인먼트,JYP Ent.,KOSDAQ,59201\n", encoding="utf-8")
    monkeypatch.setitem(news_naver.UNIVERSE, "kr", uni)
    monkeypatch.setattr(news_naver, "_query_hot", lambda: [
        ("kr", "035900", "JYP Ent."), ("kr", "069500", "KODEX 200"), ("us", "AAPL", "Apple Inc. - Common Stock")])
    # 유니버스에 없는 ETF와 미국 종목은 DB 이름 그대로다
    assert news_naver.targets_hot() == [
        ("kr", "035900", "(주)제이와이피엔터테인먼트"), ("kr", "069500", "KODEX 200"), ("us", "AAPL", "Apple Inc. - Common Stock")]

def test_kr_legal_names_missing_file(tmp_path):
    assert news_match.kr_legal_names(tmp_path / "none.csv") == {}
```

- [ ] **Step 2: 구현.** `kr_legal_names`는 `news_match.py`에 둔다(수집과 `news_prune`이 함께 쓰는 모듈). `targets_hot()`은 `_query_hot()` 결과의 이름을 `legal.get((market, symbol), name)`으로 바꾼다. `main_news_prune()`은 DB에서 읽은 `names` 중 같은 키만 법인명으로 덮는다(유니버스 경로는 `main_news`가 `raw`를 잡는 방식과 같다). 두 곳에 이유 주석: DB 이름은 종목명(`JYP Ent.`)이라 기사 표기와 맞지 않는 종목이 있다. 검색어와 거르기 규칙은 법인명을 받는다.
- [ ] **Step 3: 통과 확인.** 수집 테스트 명령 → PASS. `docker exec … python index_es.py news_prune`(`--apply` 없이)를 고치기 전후로 돌려 `irrelevant` 건수가 늘지 않았는지 본다(재생성 뒤, Task 6에서).
- [ ] **Step 4: 명세서 2.2 뉴스 행**에 '국내 주식의 검색어·거르기 이름은 종목명이 아니라 법인명(`_universe.csv`의 `corp_name`)에서 만든다'를 더한다.
- [ ] **Step 5: Commit** — `fix(collect): 종목명 전환 뒤에도 뉴스 검색어와 거르기가 법인명을 쓰도록 수정`

### Task 6: 데이터를 다시 만들고 화면에서 확인한다

**Files:**
- Modify: `docs/spec.md`(4.5 앞뒤 응답 예시의 `삼성전자(주)` 두 곳 → `삼성전자`)

- [ ] **Step 1: 다시 만들기 전 건수를 적어 둔다.** `curl -s localhost:9200/instrument/_count`, `docker exec jmc-postgres-1 psql … -c "select market, count(*) filter (where active) from batch_instrument group by 1"`.
- [ ] **Step 2: 국내 유니버스를 다시 쓴다(KIS 호출 없음).**

```bash
cd pipelines/collect && PYTHONIOENCODING=utf-8 ../../.venv/Scripts/python -c "import kis_prices as k; from common import raw_dir; k.kr_universe().to_csv(raw_dir('kr', 'kis_daily') / '_universe.csv', index=False)"
```

Expected: 머리줄에 `stock_name`, 행 수는 전과 같다(2,588 + 머리줄).

- [ ] **Step 3: HDFS → silver → DB → 색인.** `pipelines/dags/daily_kr.py`의 태스크와 같은 명령을 scheduler 컨테이너에서 차례로 돌린다(명령 앞부분은 `pipelines/dags/common.py`의 `spark_submit`이 만드는 것과 같게).
  1. `raw_upload.py --market kr --dt 2026-12-21 --changed-since 2026-12-21T00:00:00+09:00` (local). `dt`는 HDFS의 가장 최근 `dt=2026-12-18`보다 뒤여야 silver가 새 파일을 읽는다.
  2. `silver.py --market kr --table instrument`
  3. `load_service_db.py --market kr`
  4. `index_es.py` (두 시장. 미국 파티션에는 `legal_name`이 없어도 된다)
- [ ] **Step 4: 건수와 값 확인.** 색인 건수와 `batch_instrument` active 건수가 Step 1과 같다. `select symbol, name from batch_instrument where symbol in ('000660','035420','373220','005380')` → `SK하이닉스`, `NAVER`, `LG에너지솔루션`, `현대자동차`. `select count(*) from batch_instrument where market='kr' and name ~ '\(주\)|주식회사'` → 0.
- [ ] **Step 5: 브라우저 확인.** 검색 칸: `하이닉스`(조합 상태), `네이버`, `에스케이하이닉스`, `ㄴㅇㅂ` → 각각 SK하이닉스·NAVER·SK하이닉스·NAVER. 종목 목록·종목 대시보드·묶음 화면의 종목 이름에 `에스케이…`, `(주)`가 없다. 묶음 이름(중심 종목 이름)은 다음 `monthly_cluster` 전까지 옛 이름일 수 있다(Decisions 6).
- [ ] **Step 6: 뉴스 거르기 확인.** `index_es.py news_prune`(세기만)의 `irrelevant`가 재생성 전 값보다 늘지 않았다.
- [ ] **Step 7: 명세서 예시 수정 후 Commit** — `docs: 알림 응답 예시의 국내 종목 이름을 종목명으로 수정`. 이어서 전체 테스트(프론트·수집·Spark·검색) 한 번 더.

## 범위 밖

- `현대차` 같은 통용 약칭 검색(접두어 일치로 현대차증권이 위에 나온다).
- 미국 종목의 한글 이름 검색.
- 뉴스 검색어·거르기를 종목명 기준으로 개선하는 일.
- 묶음 이름을 바꾸려고 군집을 다시 계산하는 일(다음 `monthly_cluster`에 반영).
- 운영 서버 데이터: 병합 뒤 `daily_kr`(유니버스 다시 쓰기 → silver → 적재)과 `daily_us`(`index_es`)가 한 번 돌면 반영된다.
