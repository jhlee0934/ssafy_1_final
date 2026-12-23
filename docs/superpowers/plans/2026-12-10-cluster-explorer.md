# 군집 탐색 화면 구현 계획

> **대체됨(2026-12-10):** 이 계획의 트리맵·ECharts 지도는 사용자 요청으로 확대 지도(`frontend/src/components/clusters/ClusterZoomMap.vue`)로 바뀌었다. 지도는 명세서 5.2 `/clusters` 행을 따른다. 백엔드 점수·상세 카드·보유 표시 작업은 이 계획대로다.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/clusters`에 편상관 군집 지도(상위 → 하위 2단 트리맵)를 그린다. 칸 색은 소속 종목 위험 점수 중앙값의 등급이고, 로그인한 사용자는 자기 종목이 든 묶음이 굵은 테두리와 글자로 강조된다. 칸을 고르면 옆 상세 카드에 소속 종목과 내 위험 기여가 나온다.

**Architecture:** 백엔드는 `GET /clusters/tree`의 하위 군집에 `score`(중앙값)·`score_n`만 더한다. 화면의 계산(트리맵 노드, 보유 묶음, 상세 목록)은 `frontend/src/clusters.js`의 순수 함수로 두고 `node --test`로 검사한다. 보유 정보는 새 API 없이 포트폴리오 스토어의 `evaluate` 결과(`result.assets[].cluster_id`, `result.clusters[].risk_share`)를 쓴다. 고른 묶음은 주소(`?c=g-3`)에 둔다.

**Tech Stack:** Django REST Framework, Vue 3 `<script setup>`, Vue Router, Pinia, ECharts(`vue-echarts`, treemap), `node --test`

**Spec:** `docs/spec.md` 3.5(편상관 군집), 4.3의 `GET /clusters/tree` 응답, 5.2(화면 목록), 5.5(표현 규칙). 결정 출처: 후속 순서 문서 `docs/superpowers/plans/2026-12-08-followup-order.html`의 '군집 탐색 화면 — 위험 색·내 종목 강조'와 2026-12-10 사용자 결정(위험 색 = 종목 위험 점수 중앙값, 모양 = 트리맵 + 상세 카드).

## 시작 전

- 원격 develop(`4fb75fd` 이후)에서 딴다: `git fetch origin && git switch -c feature/frontend-cluster-explorer origin/develop`. 이 계획 파일(추적 안 됨)은 브랜치를 옮겨도 따라온다.
- 브랜치를 딸 때 `notion-task-new`로 카드를 만든다(사용자 결정). 카드 제목 '군집 탐색 화면'.

## Global Constraints

- 판정어·권유어는 `copy.js`의 `BANNED_WORDS`(`좋, 나쁘, 안전, 싸, 비싸, 사라, 팔아, 매수, 매도, 저평가, 고평가, 사세요, 파세요`)를 쓰지 않는다. 새 문장은 모두 `copy.js`에 두고 `copy.test.js`의 '문구에 판정어가 없다' 목록에 넣는다.
- 묶음 문구는 '분산 효과를 높이라'가 아니라 '같이 움직이는 종목 묶음'으로 쓴다(5.3의 6번, 3.5의 7번).
- 등급 이름은 '매우 낮음~매우 높음'(`GRADE_NAMES`), 점수 숫자는 `displayScore`, 등급은 `gradeOf`. 등급 색은 늘 글자와 함께 쓴다(5.5).
- 색은 `styles.css`의 `--grade-1~5`를 쓴다. ECharts 캔버스는 CSS 변수를 못 읽으므로 컴포넌트가 `getComputedStyle(document.documentElement).getPropertyValue('--grade-N').trim()`으로 읽어 넘긴다(값을 JS에 다시 적지 않는다). 칸 글자색은 `portfolio.js`의 `cellColors(bg)`(4.5:1)로 정한다. 점수 없는 칸은 `portfolio.js`의 `NEUTRAL`.
- 화면 CSS는 `styles.css` 변수(`--space-1~4`, `--fs-*`, `--radius*`)와 공통 클래스(`.page`, `.page-head`, `.card`, `.data-table`, `.num`, `.chip`, `.sr-only`, `.as-of`)를 쓰고, scoped CSS에는 이 화면의 배치만 둔다. 48rem 아래는 상세 카드가 트리맵 아래로 내려간다.
- 계산값 옆에 기준일(`as_of`)을 쓴다.
- 미국 종목명은 `stocks.js`의 `shortName(name, market)`으로 줄인다.
- 군집 트리는 로그인 없이 보인다(API가 `AllowAny`). 보유 강조만 로그인 사용자에게.
- 화면 작업에는 interfaces 스킬을 쓴다(CLAUDE.md).

## Review Focus

1. **달마다 다시 나뉜 뒤의 옛 주소**: `?c=g-12`가 새 트리에 없으면 오류 없이 '묶음을 고르세요' 상태로 돌아간다. → Task 2 `findCluster returns null for unknown id`.
2. **보유 종목이 상위 20명 밖**: `members`는 시가총액 상위 20개뿐이라, 보유 종목이 그 밖이면 상세 카드에서 사라지면 안 된다. 목록 아래 '내 종목' 줄로 따로 보인다. → Task 2 `memberRows keeps held assets outside top members`.
3. **보유 정보가 없을 때**: 비로그인, 빈 포트폴리오, `evaluate` 결과 `null`(시세 없는 종목 등)이면 강조 없이 화면이 그대로 나온다. → Task 2 `heldByCluster handles null result`.
4. **점수 없는 묶음**: 소속 종목에 최신 위험 점수가 하나도 없으면 `score: null`이고 칸은 중립 회색, 글자는 '점수 없음'. → Task 1 `test_tree_score_null_without_scores`, Task 2 `treemapNodes marks missing score`.
5. **대체 묶음에 든 보유 자산**: `cluster_id`가 `kr-sector-…`·`asset-equity`인 보유 자산은 트리의 하위 군집이 아니다. '내 종목이 든 묶음' 칩에 넣으면 눌러도 고를 칸이 없으므로 트리에 있는 `g-` 묶음만 칩이 된다. → Task 2 `heldClusters skips ids missing from tree`.

## 파일 구조

| 파일 | 책임 | 작업 |
| --- | --- | --- |
| `backend/market/tree.py` | 하위 군집 `score`·`score_n` | 1 |
| `backend/market/test_tree.py` | 위 시험 | 1 |
| `frontend/src/clusters.js`(+`clusters.test.js`) | 트리맵 노드, 보유 묶음, 상세 목록, 찾기 | 2 |
| `frontend/src/copy.js`(+`copy.test.js`) | 군집 화면 문장 | 2 |
| `frontend/src/components/clusters/ClusterTreemap.vue` | 2단 트리맵과 범례 | 3 |
| `frontend/src/components/clusters/ClusterDetail.vue` | 고른 묶음의 상세 카드 | 3 |
| `frontend/src/views/ClusterView.vue` | 불러오기, 선택(주소), 보유 칩, 업종 가지 표 | 3 |
| `frontend/src/router/index.js`, `components/AppLayout.vue` | `/clusters` 경로와 메뉴 '종목 묶음' | 3 |
| `docs/spec.md` | 4.3 트리 응답 `score`·`score_n`, 5.2 `/clusters` 행 | 1, 3 |

---

### Task 1: 트리 응답에 묶음 위험 점수 중앙값

**Files:**
- Modify: `backend/market/tree.py` (`_build`)
- Test: `backend/market/test_tree.py`
- Modify: `docs/spec.md` 4.3 `GET /clusters/tree` 응답 예시와 아래 설명

**Interfaces:**
- Produces: 트리 응답 `parents[].children[]`에 `"score": float | null`, `"score_n": int`. 상위(`parents[]`)와 `fallback[]`에는 더하지 않는다.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `setUp`에 `RiskScore`를 만든다(`market.models.RiskScore`, `method="pct4+dil@2"`). 국내 점수 as_of `2026-12-04`, 미국 `2026-12-03`. `g-3`에 약한 소속 `kr:000660`(점수 70)과 ETF `us:SOXX`(`role="etf"`, 점수 10)를 더한다. 삼성전자 30, MU 50, MU의 옛 행(`2026-12-01`, 90)도 넣는다.

```python
def test_tree_child_score_is_median_of_members(self):
    c = self.tree()["parents"][0]["children"][0]
    # 중심·핵심·약한 소속만(ETF 제외), 시장별 최신 as_of만: 30, 50, 70
    assert (c["id"], c["score"], c["score_n"]) == ("g-3", 50, 3)

