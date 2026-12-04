# evaluate 군집 반영(S4-3, JMC-50) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** evaluate가 시장별 최신 `batch_cluster`로 자산을 묶고, 군집에 없는 자산은 3단계 대체 묶음을 쓰며, 같은 묶음 읽기 함수를 proposal(S4-6)·curation(S4-4)이 가져다 쓸 수 있다.

**Architecture:** `backend/risk/groups.py` 한 파일에 묶음 규칙을 모은다. 대체 묶음(`views._group`을 옮김)과 군집 표 읽기를 합쳐 자산마다 `cluster_id`를 정하고, 묶음 이름과 `method` 꼬리표를 함께 돌려준다. `views.evaluate_holdings`는 `_group` 대신 이 함수를 쓴다. 군집 표에서 종목을 찾으려고 `load_assets`의 종목 행에 `instrument_id`를 더한다(응답에는 나가지 않는다).

**Tech Stack:** Django 5.2, DRF, PostgreSQL 16, Django 캐시(Redis, 테스트는 LocMem).

**Spec:** `docs/spec.md` 3.5의 5·6번, 4.2 `batch_cluster`, 4.3 evaluate(마지막 두 항목: 대체 묶음, 묶음 읽기). 분할표 `docs/superpowers/plans/2026-12-04-stage4-cards.md` 약속 1·2.

## Global Constraints

- 대체 묶음: 업종이 있는 주식은 `"{market}-sector-{업종}"`(이름은 업종명), ETF·현금은 `"asset-{asset_class}"`(이름은 `null`). 지금 `views._group`과 같은 값이다(명세서 4.3).
- 묶음은 시장마다 `batch_cluster`의 가장 최근 `as_of`에서 읽고, 그 표에 없는 자산은 대체 묶음을 쓴다(명세서 4.3).
- `method`: 군집을 쓴 자산이 있으면 그 표의 `method`(예: `cluster@1`)를, 대체 묶음을 쓴 자산이 있으면 `sector_fallback`을 붙인다. 순서는 `<예측 method들>+lw@1+<군집 method들(정렬)>+sector_fallback`(명세서 4.3 예시 `har@1+lw@1+cluster@1+sector_fallback`).
- `cluster_id`는 문자열로 읽고 `"{market}-"`로 시작하지 않으면 접두어를 붙인다(정수 7 → `"kr-7"`). 지금 모델은 `IntegerField`이고 문자열 마이그레이션은 S4-1 몫이다(분할표 약속 1). 구현 중 시장 간 번호 겹침이 리뷰에서 나와 접두어를 더했고, 아래 태스크의 `"7"` 기대값은 실제 테스트에서 `"kr-7"`이다.
- 응답 모양(`assets[].cluster_id`, `clusters[]`의 `cluster_id·name·weight·risk_share`, `warnings`)은 바꾸지 않는다. 실효 군집 수 필드는 넣지 않는다(카드 범위 밖).

## Review Focus

1. 한 시장만 군집이 있고 다른 시장은 표가 빈 경우: 군집 시장 종목은 군집으로, 다른 시장 종목은 대체 묶음으로 묶여야 한다 → Task 1 `test_market_without_clusters_falls_back`.
2. 지난달 군집에는 있었는데 최신 `as_of`에 빠진 종목(대상 조건에서 탈락): 옛 군집이 아니라 대체 묶음이어야 한다 → Task 1 `test_uses_latest_as_of_only`.
3. 보유 종목 여럿이 같은 군집: `clusters[]`에 한 줄로 합쳐지고 비중·위험 기여가 더해져야 한다 → Task 2 `test_evaluate_groups_by_cluster`.
4. 군집 한도를 넘는 묶음: 경고가 군집 ID로 나와야 화면이 군집 이름을 찾는다 → Task 2 `test_cluster_over_limit_uses_cluster_id`.
5. `cluster_name`이 비어 있는 행(모델이 `null=True`): 500 없이 이름 `null`로 내보낸다(화면은 '기타'로 보인다) → Task 1 `test_null_cluster_name_passes_through`.

---

### Task 1: 묶음 읽기 함수 `risk/groups.py`

**Files:**
- Create: `backend/risk/groups.py`
- Modify: `backend/risk/views.py` (`_group` 삭제, Task 2에서 호출부 교체 — 이 태스크에서는 `_group`을 groups.py로 옮기고 views는 `from risk.groups import fallback_group`으로 그대로 동작하게 둔다)
- Modify: `backend/risk/tests/fixtures.py` (`make_cluster` 추가)
- Test: `backend/risk/tests/test_groups.py`

