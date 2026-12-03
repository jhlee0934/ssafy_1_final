# 종목 검색(S3-6, JMC-46) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 한글 일부·초성·종목코드 앞부분·티커로 `GET /api/instruments/search?q=&zone=`를 부르면 원하는 종목이 10건 안에 나오고, 색인은 bootstrap·daily DAG의 `index_es` 태스크가 매번 새로 만든다.

**Architecture:** 색인 매핑은 `infra/elasticsearch/instrument.json` 한 파일이고, 색인 잡(`pipelines/spark/index_es.py`)과 백엔드 검색 테스트가 같은 파일을 읽는다. `index_es.py`는 silver `instrument`·`price_daily`에서 문서를 만들어 드라이버로 모으고(두 시장 합쳐 1만 건 안팎) 파이썬 클라이언트로 새 색인 `instrument-<시각>`에 넣은 뒤 별칭 `instrument`를 원자적으로 옮긴다. 백엔드는 `market/search.py`(질의 조립·ES 호출·오류 변환)와 `market/views.py`(입력 검사·응답)로 나눈다.

**Tech Stack:** Elasticsearch 8.17.4 + `analysis-nori`, `elasticsearch` 파이썬 클라이언트 8.17, PySpark 3.5.4, Airflow 2.10.5, Django 5.2 + DRF 3.16.

**Spec:** `docs/spec.md` 2.1, 2.4, 2.5, 2.7, 3.7(입력 4구역), 4.3. 3단계 카드 분할표 `docs/superpowers/plans/2026-12-03-stage3-cards.md`의 약속 3과 Review Focus 5(분할표는 아직 `develop`에 없다. 이 계획의 Global Constraints에 약속 3을 옮겨 두었다).

## Global Constraints

- 데이터 출처는 이미 받은 silver뿐이다. 새 수집은 없다.
- 종목 식별 `(market, symbol)`, `market`은 `kr`/`us`. 응답 행마다 `market`·`currency`(명세서 1장).
- 응답 한 행: `{"market", "symbol", "name", "currency", "exchange", "is_etf", "asset_class"}`, 최대 10건, 정렬은 ES 점수 다음 `value_rank` 오름차순(약속 3).
- `zone`: `stock`(`is_etf=false`), `bond`(ETF이고 `asset_class=bond`), `etf`(나머지 ETF), 없으면 전체(약속 3, 명세서 3.7).
- 오류는 `{"detail": "..."}`, 입력 오류는 `fields`에 필드별 메시지(명세서 4.3, `config/api.py`의 `exception_handler`가 감싼다).
- 비밀값·키를 로그에 찍지 않는다. ES는 개발용으로 보안을 끄므로 포트는 `127.0.0.1`에만 연다.
- 주석은 한글, 이유만, 근거가 명세서에 있으면 절 번호(CLAUDE.md '코드 주석').
- 명령의 `dc`는 `docker compose -f infra/docker-compose.yml --env-file .env`(저장소 루트에서).

## 이 계획에서 정한 것