def test_tree_score_null_without_scores(self):
    c = self.tree()["parents"][0]["children"][1]
    assert (c["id"], c["score"], c["score_n"]) == ("g-5", None, 0)
```

- [ ] **Step 2: 실패 확인** — `dc --profile service exec -T backend python manage.py test market.test_tree` (`dc` = `docker compose -f infra/docker-compose.yml --env-file .env`). Expected: `KeyError: 'score'`.

- [ ] **Step 3: `_scores(as_of: date) -> dict[str, tuple[float | None, int]]`를 `tree.py`에 둔다** — `Cluster(as_of=as_of, role__in=("hub", "core", "weak"))`의 `cluster_id`·`instrument_id`를 읽고, `market.queries.score_as_of()`의 시장별 최신 날짜로 `RiskScore.total`(`null` 제외)을 모아 `statistics.median`. `score_as_of()`가 `Unavailable`을 던지면 빈 dict(트리는 점수 없이 나간다). `_build`의 하위 노드에 `score`·`score_n`을 넣는다. 주석 두 줄: ETF를 빼는 까닭(`size`가 핵심·약한 소속만 세는 것과 맞춘다, 명세서 4.3), 트리 캐시 10분이라 일간 점수도 10분 안에 반영된다는 것.

- [ ] **Step 4: 통과 확인** — 같은 명령. Expected: `OK`. 이어서 `... manage.py test market` 전체 OK.

- [ ] **Step 5: 명세서 고침** — 4.3 응답 예시의 하위 노드에 `"score": 41.5, "score_n": 38`을 넣고, 설명에 한 줄: "`score`는 핵심·약한 소속(ETF 제외) 중 시장별 최신 종목 위험 점수가 있는 종목의 중앙값이고 `score_n`은 그 수다. 하나도 없으면 `null`·0이다."

- [ ] **Step 6: 커밋** — `feat(backend): 군집 트리 하위 묶음에 위험 점수 중앙값 추가`

---

### Task 2: 화면 도우미와 문장

**Files:**
- Create: `frontend/src/clusters.js`, `frontend/src/clusters.test.js`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`