**Interfaces:**
- Produces:
  - `fallback_group(asset: dict) -> tuple[str, str | None]` — 지금 `views._group`과 같은 동작
  - `@dataclass(frozen=True) class Groups: ids: list[str]; names: dict[str, str | None]; methods: list[str]`
    - `ids[n]`은 `assets[n]`의 묶음 ID, `names`는 ID → 이름, `methods`는 `[군집 method들(정렬)..., "sector_fallback"(대체를 쓴 자산이 있을 때만)]`
  - `group_assets(assets: list[dict]) -> Groups` — 종목 자산은 `market`·`instrument_id` 키를, 현금 자산은 `cash_currency` 키를 가진다
  - fixtures: `make_cluster(inst, cluster_id, name="군집", *, as_of=AS_OF, method="cluster@1") -> Cluster`

- [ ] **Step 1: 실패하는 테스트 작성** (`test_groups.py`, `TestCase` + `override_settings(CACHES=LOCMEM)`, `setUp`에서 `cache.clear()`)

자산 dict는 `load_assets`가 만드는 모양을 최소로 흉내 낸다.

```python
CASH = {"cash_currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None}

def asset(i):
    return {"market": i.market, "instrument_id": i.id, "is_etf": i.is_etf, "sector": i.sector,
            "asset_class": i.asset_class}

def test_cluster_member_and_fallbacks(self):
    a = make_instrument("kr", "005930", seed=1); b = make_instrument("kr", "000660", seed=2)
    etf = make_instrument("kr", "114260", is_etf=True, asset_class="bond", sector=None, seed=3)
    make_cluster(a, 7, "반도체 · 삼성전자")
    g = group_assets([asset(a), asset(b), asset(etf), CASH])
    assert g.ids == ["7", "kr-sector-반도체", "asset-bond", "asset-cash"]
    assert g.names["7"] == "반도체 · 삼성전자" and g.names["kr-sector-반도체"] == "반도체"
    assert g.names["asset-bond"] is None
    assert g.methods == ["cluster@1", "sector_fallback"]

def test_empty_table_is_all_fallback(self):
    a = make_instrument("kr", "005930")
    g = group_assets([asset(a)])
    assert g.ids == ["kr-sector-반도체"] and g.methods == ["sector_fallback"]

def test_all_clustered_has_no_fallback_tag(self):
    a = make_instrument("kr", "005930"); make_cluster(a, 7)
    assert group_assets([asset(a)]).methods == ["cluster@1"]

def test_uses_latest_as_of_only(self):
    a = make_instrument("kr", "005930", seed=1); b = make_instrument("kr", "000660", seed=2)
    make_cluster(a, 3, as_of=AS_OF - timedelta(days=30)); make_cluster(b, 3, as_of=AS_OF - timedelta(days=30))
    make_cluster(a, 7, as_of=AS_OF)
    assert group_assets([asset(a), asset(b)]).ids == ["7", "kr-sector-반도체"]

def test_market_without_clusters_falls_back(self):
    a = make_instrument("kr", "005930"); u = make_instrument("us", "AAPL", sector="IT")
    make_cluster(a, 7)
    assert group_assets([asset(a), asset(u)]).ids == ["7", "us-sector-IT"]

def test_null_cluster_name_passes_through(self):
    a = make_instrument("kr", "005930"); make_cluster(a, 7, None)
    assert group_assets([asset(a)]).names == {"7": None}
```

- [ ] **Step 2: 실패 확인**

Run: `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile service run --rm --no-deps -T backend python manage.py test risk.tests.test_groups`
Expected: `ModuleNotFoundError: No module named 'risk.groups'` 또는 `make_cluster` ImportError

- [ ] **Step 3: `groups.py` 구현**

- `fallback_group`은 `views._group` 본문과 주석을 그대로 옮긴다.
- 최신 `as_of`는 `Cluster.objects.values("instrument__market").annotate(as_of=Max("as_of"))`로 시장별로 구하고 `cache` 키 `"risk:cluster_as_of"`에 600초 둔다(`data.latest_as_of`와 같은 이유: 표 전체 집계).
- 보유 종목 행은 `Cluster.objects.filter(<시장별 Q(instrument__market=m, as_of=d)를 OR>, instrument_id__in=<종목 id들>)` 한 번으로 읽는다. 보유 시장에 군집이 하나도 없으면 질의하지 않는다.
- `views.py`는 `_group`을 지우고 `from risk.groups import fallback_group`으로 바꿔 기존 호출(`_group(a)` → `fallback_group(a)`)이 그대로 돈다.