1. **매핑은 JSON 파일 하나**(`infra/elasticsearch/instrument.json`). 색인 잡이 이 파일로 색인을 만들고, 백엔드 통합 테스트도 이 파일로 임시 색인을 만들어 실제 질의를 돌린다. 매핑과 질의가 따로 바뀌어 검색이 깨지는 것을 테스트가 잡는다. 그래서 airflow와 backend 컨테이너에 `infra/elasticsearch`를 읽기 전용으로 붙인다.
2. **색인은 매번 통째로 새로 만들고 별칭을 옮긴다.** 유니버스가 '현재 상장 종목'이라 빠진 종목을 지워야 하고, 1만 건이라 전체 재색인이 몇 초다. 새 색인이 0건이거나 넣은 건수가 다르면 별칭을 옮기지 않고 실패한다. 옮긴 뒤 `instrument-*` 중 별칭이 없는 색인(이전 것, 실패한 실행이 남긴 것)을 지운다.
3. **`index_es.py`는 항상 두 시장을 함께 색인한다.** 별칭 하나가 두 시장을 담으므로 daily DAG도 `--market` 없이 부른다. 다른 시장의 silver는 그날 바뀌지 않았을 뿐 그대로 읽는다. 한 시장의 silver가 없으면 실패한다.
4. **Spark로 ES에 직접 쓰지 않는다**(elasticsearch-hadoop 커넥터를 들이지 않는다). 문서가 1만 건 안팎이라 드라이버로 모아 파이썬 클라이언트 `helpers.bulk`로 넣는다. 초성도 드라이버에서 파이썬으로 만든다(명세서 2.7).
5. **`value_rank`**: 시장별 `market_as_of`(features.py) 기준 최근 20거래일(거래량 > 0인 행) 평균 거래대금의 시장 안 순위, 1이 가장 크다. 같으면 `symbol` 순.
6. **시세가 없는 종목은 색인하지 않는다.** 기준일 전 365일 안에 거래량 있는 일봉이 하나도 없는 종목(분류표에만 있는 ETF 등)은 evaluate가 `시세가 없는 종목입니다.`로 거절하므로 검색에서도 뺀다.
7. **점수**: 접두어·초성·이름 필드는 `norms: false`, `index_options: docs`로 둔다. 길이·빈도로 점수가 갈리지 않아, 같은 필드에서 맞은 종목끼리는 `value_rank`가 순서를 정한다. 가중치는 종목코드·티커 정확히 일치 10 > 코드 접두어 5 > 이름 접두어·초성 4 > 이름 형태소 1.
8. **띄어쓰기·대소문자**: 접두어·초성 분석기는 공백을 지우고 소문자로 바꾼다(색인·검색 양쪽). `kodex200`과 `KODEX 200`, `brk.b`와 `BRK.B`가 같다.
9. **검색어 입력**: 앞뒤 공백을 지우고, 비면 ES를 부르지 않고 `[]`(200). 50자를 넘으면 400 `fields.q`. `zone`이 셋 밖이면 400 `fields.zone`. 질의는 `match`만 써서 `*`, `"` 같은 문자가 문법으로 해석되지 않는다. 로그인 없이 부른다(상단 검색창).
10. **ES 장애**: 연결 실패·시간 초과는 503 `검색 서버에 연결할 수 없습니다.`, 별칭이 아직 없으면 503 `검색 색인이 아직 없습니다.` `/api/health`에는 ES를 넣지 않는다(명세서 4.3은 DB·Redis만).
11. **Kibana는 넣지 않는다**(6단계). `news`·`disclosure` 색인도 6단계.

## 구현 중 바뀐 것

- 정한 것 7의 점수: `bool.should`는 맞은 필드 점수를 더해, 초성에 라틴 글자가 남는 `KODEX 국고채3년`이 `kodex`에서 `KODEX 200`을 앞섰다. 맞춤 절을 `dis_max` + `constant_score`로 바꿔 가장 잘 맞은 필드의 가중치만 점수로 두고, 코드 접두어 가중치를 5에서 4로 내려 이름 접두어·초성과 같게 했다(`LG`에서 미국 티커 LG*가 `(주)LG`를 항상 앞서지 않게).
- 국내 종목명은 DART 법인명이라 2554개 중 1424개가 `(주)`로 시작한다. 매핑의 `strip_corp`와 `chosung()`이 `(주)`·`㈜`·`주식회사`를 뺀다.
- 한 시장이라도 문서가 0건이면 `documents`가 실패한다(합계 0건 검사로는 한 시장이 빈 것을 못 잡는다).
- ES가 5xx·429를 주면 503(`검색 서버에 연결할 수 없습니다.`). 다른 4xx는 질의 버그라 그대로 500.
- 뷰 함수 이름은 `search_view`(모듈 `market.search`를 가리지 않게).
- 계획 밖 추가: `SK하이닉스`가 DART 법인명 `에스케이하이닉스(주)`에 맞지 않아, 그룹 이름 19개를 한글 음역으로 바꿔 맞추는 `name.alias` 하위 필드(매핑 `group_hangul`)를 더했다. 음역 필터가 단어 경계를 보지 않아 미국 종목명(Skyworks 등)에도 걸리므로 이 절은 `market=kr`로 한정한다.

## Review Focus

1. **색인 작업이 중간에 실패**: bulk 일부 실패나 0건이면 사용자는 어제 색인으로 계속 검색해야 한다. → Task 3 `test_publish_keeps_old_alias_on_bad_docs`.
2. **상장폐지·유니버스 이탈 종목이 검색에 남음**: 다음 색인에서 사라져야 한다. → Task 3 `test_publish_replaces_previous_documents`.
3. **분류표에만 있고 시세가 없는 ETF**: 검색돼서 고르면 evaluate가 400을 낸다. 기대: 검색에 안 나온다. → Task 2 `test_documents_drop_instruments_without_recent_prices`.
4. **ES가 꺼졌거나 첫 색인 전**: 500이 아니라 503과 JSON `detail`. → Task 5 `test_unreachable_server_is_unavailable`, `test_missing_index_is_unavailable`.
5. **특수문자·공백만·아주 긴 검색어**: `삼성*`, `"`, `   `, 51자. 기대: 각각 정상 결과, 정상 결과(빈 목록 가능), `[]`, 400. → Task 5 `test_special_characters_are_plain_text`, Task 6 `test_blank_query_returns_empty_without_es`, `test_long_query_is_400`.