**Interfaces:**
- Consumes: Task 1의 트리 응답, 포트폴리오 스토어 `result`(명세서 4.3 evaluate 응답), `copy.js`의 `gradeOf`, `stocks.js`의 `shortName`
- Produces (`clusters.js`):
  - `heldByCluster(result) -> Map<string, { riskShare: number | null, assets: { market, symbol, name }[] }>` — 종목 행(`market`이 있는 자산)만, `cluster_id`로 묶음. `riskShare`는 `result.clusters`에서 같은 `cluster_id`의 `risk_share`. `result`가 `null`이면 빈 Map.
  - `treemapNodes(tree, held) -> { id, name, value, children: { id, name, value, score, grade, held }[] }[]` — `value`는 `size`, `grade`는 `gradeOf(score)`(없으면 `null`), `held`는 그 묶음 보유 종목 수(없으면 0).
  - `findCluster(tree, id) -> { parent, child } | null` — 하위 군집 id만 찾는다.
  - `heldClusters(tree, held) -> { id, name, riskShare }[]` — 트리에 있는 하위 군집만, `riskShare` 내림차순.
  - `memberRows(child, heldEntry) -> { members: { market, symbol, name, role, held: boolean }[], others: { market, symbol, name }[] }` — `others`는 보유했지만 `members`에 없는 종목.