- [ ] **Step 4: 통과 확인**

Run: Step 2 명령, 그리고 `... python manage.py test risk`
Expected: `test_groups` 6개 OK, 기존 risk 테스트 전부 OK

- [ ] **Step 5: 커밋**

```bash
git add backend/risk/groups.py backend/risk/views.py backend/risk/tests/fixtures.py backend/risk/tests/test_groups.py
git commit -m "feat(backend): 시장별 최신 군집으로 자산을 묶는 함수 추가"
```

### Task 2: evaluate가 군집 묶음과 method를 쓴다

**Files:**
- Modify: `backend/risk/data.py` (`load_assets`의 종목 자산 dict에 `"instrument_id": i.id`)
- Modify: `backend/risk/views.py` (`evaluate_holdings`의 묶음·`method`)
- Modify: `docs/spec.md` 4.3 (구현과 다른 곳이 있을 때만)
- Test: `backend/risk/tests/test_evaluate.py`

**Interfaces:**
- Consumes: `group_assets(assets) -> Groups` (Task 1)
- Produces: evaluate 응답 `method == "+".join([*예측 methods, "lw@1", *groups.methods])`, `assets[n]["cluster_id"] == groups.ids[n]`, `clusters[].name == groups.names[id]`. `instrument_id`는 응답에 나가지 않는다(`STOCK_FIELDS`가 거른다).

- [ ] **Step 1: 실패하는 테스트 작성** (`test_evaluate.py` `EvaluateTests`에 추가)

```python
def test_evaluate_groups_by_cluster(self):
    a = make_instrument("kr", "005930", seed=1); b = make_instrument("kr", "000660", seed=2)
    make_cluster(a, 7, "반도체 · 삼성전자"); make_cluster(b, 7, "반도체 · 삼성전자")
    body = self.post({"holdings": [stock("kr", "005930"), stock("kr", "000660"), KRW]}).json()
    assert [x["cluster_id"] for x in body["assets"]] == ["7", "7", "asset-cash"]
    clusters = {c["cluster_id"]: c for c in body["clusters"]}
    assert set(clusters) == {"7", "asset-cash"} and clusters["7"]["name"] == "반도체 · 삼성전자"
    assert np.isclose(clusters["7"]["weight"], body["assets"][0]["weight"] + body["assets"][1]["weight"])
    assert body["method"] == "har@1+lw@1+cluster@1+sector_fallback"
    assert "instrument_id" not in body["assets"][0]

def test_cluster_over_limit_uses_cluster_id(self):
    a = make_instrument("kr", "005930"); make_cluster(a, 7)
    body = self.post({"holdings": [stock("kr", "005930")]}).json()
    assert {"type": "cluster_over_limit", "cluster_id": "7"} in body["warnings"]
    assert body["method"] == "har@1+lw@1+cluster@1"
```

기존 `test_response_shape_and_profile_defaults_to_neutral`(`method == "har@1+lw@1+sector_fallback"`)과 `test_sector_fallback_groups`는 고치지 않고 그대로 통과해야 한다(완료 조건 3: 표가 비면 지금과 같다).

- [ ] **Step 2: 실패 확인**

Run: `... python manage.py test risk.tests.test_evaluate`
Expected: 새 두 테스트 FAIL(`cluster_id`가 `"kr-sector-반도체"`, `method`에 `cluster@1` 없음)

- [ ] **Step 3: 구현**

- `data.py` 종목 자산 dict에 `"instrument_id": i.id`.
- `views.evaluate_holdings`: `groups = group_assets(assets)`로 `ids = groups.ids`, `names = groups.names`, `method = "+".join([*methods, "lw@1", *groups.methods])`. `fallback_group` import는 더 쓰지 않으면 지운다.

- [ ] **Step 4: 통과 확인과 전체 테스트**

Run: `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile service run --rm --no-deps -T backend python manage.py test`
Expected: 모두 OK(ES가 꺼져 있으면 검색 테스트 클래스가 skip 1건)

- [ ] **Step 5: 명세서 대조**

`docs/spec.md` 4.3 evaluate의 "묶음(`cluster_id`)은 시장마다…" 항목과 `method` 규칙이 구현과 같은지 본다. 다르면 명세서를 구현에 맞게 고친다(같으면 고치지 않는다).

- [ ] **Step 6: 커밋**

```bash
git add backend/risk/data.py backend/risk/views.py backend/risk/tests/test_evaluate.py
git commit -m "feat(backend): evaluate 묶음과 method에 군집 반영"
```