---

### Task 1: Elasticsearch 이미지·compose·매핑 파일

**Files:**
- Create: `infra/elasticsearch/Dockerfile`, `infra/elasticsearch/instrument.json`
- Modify: `infra/docker-compose.yml` (머리 주석, `elasticsearch` 서비스, `esdata` 볼륨, `x-airflow`의 환경변수·볼륨, `backend`의 환경변수·볼륨)
- Modify: `infra/airflow/Dockerfile` (제약 걸린 pip 줄에 `elasticsearch`)
- Modify: `backend/requirements.txt` (`elasticsearch>=8.17,<8.18`)
- Modify: `backend/config/settings.py` (`ELASTICSEARCH_URL = env("ELASTICSEARCH_URL", "http://127.0.0.1:9200")`)
- Modify: `docs/spec.md` 2.1 (service 프로필에 elasticsearch가 생겼다는 문장, 버전 8.17.4, 보안을 끈 개발 구성)

**Interfaces:**
- Produces: 컨테이너 안 ES 주소 `http://elasticsearch:9200`(airflow·backend의 `ELASTICSEARCH_URL`), 호스트 `127.0.0.1:9200`. 매핑 파일 경로 `/opt/project/infra/elasticsearch/instrument.json`(airflow·backend 공통). 색인 필드: `market, symbol(+.prefix), name(+.prefix), name_chosung, currency, exchange, is_etf, asset_class, value_rank`.

- [ ] **Step 1: `infra/elasticsearch/Dockerfile`** — `FROM docker.elastic.co/elasticsearch/elasticsearch:8.17.4`, `RUN bin/elasticsearch-plugin install --batch analysis-nori`.

- [ ] **Step 2: compose `elasticsearch` 서비스** — `build: ./elasticsearch`, `image: jmc-elasticsearch:local`, `profiles: [service]`, 환경 `discovery.type=single-node`, `xpack.security.enabled=false`, `ES_JAVA_OPTS=-Xms512m -Xmx512m`, `cluster.routing.allocation.disk.threshold_enabled=false`(개발 PC 디스크가 95%를 넘으면 색인이 읽기 전용이 된다), 포트 `127.0.0.1:9200:9200`, 볼륨 `esdata:/usr/share/elasticsearch/data`, 헬스체크 `curl -fs 'http://localhost:9200/_cluster/health?wait_for_status=yellow&timeout=5s'`. backend는 ES에 `depends_on`을 걸지 않는다(검색만 503이 되고 나머지 API는 돈다). `x-airflow`·`backend`에 `ELASTICSEARCH_URL: http://elasticsearch:9200`과 `./elasticsearch:/opt/project/infra/elasticsearch:ro`. 머리 주석의 "elasticsearch·kibana는 뒤 단계" 문장을 "kibana와 realtime은 뒤 단계"로 고친다.

- [ ] **Step 3: `instrument.json`** — `{"settings": …, "mappings": …}` 한 덩어리. `number_of_shards: 1`, `number_of_replicas: 0`(단일 노드라 복제본이 있으면 yellow로 남는다). 분석 설정:

```json
"analysis": {
  "tokenizer": {"nori_mixed": {"type": "nori_tokenizer", "decompound_mode": "mixed"}},
  "char_filter": {"strip_space": {"type": "pattern_replace", "pattern": "\\s+", "replacement": ""}},
  "filter": {"prefix_ngram": {"type": "edge_ngram", "min_gram": 1, "max_gram": 20}},
  "normalizer": {"lower": {"type": "custom", "filter": ["lowercase"]}},
  "analyzer": {
    "ko": {"tokenizer": "nori_mixed", "filter": ["lowercase"]},
    "prefix_index": {"char_filter": ["strip_space"], "tokenizer": "keyword", "filter": ["lowercase", "prefix_ngram"]},
    "prefix_search": {"char_filter": ["strip_space"], "tokenizer": "keyword", "filter": ["lowercase"]}
  }
}
```