- Produces (`copy.js`):
  - `CLUSTER_INTRO` = `'시장 지수의 영향을 걷어 낸 뒤에도 수익률이 함께 움직인 종목끼리 묶었습니다. 업종 이름이 달라도 같은 묶음일 수 있습니다.'`
  - `CLUSTER_SCOPE_NOTE` = `'시장 전체가 함께 내리는 위험은 묶음을 나눠도 줄지 않습니다. 그 위험은 포트폴리오의 예상 변동성에 담깁니다.'` (제안서 '군집의 한계')
  - `CLUSTER_UNAVAILABLE` = `'군집 계산 결과가 아직 없습니다.'` (트리 503)
  - `CLUSTER_LOGIN_HINT` = `'로그인하면 내 종목이 든 묶음을 표시합니다.'`
  - `FALLBACK_BRANCH_NOTE` = `'군집에 들지 못한 종목은 업종으로 묶어 보여 줍니다.'`
  - `clusterScoreText(score, n) -> string` — `'소속 종목 위험 점수 중앙값 41 · 보통 (점수 있는 38종목)'`, `score`가 `null`이면 `'점수가 있는 소속 종목이 없음'`
  - `heldRiskText(riskShare) -> string` — `'내 포트폴리오 위험의 58.0%가 이 묶음에서 나옵니다'`
  - `ROLE_NAMES` = `{ hub: '중심', weak: '약한 소속' }` (핵심 `core`는 꼬리표 없음)
  - `membersNote(shown, size) -> string | null` — `size > shown`이면 `'40종목 중 시가총액 상위 20개만 보여 줍니다'`, 아니면 `null`

- [ ] **Step 1: 실패하는 시험을 쓴다** (`clusters.test.js`, 작은 트리 하나를 맨 위에 둔다: `gp-1` 아래 `g-3`(size 40, score 50, members `kr:005930`·`us:MU`), `g-5`(size 3, score null))

```js
test('heldByCluster handles null result', () => {
  assert.equal(heldByCluster(null).size, 0)
})
test('heldByCluster groups stock assets and skips cash', () => {
  const result = { assets: [{ market: 'kr', symbol: '005930', name: '삼성전자', cluster_id: 'g-3' },
                            { cash_currency: 'KRW', cluster_id: 'asset-cash' }],
                   clusters: [{ cluster_id: 'g-3', risk_share: 0.58 }, { cluster_id: 'asset-cash', risk_share: 0 }] }
  const h = heldByCluster(result)
  assert.deepEqual([...h.keys()], ['g-3'])
  assert.equal(h.get('g-3').riskShare, 0.58)
})
test('treemapNodes marks missing score', () => {
  const [p] = treemapNodes(TREE, new Map())
  assert.deepEqual(p.children.map((c) => [c.id, c.value, c.grade, c.held]), [['g-3', 40, 3, 0], ['g-5', 3, null, 0]])
})
test('findCluster returns null for unknown id', () => {
  assert.equal(findCluster(TREE, 'g-999'), null)
  assert.equal(findCluster(TREE, 'gp-1'), null)
  assert.equal(findCluster(TREE, 'g-5').parent.id, 'gp-1')
})
test('heldClusters skips ids missing from tree', () => {
  const held = new Map([['g-3', { riskShare: 0.2, assets: [] }], ['kr-sector-금융', { riskShare: 0.5, assets: [] }]])
  assert.deepEqual(heldClusters(TREE, held).map((c) => c.id), ['g-3'])
})
test('memberRows keeps held assets outside top members', () => {
  const entry = { riskShare: 0.3, assets: [{ market: 'kr', symbol: '005930', name: '삼성전자' }, { market: 'kr', symbol: '000660', name: 'SK하이닉스' }] }
  const { members, others } = memberRows(findCluster(TREE, 'g-3').child, entry)
  assert.deepEqual(members.filter((m) => m.held).map((m) => m.symbol), ['005930'])
  assert.deepEqual(others.map((o) => o.symbol), ['000660'])
})
```

`copy.test.js`: `clusterScoreText(41.9, 38)` → `'소속 종목 위험 점수 중앙값 41 · 보통 (점수 있는 38종목)'`, `clusterScoreText(null, 0)` → `'점수가 있는 소속 종목이 없음'`, `heldRiskText(0.58)` → `'내 포트폴리오 위험의 58.0%가 이 묶음에서 나옵니다'`, `membersNote(20, 40)` → `'40종목 중 시가총액 상위 20개만 보여 줍니다'`, `membersNote(3, 3)` → `null`. 판정어 검사 목록에 새 상수 다섯 개, `clusterScoreText(50, 1)`, `heldRiskText(0.1)`, `...Object.values(ROLE_NAMES)`를 더한다.