매핑은 `"dynamic": "strict"`. `symbol`: keyword + `normalizer: lower`, 하위 `prefix`. `name`: text `ko`, 하위 `prefix`. `name_chosung`: text. 하위 `prefix`와 `name_chosung`은 `analyzer: prefix_index`, `search_analyzer: prefix_search`. `name`·`*.prefix`·`name_chosung`은 모두 `norms: false`, `index_options: docs`(정한 것 7). `market, currency, exchange, asset_class`: keyword, `is_etf`: boolean, `value_rank`: integer.

- [ ] **Step 4: 클라이언트 설치** — `infra/airflow/Dockerfile`의 `pip install --no-cache-dir pyspark==3.5.4 pytest` 줄에 `elasticsearch`를 더한다(제약 파일이 8.17.1로 고정한다. 주석의 "제약 파일에 있는 버전" 문장에 함께 적는다). `backend/requirements.txt`에 이유 한 줄과 `elasticsearch>=8.17,<8.18`(서버 8.17보다 높은 부 버전 클라이언트를 쓰지 않는다).

- [ ] **Step 5: 기동과 분석기 확인**

Run: `dc --profile service up -d --build elasticsearch backend` 후 `dc --profile batch up -d --build`
Expected: `dc ps`에서 elasticsearch·backend·airflow-scheduler가 healthy.

Run: `curl -s -X PUT localhost:9200/t-check -H "Content-Type: application/json" --data-binary @infra/elasticsearch/instrument.json` → `curl -s "localhost:9200/t-check/_analyze" -H "Content-Type: application/json" -d '{"analyzer":"ko","text":"삼성전자"}'` → `curl -s -X DELETE localhost:9200/t-check`
Expected: 생성이 `"acknowledged":true`, 분석 결과 토큰에 `삼성`과 `전자`가 있다.

- [ ] **Step 6: 명세서 2.1 고치기** — 위 Files 줄의 내용.

- [ ] **Step 7: Commit**

```bash
git add infra/elasticsearch infra/docker-compose.yml infra/airflow/Dockerfile backend/requirements.txt backend/config/settings.py docs/spec.md
git commit -m "feat(infra): nori Elasticsearch와 instrument 색인 매핑 추가"
```

---

### Task 2: 색인 문서 만들기(초성·거래대금 순위)

**Files:**
- Create: `pipelines/spark/index_es.py`
- Test: `pipelines/spark/tests/test_index_es.py`

**Interfaces:**
- Consumes: silver `instrument`·`price_daily` 열(명세서 2.3), `features.market_as_of(prices) -> str`.
- Produces:
  - `chosung(text: str | None) -> str | None` — 한글 음절은 초성 자모로, 나머지 글자는 그대로 둔다. 한글 음절이 하나도 없으면 `None`.
  - `value_ranks(prices: DataFrame, as_of: str, days: int = 20) -> DataFrame` — 열 `symbol, value_rank`(정한 것 5·6: `as_of - 365일 < date <= as_of`, 거래량 > 0인 행만, 종목별 최근 `days`행 평균 `value`의 내림차순 `row_number`, 동률은 `symbol`).
  - `documents(instrument: DataFrame, prices: DataFrame, as_of: str) -> list[dict]` — `value_ranks`와 내부 조인(시세 없는 종목은 빠진다), 키는 `market, symbol, name, name_chosung, currency, exchange, is_etf, asset_class, value_rank`.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_chosung():
    assert index_es.chosung("삼성전자") == "ㅅㅅㅈㅈ"
    assert index_es.chosung("KODEX 국고채3년") == "KODEX ㄱㄱㅊ3ㄴ"
    assert index_es.chosung("Apple Inc.") is None and index_es.chosung(None) is None

def test_value_ranks_use_recent_rows_with_volume(spark):
    # A: 최근 20행 평균 거래대금 300, B: 200. B의 오래된 큰 거래대금과 거래량 0 행은 세지 않는다
    r = {x.symbol: x.value_rank for x in index_es.value_ranks(prices, AS_OF).collect()}
    assert r == {"A": 1, "B": 2}

def test_documents_drop_instruments_without_recent_prices(spark):
    # C: 일봉 없음, D: 마지막 일봉이 as_of 400일 전
    docs = index_es.documents(instrument, prices, AS_OF)
    assert {d["symbol"] for d in docs} == {"A", "B"}
    a = next(d for d in docs if d["symbol"] == "A")
    assert set(a) == {"market", "symbol", "name", "name_chosung", "currency", "exchange", "is_etf", "asset_class", "value_rank"}
    assert a["name_chosung"] == index_es.chosung(a["name"])
```

픽스처는 `test_risk_score.py`의 `_prices`처럼 `spark.createDataFrame`으로 만든다(`PRICE_SCHEMA`에 `volume`·`value` 포함, instrument는 silver 열 전부).

- [ ] **Step 2: 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_index_es.py -q`
Expected: `ModuleNotFoundError: No module named 'index_es'`

- [ ] **Step 3: 구현** — 모듈 독스트링에 실행 명령(`spark-submit … index_es.py`)과 명세서 2.7. `chosung`은 `(ord(c) - 0xAC00) // 588`로 19개 초성 표를 고른다. `documents`는 `.collect()` 뒤 `Row.asDict()`에 초성을 더한다.

- [ ] **Step 4: 통과 확인** — Step 2 명령, Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add pipelines/spark/index_es.py pipelines/spark/tests/test_index_es.py
git commit -m "feat(collect): 종목 검색 색인 문서(초성·거래대금 순위) 만들기 추가"
```

---

### Task 3: 새 색인 만들고 별칭 옮기기, 잡 실행

**Files:**
- Modify: `pipelines/spark/index_es.py`
- Test: `pipelines/spark/tests/test_index_es.py`

**Interfaces:**
- Consumes: Task 2의 `documents`, Task 1의 `instrument.json`.
- Produces:
  - `MAPPING_PATH = Path(__file__).resolve().parents[2] / "infra" / "elasticsearch" / "instrument.json"`
  - `publish(es: Elasticsearch, docs: list[dict], alias: str = "instrument", stamp: str | None = None) -> str` — 새 색인 이름을 돌려준다. 새 색인 `f"{alias}-{stamp}"`(`stamp` 기본은 UTC `%Y%m%d%H%M%S`) 생성 → `helpers.bulk`(`_id`는 `f"{market}:{symbol}"`) → `refresh` → `count`가 `len(docs)`와 다르면 새 색인을 지우고 `RuntimeError` → `update_aliases`로 기존 별칭 제거와 새 별칭 추가를 한 번에 → `indices.get(index=f"{alias}-*")`로 이름을 받아 새 색인이 아닌 것을 이름으로 지운다(ES 8은 `action.destructive_requires_name` 기본값이 true라 와일드카드 삭제를 거절한다). `docs`가 비면 아무것도 만들지 않고 `ValueError`. 별칭 이름으로 된 진짜 색인이 이미 있으면 `RuntimeError`.
  - `main()` — 인자 없음. 두 시장의 silver를 읽어 `documents`를 합치고 `Elasticsearch(os.environ["ELASTICSEARCH_URL"], request_timeout=30)`로 `publish`. 시장별 문서 수와 새 색인 이름을 출력한다.

- [ ] **Step 1: 실패하는 테스트**(실제 ES. 닿지 않으면 건너뛴다)

```python
@pytest.fixture
def es():
    client = Elasticsearch(os.environ.get("ELASTICSEARCH_URL", "http://127.0.0.1:9200"))
    if not client.ping():
        pytest.skip("Elasticsearch가 떠 있지 않다")
    alias = f"test-instrument-{uuid.uuid4().hex[:8]}"
    yield client, alias
    for name in client.indices.get(index=f"{alias}-*", allow_no_indices=True):
        client.indices.delete(index=name)

def test_publish_replaces_previous_documents(es):
    client, alias = es
    first = index_es.publish(client, [doc("kr", "A"), doc("kr", "X")], alias, stamp="1")
    second = index_es.publish(client, [doc("kr", "A")], alias, stamp="2")
    assert list(client.indices.get_alias(name=alias)) == [second]
    assert not client.indices.exists(index=first)
    assert client.count(index=alias)["count"] == 1

def test_publish_keeps_old_alias_on_bad_docs(es):
    client, alias = es
    first = index_es.publish(client, [doc("kr", "A")], alias, stamp="1")
    with pytest.raises(ValueError):
        index_es.publish(client, [], alias, stamp="2")
    with pytest.raises(Exception):
        index_es.publish(client, [{**doc("kr", "B"), "unknown": 1}], alias, stamp="3")  # dynamic strict라 bulk 실패
    assert list(client.indices.get_alias(name=alias)) == [first]
    assert not client.indices.exists(index=f"{alias}-3")