- [ ] **Step 2: 실패 확인** — `cd frontend && npm test`. Expected: `clusters.js`를 못 찾음, `copy.js` export 없음.

- [ ] **Step 3: 구현** — 위 Interfaces 그대로. `clusters.js`는 계산만 하고 문장은 `copy.js`에 둔다. 종목 키는 `` `${market}:${symbol}` ``.

- [ ] **Step 4: 통과 확인** — `npm test` 전체 통과.

- [ ] **Step 5: 커밋** — `feat(frontend): 군집 화면 도우미와 문장 추가`

---

### Task 3: `/clusters` 화면

**Files:**
- Create: `frontend/src/views/ClusterView.vue`, `frontend/src/components/clusters/ClusterTreemap.vue`, `frontend/src/components/clusters/ClusterDetail.vue`
- Modify: `frontend/src/router/index.js`, `frontend/src/components/AppLayout.vue`, `docs/spec.md` 5.2

**Interfaces:**
- Consumes: Task 2의 `clusters.js`·`copy.js` export, `api('/clusters/tree')`, `usePortfolioStore`(`currentId`, `result`, `load()`), `useAuthStore().user`
- `ClusterTreemap` props: `nodes`(= `treemapNodes(...)`), `selected: string | null`, `colors: string[5]`(`--grade-1~5` 값). emits `select(id)` (하위 칸만).
- `ClusterDetail` props: `found`(= `findCluster(...)`, `null`이면 '왼쪽에서 묶음을 고르세요'), `held`(그 묶음의 `heldByCluster` 항목 또는 `undefined`).

- [ ] **Step 1: 경로와 메뉴** — 라우터에 `{ path: '/clusters', name: 'clusters', component: () => import('../views/ClusterView.vue'), meta: { title: '종목 묶음' } }`를 `/stocks/:market/:symbol` 다음에 둔다(echarts를 첫 묶음에 넣지 않으려고 늦게 받는다, 기존 주석과 같은 이유). `AppLayout`의 `menu`에서 '종목' 다음에 `{ to: '/clusters', label: '종목 묶음' }`.

- [ ] **Step 2: `ClusterView.vue`** — 순서대로:
  - 머리(`.page-head`): 제목 '같이 움직이는 종목 묶음', `.as-of`에 `tree.as_of` 기준, 아래 `CLUSTER_INTRO`.
  - 불러오기: `api('/clusters/tree')`. 503이면 `CLUSTER_UNAVAILABLE`, 그 밖의 실패는 `e.detail`.
  - 보유: `auth.user`이고 `portfolio.currentId == null`이면 `portfolio.load()`를 한 번 부른다(이미 주 화면을 연 세션이면 편집 중인 표의 결과를 그대로 쓴다 — `load()`는 표를 저장본으로 덮으므로 부르지 않는다). `held = heldByCluster(portfolio.result)`. 비로그인이면 `CLUSTER_LOGIN_HINT`.
  - '내 종목이 든 묶음' 칩 줄: `heldClusters(tree, held)`를 `.chip` 버튼으로, 글자는 이름과 `formatPct(riskShare)`. 누르면 고른다.
  - 고르기 상자: `<select>` 하나, 상위 군집마다 `<optgroup>`, 하위 군집마다 `<option>`(이름·종목 수). 트리맵 캔버스는 키보드로 못 고르므로 이것이 키보드 길이다.
  - 본문 2열(넓은 화면): `ClusterTreemap` | `ClusterDetail`. 48rem 아래는 한 줄.
  - 선택은 `route.query.c`. 고르면 `router.replace({ query: { ...route.query, c: id } })`(칸을 여러 번 눌러도 뒤로 가기 기록이 쌓이지 않게).
  - 업종 가지 표(`.data-table`): 제목 아래 `FALLBACK_BRANCH_NOTE`. 열: 시장(`MARKET_NAMES`), 업종, 종목 수(`.num`), 대표 종목(대시보드 링크, `shortName`).
  - 맨 아래 `CLUSTER_SCOPE_NOTE`.
  - 등급 색: `onMounted`에서 `getComputedStyle`로 `--grade-1~5`를 읽어 `colors`로 넘긴다.