```

`doc(market, symbol)`은 Task 2의 문서 키를 모두 채운 dict를 만드는 테스트 도우미다. bulk 실패 때도 새 색인을 지우도록 `publish`가 `try/except`로 감싼다.

- [ ] **Step 2: 실패 확인**

Run: `dc --profile service up -d elasticsearch` 후 `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_index_es.py -q`
Expected: `AttributeError: module 'index_es' has no attribute 'publish'` (skip이 아니어야 한다)

- [ ] **Step 3: 구현** — 위 Interfaces 그대로.

- [ ] **Step 4: 통과 확인** — Step 2 명령, Expected: 5 passed, 0 skipped.

- [ ] **Step 5: Commit**

```bash
git add pipelines/spark/index_es.py pipelines/spark/tests/test_index_es.py
git commit -m "feat(collect): 종목 검색 색인 별칭 교체와 index_es 잡 추가"
```

---

### Task 4: DAG에 `index_es` 태스크, 명세서 2.4·2.5·2.7

**Files:**
- Modify: `pipelines/dags/bootstrap.py`, `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`
- Modify: `pipelines/dags/tests/test_bootstrap.py`, `pipelines/dags/tests/test_daily.py`
- Modify: `docs/spec.md` 2.4(bootstrap 순서 끝에 `index_es`, "index_es는 Elasticsearch를 붙일 때 더한다" 문장을 지금 상태로), 2.5(`index_es.py` 행: 두 시장 함께, 새 색인 후 별칭 교체), 2.7(`instrument` 매핑 요점에 `value_rank` 정의, 시세 없는 종목 제외, 별칭, 매핑 파일 위치)

**Interfaces:**
- Consumes: `common.spark_submit(job, *args)`.
- Produces: 세 DAG 모두 `load_service_db >> index_es`, 명령 `spark_submit("index_es.py")`(인자 없음, 정한 것 3).

- [ ] **Step 1: 실패하는 테스트** — `test_daily.py`의 `ORDER` 두 목록 끝에 `"index_es"`. `test_bootstrap_order`에 `assert dag.get_task("index_es").upstream_task_ids == {"load_service_db"}`, `len(dag.tasks) == 10`. 새 테스트:

```python
@pytest.mark.parametrize("dag_id", ["bootstrap", "daily_kr", "daily_us"])
def test_index_es_covers_both_markets(bag, dag_id):
    # 별칭 하나에 두 시장이 들어가므로 --market을 주면 다른 시장 종목이 검색에서 사라진다
    assert bag.dags[dag_id].get_task("index_es").bash_command == (
        "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/index_es.py"
    )
```

- [ ] **Step 2: 실패 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: `KeyError`/`TaskNotFound: index_es` 실패

- [ ] **Step 3: 구현** — 각 DAG에 `index_es = BashOperator(task_id="index_es", bash_command=spark_submit("index_es.py"))`를 `chain` 끝에 더하고, 같은 이유를 주석 한 줄로 단다.

- [ ] **Step 4: 통과 확인** — Step 2 명령, Expected: 전부 passed.

- [ ] **Step 5: 명세서 2.4·2.5·2.7 고치기** — 위 Files 줄의 내용.

- [ ] **Step 6: Commit**

```bash
git add pipelines/dags docs/spec.md
git commit -m "feat(collect): bootstrap·daily DAG에 index_es 태스크 추가"
```

---

### Task 5: 백엔드 검색 함수와 검색 품질 통합 테스트

**Files:**
- Create: `backend/market/search.py`
- Test: `backend/market/test_search_es.py` (`market/tests.py`가 모듈이라 `tests/` 폴더를 만들지 않는다)

**Interfaces:**
- Consumes: `settings.ELASTICSEARCH_URL`, `settings.ROOT / "infra/elasticsearch/instrument.json"`(테스트만).
- Produces:
  - `INDEX = "instrument"`, `ZONES = ("stock", "bond", "etf")`, `FIELDS = ("market", "symbol", "name", "currency", "exchange", "is_etf", "asset_class")`
  - `class SearchUnavailable(Exception)` — `str(e)`가 그대로 응답 `detail`이다.
  - `build_query(q: str, zone: str | None) -> dict` — 정한 것 7의 가중치로 `bool.should`의 `match` 다섯 개(`symbol` 10, `symbol.prefix` 5, `name.prefix` 4, `name_chosung` 4, `name` 1, `operator: and`), `minimum_should_match: 1`, `zone` 필터(`stock`: `is_etf` false / `bond`: `is_etf` true + `asset_class` bond / `etf`: `is_etf` true + `must_not` `asset_class` bond), `size: 10`, `sort: ["_score", {"value_rank": {"order": "asc", "missing": "_last"}}]`, `_source: FIELDS`.
  - `search(q: str, zone: str | None, index: str = INDEX) -> list[dict]` — `_source`들을 순서대로 돌려준다. `elasticsearch.NotFoundError` → `SearchUnavailable("검색 색인이 아직 없습니다.")`, `elasticsearch.ConnectionError`(시간 초과 포함) → `SearchUnavailable("검색 서버에 연결할 수 없습니다.")`. 클라이언트는 `Elasticsearch(url, request_timeout=2, max_retries=0)`를 URL별로 하나 만들어 둔다(`functools.lru_cache`).

- [ ] **Step 1: 실패하는 테스트** — `SimpleTestCase`. ES에 닿지 않거나 매핑 파일이 없으면 클래스 전체 `skipTest`. `setUpClass`에서 `test-instrument-<uuid>` 색인을 매핑 파일로 만들고 아래 문서를 `refresh=True`로 넣는다. `name_chosung`은 문서에 직접 적는다(백엔드는 `index_es`를 import하지 않는다).

| symbol | name | is_etf | asset_class | value_rank |
| --- | --- | --- | --- | --- |
| 005930 | 삼성전자 | F | equity | 1 |
| 006400 | 삼성SDI | F | equity | 3 |
| 207940 | 삼성바이오로직스 | F | equity | 4 |
| 005935 | 삼성전자우 | F | equity | 5 |
| 삼성X01~삼성X09 9종목(`900001`~`900009`) | 삼성테스트1~9 | F | equity | 101~109 |
| 069500 | KODEX 200 | T | equity | 2 |
| 114260 | KODEX 국고채3년 | T | bond | 20 |
| BRK.B (us, USD) | Berkshire Hathaway Inc. Class B | F | equity | 7 |

```python
def symbols(self, q, zone=None):
    return [r["symbol"] for r in search.search(q, zone, index=self.index)]

def test_korean_partial_name(self):            # 한글 일부
    assert self.symbols("삼성")[0] == "005930" and len(self.symbols("삼성")) == 10
def test_chosung(self):
    assert self.symbols("ㅅㅅㅈㅈ")[:2] == ["005930", "005935"]
def test_code_prefix(self):
    assert self.symbols("0059")[:2] == ["005930", "005935"]
def test_lowercase_ticker(self):
    assert self.symbols("brk.b")[0] == "BRK.B" and self.symbols("BRK")[0] == "BRK.B"
def test_inner_word_and_spacing(self):
    assert "005930" in self.symbols("전자") and self.symbols("kodex200")[0] == "069500"
def test_zones(self):
    assert self.symbols("kodex", "bond") == ["114260"]
    assert self.symbols("kodex", "etf") == ["069500"]
    assert "069500" not in self.symbols("kodex", "stock")
def test_row_shape(self):
    assert set(search.search("삼성전자", None, index=self.index)[0]) == set(search.FIELDS)
def test_special_characters_are_plain_text(self):
    assert self.symbols("삼성*")[0] == "005930" and isinstance(self.symbols('"'), list)
def test_missing_index_is_unavailable(self):
    with self.assertRaisesMessage(search.SearchUnavailable, "검색 색인이 아직 없습니다."):
        search.search("삼성", None, index=f"{self.index}-none")
```

같은 파일에 ES 없이 도는 클래스 하나:

```python
@override_settings(ELASTICSEARCH_URL="http://127.0.0.1:1")
def test_unreachable_server_is_unavailable(self):
    with self.assertRaisesMessage(search.SearchUnavailable, "검색 서버에 연결할 수 없습니다."):
        search.search("삼성", None)
```

- [ ] **Step 2: 실패 확인**

Run: `dc --profile service exec -T backend python manage.py test market.test_search_es -v 2`
Expected: `ImportError: cannot import name 'search' from 'market'`

- [ ] **Step 3: 구현** — 위 Interfaces 그대로.

- [ ] **Step 4: 통과 확인** — Step 2 명령, Expected: `OK`이고 `skipped`가 없다. 순위가 표와 다르게 나오면 가중치·`norms`부터 본다(정한 것 7). 테스트의 기대값을 바꾸지 않는다.

- [ ] **Step 5: Commit**

```bash
git add backend/market/search.py backend/market/test_search_es.py
git commit -m "feat(backend): 종목 검색 질의와 Elasticsearch 호출 추가"
```

---

### Task 6: `GET /api/instruments/search` 뷰, 명세서 4.3

**Files:**
- Create: `backend/market/views.py`
- Modify: `backend/config/urls.py` (`path("api/instruments/search", market_views.search)`를 evaluate 줄 옆에)
- Test: `backend/market/test_search_view.py`
- Modify: `docs/spec.md` 4.3 (`GET /instruments/search?q=&zone=` 행: `zone` 인자, 응답 한 행의 키, 50자 제한, 빈 검색어 `[]`, 503 두 경우)

**Interfaces:**
- Consumes: Task 5의 `search.search`, `search.SearchUnavailable`, `search.ZONES`.
- Produces: `views.search(request)` — `@api_view(["GET"])`, `@permission_classes([AllowAny])`. 200 본문은 행 목록 그대로(페이지로 감싸지 않는다). 입력 오류는 `ValidationError({"q": [...]})`·`ValidationError({"zone": [...]})`로 던져 `exception_handler`가 `fields`로 감싸게 한다. `SearchUnavailable`은 503 `{"detail": str(e)}`.

- [ ] **Step 1: 실패하는 테스트** — `SimpleTestCase`, `unittest.mock.patch("market.views.search.search")`로 ES를 뺀다.

```python
def test_returns_rows_in_order_and_passes_zone(self, m):
    m.return_value = [ROW_A, ROW_B]
    r = self.client.get("/api/instruments/search", {"q": " 삼성 ", "zone": "stock"})
    assert r.status_code == 200 and r.json() == [ROW_A, ROW_B]
    m.assert_called_once_with("삼성", "stock")