- [ ] **Step 3: `ClusterTreemap.vue`** — `RiskTreemap.vue`처럼 `TreemapChart`·`TooltipComponent`·`CanvasRenderer`만 `use`한다. 두 단계 `levels`: 상위는 `upperLabel`로 이름을 쓰고 테두리만, 하위 칸은 `cellColors(grade ? colors[grade - 1] : NEUTRAL)`의 `bg`·`fg`. 칸 글자는 `{b|이름}\n{gradeName 또는 '점수 없음'}\n{held > 0이면 '내 종목 n'}`. 보유 칸은 `borderColor: '#1f2328', borderWidth: 3`, 고른 칸은 `borderWidth: 4`. `nodeClick: false`, `roam: false`, 빵부스러기 숨김. 툴팁은 이름·종목 수·`clusterScoreText`(이름은 `RiskTreemap`의 `escape`처럼 HTML을 막는다). 범례(차트 아래 HTML): 다섯 등급 색 견본과 이름, '칸 크기 = 소속 종목 수', '굵은 테두리 = 내 종목이 든 묶음'. 높이는 `28rem`.

- [ ] **Step 4: `ClusterDetail.vue`** — `.card`. 이름, 상위 묶음 이름, 중심 종목(`hub`, 대시보드 링크), '국내 n · 미국 n', `clusterScoreText(score, score_n)`, 보유면 `heldRiskText(held.riskShare)`. 소속 종목 목록(`memberRows`): 종목명 링크(`/stocks/:market/:symbol`, `shortName`), `ROLE_NAMES` 꼬리표, 보유면 `.chip` '보유'. 목록 아래 `membersNote(members.length, size)`(Task 2, `null`이면 쓰지 않는다). `others`가 있으면 '목록 밖 내 종목' 줄에 같은 링크로.

- [ ] **Step 5: 명세서 5.2에 행 추가** — `| /clusters | 종목 묶음(군집 탐색) | 2단 트리맵(칸 크기 = 종목 수, 색 = 소속 종목 위험 점수 중앙값 등급, 글자로도 등급), 보유 묶음은 굵은 테두리와 '내 종목 n'. 칸이나 고르기 상자로 고르면(주소 ?c=) 상세 카드에 중심 종목·시장별 수·소속 종목(상위 20)·목록 밖 내 종목·내 위험 기여. 아래 업종 가지 표. 로그인 없이 보이고 보유 강조는 로그인 사용자만 |`.

- [ ] **Step 6: 시험과 빌드** — `cd frontend && npm test && npm run build`. Expected: 모두 통과, 빌드 경고 없이 `ClusterView` 묶음이 따로 생긴다.

- [ ] **Step 7: 화면 확인** — 백엔드(`dc --profile service up -d`)와 `npm run dev`를 띄우고 브라우저 창에서:
  - 비로그인 `/clusters`: 트리맵·업종 가지 표·로그인 안내가 나온다. 칸을 누르면 주소가 `?c=g-…`로 바뀌고 상세 카드가 채워진다. 뒤로 가기는 이전 화면으로 간다.
  - `?c=g-99999`: 오류 없이 '묶음을 고르세요'.
  - 시험 계정으로 로그인(`manage.py seed_simulation_users`가 만드는 `@sim.test` 계정, 비밀번호는 환경 변수 `SIM_TEST_PASSWORD` — 채팅에 값을 쓰지 않는다. 없으면 가입 화면에서 새 계정을 만들고 주 화면에서 종목 두세 개를 저장한다): 보유 묶음 칸에 굵은 테두리와 '내 종목 n', 칩 줄이 나오고, 칩을 누르면 그 묶음이 골라진다.
  - 창 폭 375px: 상세 카드가 트리맵 아래로 내려가고 고르기 상자로 고를 수 있다.
  - 칸 글자 대비: 다섯 등급 색 칸 모두 글자가 읽힌다(`cellColors`가 4.5:1을 맞춘다).

- [ ] **Step 8: 커밋** — `feat(frontend): 군집 탐색 화면 추가`

---

## 끝난 뒤

- `self-review` → MR(`feat(frontend): 군집 탐색 화면 추가`, 대상 develop) → `notion-task-finish`(리뷰). CLAUDE.md의 푸시 옵션으로 대상을 지정한다.