def test_blank_query_returns_empty_without_es(self, m):
    assert self.client.get("/api/instruments/search", {"q": "   "}).json() == [] and not m.called
def test_long_query_is_400(self, m):
    r = self.client.get("/api/instruments/search", {"q": "가" * 51})
    assert r.status_code == 400 and "q" in r.json()["fields"]
def test_unknown_zone_is_400(self, m):
    r = self.client.get("/api/instruments/search", {"q": "삼성", "zone": "cash"})
    assert r.status_code == 400 and "zone" in r.json()["fields"]
def test_unavailable_is_503(self, m):
    m.side_effect = search.SearchUnavailable("검색 서버에 연결할 수 없습니다.")
    r = self.client.get("/api/instruments/search", {"q": "삼성"})
    assert r.status_code == 503 and r.json() == {"detail": "검색 서버에 연결할 수 없습니다."}
```

로그인하지 않은 클라이언트로 부르므로 위 테스트들이 `AllowAny`도 함께 확인한다.

- [ ] **Step 2: 실패 확인**

Run: `dc --profile service exec -T backend python manage.py test market.test_search_view`
Expected: `ModuleNotFoundError: No module named 'market.views'`

- [ ] **Step 3: 구현** — 위 Interfaces 그대로. 50자 제한은 상수 `MAX_Q = 50`.

- [ ] **Step 4: 통과 확인** — `dc --profile service exec -T backend python manage.py test`(전체), Expected: 기존 테스트와 새 테스트 모두 `OK`, `skipped` 없음.

- [ ] **Step 5: 명세서 4.3 고치기** — 위 Files 줄의 내용.

- [ ] **Step 6: Commit**

```bash
git add backend/market/views.py backend/config/urls.py backend/market/test_search_view.py docs/spec.md
git commit -m "feat(backend): 종목 검색 API 추가"
```

---

### Task 7: 실제 데이터로 끝까지 확인

**Files:** 없음(확인만. 결과는 노션 카드 '결과 > 확인 방법'에 적는다)

- [ ] **Step 1: 실제 silver로 색인**

Run: `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 /opt/project/pipelines/spark/index_es.py`
Expected: 시장별 문서 수(국내·미국 각각 수천 건)와 새 색인 이름이 찍히고, `curl -s localhost:9200/_cat/aliases/instrument`가 그 색인 하나를 가리킨다.

- [ ] **Step 2: API로 약속 3의 검색어 확인**

Run: `curl -s "localhost:8001/api/instruments/search?q=삼성"`, `q=ㅅㅅㅈㅈ`, `q=0059`, `q=brk.b`, `q=kodex&zone=bond`(한글은 `--data-urlencode`와 `-G`로 보낸다)
Expected: 차례로 10건 안에 삼성전자(005930), 삼성전자, 005930, BRK.B가 있고, 마지막은 국내 채권 ETF만 나온다. 다섯 결과를 카드 '확인 방법'에 붙인다.

- [ ] **Step 3: 장애 확인** — `dc stop elasticsearch` 후 Step 2의 첫 요청, Expected: 503 `{"detail": "검색 서버에 연결할 수 없습니다."}`. 다시 `dc --profile service up -d elasticsearch`.

- [ ] **Step 4: 전체 테스트** — Spark `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`, DAG `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`, 백엔드 `dc --profile service exec -T backend python manage.py test`, Expected: 모두 통과, skip 없음.
