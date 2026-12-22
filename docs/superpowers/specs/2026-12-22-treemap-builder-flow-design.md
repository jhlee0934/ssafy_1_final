# 트리맵 초기 포트폴리오 빌더·탐색·진단 비교 구현 설계서

- 작성일: 2026-12-22
- 관련 문서: `docs/spec.md` (3.6 조정안, 4.3 API, 5.2~5.5 프론트엔드), `CLAUDE.md`
- 진행 방식: 단일 작업 내에서 **1단계 → 2단계 → 3단계**를 순차 구현·검증

---

## 1. 목적 · 범위 · 제약

### 목적
신규 사용자(또는 새 포트폴리오를 만드는 사용자)가 빈 포트폴리오 화면에서 겪는 진입 장벽(1:1:1 등분 빈 트리맵, 수량 빈칸 오류, 전/후 비교 부재)을 해소하고, 아래의 연속된 초기 구성 흐름을 완성한다.

1. 시드머니 입력 → 성향별 초기 비중 분배 → 트리맵 경계 드래그 커스텀
2. 주식 빈 칸 클릭 → 전체 화면 확장 + 우주 페이드인 전환 → 별/군집 다중 선택 장바구니(수량·남은 예산)
3. 채권 기본 추천 자동 탑재 + 주식 완전 자동 선택 / 부분 자동 채우기
4. 미배정 주식 빈 칸 유지 → 포트폴리오 진단하기 → 모핑 + 좌우 분할 비교 + 효과 요약
5. 큐레이션 3단 선택(기각 / 절충안 / 전체 적용) → 저장 시 미배정 금액 현금 귀속 후 관리 모드 전환

### 기존 기능 유지 범위
- 이미 보유 종목이 저장된 포트폴리오의 조회·편집(`HoldingsDrawer`, 트리맵 인라인 수량 수정, CSV 가져오기/내보내기, `PortfolioSwitcher`, `LeaveDialog`)은 그대로 동작한다.
- 빈 포트폴리오에서도 시드머니 흐름 대신 **`이미 가진 종목 직접 입력 / CSV 올리기`**로 즉시 우회할 수 있다.

### 지켜야 할 규칙 (프로젝트 제약)
- **`CLAUDE.md` 문구 규칙**: 매수·매도 신호나 '저평가·고평가·최적 추천' 판정 문구 금지. 자동 구성은 `"성향·분산 기준 자동 구성"`, 채권 기본 탑재는 `"기본 추천(변경 가능)"`, 진단 효과는 등급·비율·원화 금액 같은 사실로만 표기한다.
- **디자인·모션 테스트 (`frontend/src/style-rules.test.js` & 명세 5.5)**:
  - 이모지·장식 기호(`PICTO`) 금지 (`→`, `·`, `−`, `×`만 허용).
  - `.vue` 파일 내 hex 색상 직접 기재 금지 (`styles.css` 토큰만 사용), 보라색 금지.
  - `font-size`는 `var(--fs-sm|md|lg)` 또는 `inherit`만 사용.
  - `border-radius`는 원형(`50%`) 외 금지.
  - `box-shadow`는 떠 있는 팝오버·바에만 `var(--shadow-pop)` 허용(`SHADOW_OK` 등록 필요).
  - 신규 모션(빈 칸→우주 확장, 트리맵 좌우 분할)은 `style-rules.test.js` 예외 목록과 `docs/spec.md` 5.5에 함께 명시하고, `@media (prefers-reduced-motion: reduce)`에서 즉시 전환(단순 페이드)으로 폴백한다.
- **DB 스키마 무변경 원칙**: `Portfolio`, `Holding`, `User` 기존 모델을 그대로 유지한다.

---

## 2. 전체 상태 머신 및 데이터 아키텍처

### 상태 전이 흐름

```mermaid
stateDiagram-v2
    [*] --> EMPTY_ENTRY: 빈 포트폴리오 진입 / 새 포폴 만들기
    EMPTY_ENTRY --> SAVED_MANAGE: 직접 입력 / CSV 우회
    EMPTY_ENTRY --> BUILDER_ALLOC: 시드머니 입력 완료

    state "1단계: 예산 분배 & 채권 기본 탑재" as BUILDER_ALLOC
    BUILDER_ALLOC --> BUILDER_ALLOC: 경계 드래그로 비율 조정
    BUILDER_ALLOC --> WARP_TO_SPACE: 주식 빈 칸 클릭

    state "2단계: 우주 탐색 & 장바구니" as SPACE_PICKER
    WARP_TO_SPACE --> SPACE_PICKER: 확장 + 별/성운/군집 페이드인
    SPACE_PICKER --> SPACE_PICKER: 별·목록 다중 담기 / 수량 조절 / 자동·부분 채우기
    SPACE_PICKER --> BUILDER_FILLED: 포트폴리오에 담기 완료

    state "3단계: 진단 비교 & 절충안" as DIAGNOSE_SPLIT
    BUILDER_FILLED --> WARP_TO_SPACE: 남은 주식 빈 칸 다시 클릭
    BUILDER_FILLED --> DIAGNOSE_MORPH: 포트폴리오 진단하기 클릭
    DIAGNOSE_MORPH --> DIAGNOSE_SPLIT: 단일 트리맵 모핑 완료 → 좌우 분할
    DIAGNOSE_SPLIT --> DIAGNOSE_SPLIT: 기각 / 절충안(강도 슬라이더) / 전체 적용 전환
    DIAGNOSE_SPLIT --> SETTLE_AND_SAVE: 저장 클릭
    BUILDER_FILLED --> SETTLE_AND_SAVE: 진단 없이 바로 저장 클릭

    SETTLE_AND_SAVE --> SAVED_MANAGE: 미배정 주식 예산 → 원화 현금 합산 후 PUT /portfolio
```

### 신규 Pinia 스토어: `frontend/src/stores/builder.js`
기존 `stores/portfolio.js`의 저장·평가·조정안 상태와 충돌하지 않도록, 초기 구성 세션 전용 상태를 별도 스토어로 분리한다.

```js
// frontend/src/stores/builder.js 상태 구조
{
  active: false,                // 빌더 모드 활성 여부
  portfolioId: null,            // 대상 포트폴리오 ID (저장 전이면 null)
  seedKrw: 0,                   // 입력한 총 시드머니 (원)
  ratios: { stock: 55, bond: 30, cash: 15 }, // 정수 %, 합 100
  saveRatiosToProfile: false,   // 저장 시 User 기본 비율(PATCH /auth/me)에도 반영할지

  // 장바구니 (군집 이동 시에도 유지되는 전역 선택 목록)
  // { key, market, symbol, name, currency, is_etf, asset_class, price_krw, quantity, source: 'user'|'auto' }
  cart: [],
  // 기본 추천 채권 (자동 탑재 후 사용자가 변경·제거 가능)
  // { key, market, symbol, name, currency, is_etf, asset_class, price_krw, quantity, isDefault: true }
  starterBonds: [],

  // 우주 전환 & 트리 캐시
  treeCache: null,              // GET /api/clusters/tree 선행 캐시
  warpRect: null,               // { left, top, width, height } 클릭한 빈 칸 좌표
  warping: false,

  // 3단계 진단 비교 상태
  comparePhase: 'idle',         // 'idle' | 'loading' | 'morphing' | 'split'
  baseProposal: null,           // 알고리즘 전체 조정안 (POST /portfolio/proposal)
  compromiseProposal: null,     // 내 종목 유지 절충안 (preserve_holdings=true)
  choice: 'compromise',         // 'reject' | 'compromise' | 'full'
  blendAlpha: 0.5,              // 절충안 강도 슬라이더 (0.0 ~ 1.0)
  blendedRows: null,            // 슬라이더 보간 결과 행 목록
  blendedResult: null,          // 슬라이더 보간 평가 결과 (POST /portfolio/evaluate)
}
```

### 핵심 예산 불변식 (Budget Invariants)
- `stockBudgetKrw = Math.round(seedKrw * ratios.stock / 100)`
- `bondBudgetKrw = Math.round(seedKrw * ratios.bond / 100)`
- `cashBudgetKrw = seedKrw - stockBudgetKrw - bondBudgetKrw`
- `allocatedStockKrw = Σ(cart[i].price_krw × cart[i].quantity)`
- `unallocatedStockKrw = Math.max(0, stockBudgetKrw - allocatedStockKrw)`
- `allocatedBondKrw = Σ(starterBonds[i].price_krw × starterBonds[i].quantity)`
- `bondRoundingKrw = Math.max(0, bondBudgetKrw - allocatedBondKrw)`
- **진단 API 전송 시 원화 현금**: `cashBudgetKrw + unallocatedStockKrw + bondRoundingKrw` (총액이 항상 `seedKrw`와 일치)
- **최종 저장 시 원화 현금**: 위와 동일. 미배정 주식 예산과 채권 정수 주 자투리가 원화 현금(`cash:KRW`)에 합산되어 `PUT /api/portfolio`로 저장된다.

---

## 3. 백엔드 API 변경 및 성능 최적화

기존 API 계약은 100% 하위 호환을 유지하며, 아래 3가지만 최소 범위로 확장한다.

### 3.1 경량 시세 조회 API 추가 (`POST /api/instruments/quotes`)
- **위치**: `backend/market/views.py`, `backend/config/urls.py`
- **목적**: 장바구니에 종목을 담거나 채권 기본 추천(`114260`, `AGG`)을 초기화할 때, 주간수익률·공분산 계산 없이 최신 원화 환산가만 100ms 이내에 반환한다.
- **요청**:
  ```json
  { "items": [{ "market": "kr", "symbol": "114260" }, { "market": "us", "symbol": "MSFT" }] }
  ```
- **응답**:
  ```json
  {
    "as_of": { "kr": "2026-12-18", "us": "2026-12-18" },
    "usdkrw": 1448.5,
    "items": [
      {
        "market": "us", "symbol": "MSFT", "name": "Microsoft Corporation",
        "currency": "USD", "is_etf": false, "asset_class": "equity",
        "price": 421.37, "price_krw": 610357
      }
    ]
  }
  ```

### 3.2 군집 트리 멤버에 `price_krw` 포함 (`backend/market/tree.py`)
- `_build()`에서 이미 `PriceDaily` 최신 종가를 조회한다(`_changes`). 여기에 환율(`FxDaily` 최신값) 1건만 추가해 `members` 각 항목에 `price_krw`를 실어 둔다(10분 캐시 공유).
- 결과: 우주 지도에서 대표 종목 20개를 담을 때는 **추가 네트워크 요청 0회**로 즉시 장바구니 예산 계산이 가능하다. (대표 종목 외 검색 종목만 `POST /api/instruments/quotes`로 폴백)

### 3.3 `POST /api/portfolio/proposal` 확장 및 속도 최적화 (`backend/risk/`)
- **Serializer 확장 (`backend/risk/serializers.py`)**:
  - `base_allocation` (optional, `AllocationSerializer`): 빌더에서 드래그로 설정한 `{ stock, bond, cash }` 정수 비율을 계정 설정을 덮어쓰지 않고 해당 계산에만 적용.
  - `preserve_holdings` (optional, `BooleanField(default=False)`): 절충안(내 종목 유지형) 계산 플래그.
- **`preserve_holdings=True` 동작 규칙 (`backend/risk/views.py`, `backend/risk/proposal.py`)**:
  1. `fill_mode`를 자동으로 `"core"` 강제(신규 개별주 카드 미투입, 지수 ETF·채권·현금만 보정).
  2. `trim()` 및 `concentrate()`에서 사용자가 직접 담은 기존 주식의 감축량을 **원래 감축 폭의 50% 상한**으로 제한하고, 최소 1주 미만으로 전량 축출하지 않는다(단, 명시적 `excluded` 위험 종목은 예외).
- **응답 속도 개선 (`~15s → < 2s` 목표, `backend/risk/candidates.py`, `backend/risk/views.py`)**:
  - `ranked_candidates()`가 호출마다 `curation_candidates()` + 전체 `RiskScore` / `Recommend` 쿼리를 재실행하는 구간을 `(as_of, profile_key)` 기준 Django cache(10분)로 분리 캐싱한다.
  - `_Candidates.get()`의 24개 후보 주간수익률(`_weekly_returns`)은 이미 `wret:` 캐시를 쓰므로, 서버 기동/첫 호출 이후 캐시 히트 시 `proposal`이 1~2초 이내에 완료된다.

---

## 4. 단계별 순차 구현 설계

---

### 1단계: 시드머니 · 성향 분배 · 경계 드래그 · 미배정 빈 칸 · 저장 시 현금 귀속

#### 목표
빈 포트폴리오에 진입하면 시드머니를 입력하고 성향 기준 비율로 나뉜 트리맵을 즉시 받아, 경계 드래그로 비중을 커스텀하고, 채권 기본 추천과 주식 빈 칸을 눈으로 확인한 뒤, 저장 시 미배정 금액이 현금으로 귀속되는 기반을 완성한다.

#### 수정 / 신규 파일
| 구분 | 파일 | 역할 |
|---|---|---|
| 신규 | `frontend/src/stores/builder.js` | 빌더 세션 상태, 예산 계산 getters, 채권 기본 탑재, 현금 귀속 정산 |
| 신규 | `frontend/src/stores/builder.test.js` | 예산 분배·드래그 클램핑·채권 자투리·현금 귀속 단위 테스트 |
| 신규 | `frontend/src/components/portfolio/SeedSetupBar.vue` | 시드머니 입력 + 빠른 금액 프리셋(`500만/1,000만/3,000만/5,000만`) + 직접 입력/CSV 우회 링크 |
| 수정 | `frontend/src/portfolio.js` | `assetSlice()`에 `budget` 옵션 추가(성향 비율 분배 + `slot:stock-empty` 가상 빈 칸 + 경계 좌표 반환) |
| 수정 | `frontend/src/portfolio.test.js` | `assetSlice` 예산 모드·빈 칸 생성 단위 테스트 추가 |
| 수정 | `frontend/src/components/portfolio/HoldingsTreemap.vue` | 경계 드래그 핸들(가로/세로·키보드 지원), 주식 빈 칸 점선 스타일·클릭 emit, 채권 `기본 추천` 배지, 좁은 칸 헤더 클리핑 수정 |
| 수정 | `frontend/src/views/PortfolioView.vue` | 빈 포트폴리오 시 `SeedSetupBar` ↔ 빌더 트리맵 연결, 저장 시 미배정 현금 귀속 안내·정산 |
| 수정 | `frontend/src/components/portfolio/PortfolioSwitcher.vue` | 새 포트폴리오 생성 후 자동으로 빌더 시작 상태 진입 |
| 수정 | `backend/market/views.py`, `backend/config/urls.py` | `POST /api/instruments/quotes` 추가 (채권 기본 ETF `114260` 원화가 조회용) |

#### 핵심 구현 디테일
1. **빈 트리맵 성향 비율 반영**:
   - 현재 `assetSlice()`의 `now = slice((g) => (total > 0 ? sums[g] : 1))`([portfolio.js](file:///c:/Users/SSAFY/Downloads/final_kangjihwan_leejeonghun/frontend/src/portfolio.js#L369))를 확장해, `budget` 옵션(`{ totalKrw, ratios, unallocatedStockKrw }`)이 있으면 `ratios`대로 3영역(`주식 · 채권 · 현금`)을 나눈다.
   - 빌더가 꺼진 일반 빈 상태에서도 `target`(성향 비율)이 있으면 1:1:1 대신 성향 비율대로 표시한다.
2. **채권 기본 추천 자동 탑재**:
   - 시드머니 입력 확정 시 `POST /api/instruments/quotes`로 `kr:114260`(KODEX 국고채3년) 단가를 조회해 `qty = Math.floor(bondBudgetKrw / price_krw)`로 `starterBonds`에 자동 채운다.
   - `bondBudgetKrw < price_krw`이면 채권 0주(전액 자투리 → 현금 귀속)로 안전 처리.
   - 드래그로 채권 비중을 바꾸면 `starterBonds`의 수량도 `Math.floor(newBondBudget / price_krw)`로 실시간 재계산된다(단, 사용자가 수동으로 다른 채권을 고른 경우엔 유지).
3. **경계 드래그 인터랙션**:
   - `주식|채권` 경계와 `채권|현금` 경계에 12px(모바일 24px) 히트 영역의 드래그 핸들을 배치한다.
   - `pointerdown` 시 `setPointerCapture`, `pointermove` 시 `dx / width`(세로 모드 `dy / height`)를 정수 `%`로 변환(기본 1% 스냅, Shift 누르면 5% 스냅).
   - **하한 클램핑**: 이미 주식을 담은 상태에서 `주식|채권` 경계를 왼쪽으로 끌면 `minStockPct = Math.ceil(allocatedStockKrw / seedKrw * 100)` 이하로는 줄지 않게 막고, 경계 툴팁에 `"담긴 주식 금액 이하로는 줄일 수 없습니다"`를 표시한다.
   - 키보드 접근성: 각 핸들에 `role="slider"`, `aria-valuenow`, `ArrowLeft/Right`(`Up/Down`) ±1% 조작을 제공한다.
4. **주식 빈 칸(`slot:stock-empty`)**:
   - `unallocatedStockKrw > 0`이면 주식 프레임 안에 점선 테두리의 빈 칸을 배치한다.
   - 칸 중앙에 `주식 채우기 · 남은 {formatKrwKo(unallocatedStockKrw)}` 라벨과 `탐색하기` 안내를 두고, 클릭 시 `@explore-stocks="onExploreStocks($event)"`로 빈 칸의 `DOMRect`를 전달한다(1단계에서는 `/stocks`로 이동하고, 2단계에서 확장 전환 오버레이를 연결한다).
5. **저장 시 미배정 금액 현금 귀속**:
   - 저장 버튼 클릭 시 `unallocatedStockKrw > 0`이면 저장 확인 바(또는 인라인 안내)에 `"주식을 담지 않은 {X}원이 원화 현금에 합쳐져 총 {Y}원으로 저장됩니다"`를 표시한다.
   - 확정 시 `builder.settleToPortfolio(portfolioStore)`가 `starterBonds` + `cart` + 합산된 `cash:KRW`를 `portfolioStore.rows`에 반영하고 `portfolioStore.save()`를 실행한다. `saveRatiosToProfile`이 켜져 있으면 `auth.update({ allocation: builder.ratios })`도 함께 호출한다.

#### 1단계 완료 기준
- `npm test` 통과 (`portfolio.test.js`, `builder.test.js`, `style-rules.test.js`).
- 브라우저 확인: 신규 가입(`중립형`) → `1,000만 원` 입력 → `주식 55% / 채권 30%(기본 추천 자동 탑재) / 현금 15%` 분할 → 경계 드래그 시 실시간 비율·금액·채권 수량 변화 → 저장 시 미배정 550만 원이 현금에 합산(총 700만 원)되어 DB에 저장되고 새로고침해도 유지됨.

---

### 2단계: 빈 칸 확장 우주 전환 · 전역 장바구니 · 자동/부분 채우기

#### 목표
주식 빈 칸을 누르면 그 사각형이 전체 화면으로 확장되며 별·성운·군집이 페이드인되는 우주 전환을 구현하고, 여러 군집을 넘나들며 종목을 담아 수량·남은 예산을 실시간 관리하며, 완전 자동 선택과 부분 자동 채우기까지 지원한다.

#### 수정 / 신규 파일
| 구분 | 파일 | 역할 |
|---|---|---|
| 수정 | `backend/market/tree.py` | `members` 각 항목에 최신 `price_krw` 포함 |
| 수정 | `backend/risk/candidates.py`, `backend/risk/views.py` | 후보군 캐싱(속도 개선) + `base_allocation` 파라미터 지원 |
| 신규 | `frontend/src/components/SpaceWarpOverlay.vue` | 빈 칸 `DOMRect` → 전체 화면 확장 + 성운/별 페이드인 전환 포털 |
| 신규 | `frontend/src/components/stocks/BuilderCartBar.vue` | 상시 고정 장바구니(예산 게이지, 수량 stepper, 균등 배분, 자동/부분 채우기, 완료 CTA) |
| 수정 | `frontend/src/App.vue` | `<SpaceWarpOverlay />` 전역 마운트 (라우트 전환 중 언마운트 방지) |
| 수정 | `frontend/src/views/PortfolioView.vue` | 마운트 시 `/clusters/tree` 선행 캐싱, 빈 칸 클릭 → `builder.startWarp(rect)` 후 `/stocks?mode=builder` 이동 |
| 수정 | `frontend/src/views/StocksView.vue` | `builder.treeCache` 즉시 소비, `mode=builder` 시 진입 페이드인/미세 줌인 + `BuilderCartBar` 배치 + inset 자동 반영 |
| 수정 | `frontend/src/components/clusters/ClusterZoomMap.vue` | `pickedKeys` prop으로 장바구니 담긴 별 강조 링 표시, `entryZoom` 초기 페이드인 줌 애니메이션 |
| 수정 | `frontend/src/components/clusters/ClusterDetail.vue` | `mode=builder` 시 로컬 `picked` 대신 `builder.cart`와 양방향 바인딩(군집 변경해도 유지), 하단 CTA 제거(고정 `BuilderCartBar`로 통합) |
| 수정 | `frontend/src/components/stocks/StockPaneDetail.vue` | `mode=builder` 시 상단에 `[장바구니에 담기 / 담김(해제)]` 토글 버튼 배치 |
| 수정 | `frontend/src/style-rules.test.js`, `docs/spec.md` | `SpaceWarpOverlay.vue` 및 `BuilderCartBar.vue`의 허용 예외(블러/그림자/전환 모션) 등록 |

#### 핵심 구현 디테일
1. **빈 칸 확장 → 우주 페이드인 전환 (`SpaceWarpOverlay.vue`)**:
   - `PortfolioView` 진입 시 백그라운드에서 `builder.prefetchTree()`를 실행해 `/api/clusters/tree`를 메모리에 보관한다.
   - 빈 칸 클릭 시:
     1. `t = 0ms`: 클릭한 `<rect>`의 뷰포트 좌표 `rect`에 맞춰 `SpaceWarpOverlay`를 `position: fixed`로 띄움(배경 `var(--surface)`, 점선 테두리 페이드아웃).
     2. `t = 16ms ~ 420ms`: `clip-path: inset(top right bottom left)`을 `inset(0 0 0 0)`으로 보간하며 전체 화면으로 확장. 동시에 오버레이 내부의 별 레이어가 `opacity: 0 → 1`(250ms)로 나타남.
     3. `t = 320ms`: `router.push({ path: '/stocks', query: { mode: 'builder' } })` 실행. `StocksView`는 이미 캐시된 `builder.treeCache`로 로딩 지연 없이 즉시 마운트.
     4. `t = 420ms ~ 720ms`: `SpaceWarpOverlay`가 `opacity: 1 → 0`으로 걷히면서, 아래의 `ClusterZoomMap`이 `k = fitK * 0.92 → fitK`로 300ms 부드럽게 다가오며 군집 원들이 페이드인된다.
   - `prefers-reduced-motion: reduce`에서는 확장/줌 없이 즉시 라우트 전환 + 150ms 크로스페이드.
2. **전역 장바구니 & 예산 관리 (`BuilderCartBar.vue`)**:
   - 데스크톱: 화면 하단 좌측(지도 위, `StockPaneList` 왼쪽) 또는 사이드바 하단에 **항상 보이는 고정 바**로 배치(기존 20개 리스트 아래로 숨던 문제 해결).
   - 표시 정보: `주식 예산 {stockBudget} · 담은 금액 {allocated} · 남은 예산 {unallocated}` + 진행 막대.
   - 종목별 컨트롤: `- [수량] +`, 1주 원화가, 소계, `×` 제거.
   - 예산 초과 가드: `+` 클릭으로 `allocatedStockKrw > stockBudgetKrw`가 되려 할 때, 버튼을 막는 대신 *"주식 예산을 {N}원 초과합니다 (현금에서 충당)"* 경고 또는 *"주식 예산에 맞추기"* 원클릭 보정을 제공해 고가 미국주 1주 담기 실패를 방지한다.
   - **`균등 배분` 버튼**: 현재 장바구니에 담긴 `k`개 종목에 `Math.floor((stockBudgetKrw / k) / price_krw)`로 정수 주를 일괄 배분하고 남은 자투리는 비싼 종목부터 가능한 1주씩 채운다.
3. **완전 자동 선택 & 부분 자동 채우기**:
   - 장바구니가 비어 있으면 버튼 문구: **`성향·분산 기준 자동 구성`**
   - 장바구니에 1개 이상 담겨 있고 `unallocatedStockKrw > 0`이면 버튼 문구: **`나머지 {금액} 자동 채우기`**
   - 동작:
     1. `[...cartHoldings, ...starterBondHoldings, { cash_currency: 'KRW', quantity: cashBudgetKrw + unallocatedStockKrw + bondRoundingKrw }]` + `base_allocation: builder.ratios`로 `POST /api/portfolio/proposal` 호출.
     2. 응답 `assets` 중 `group === 'stock'`이고 `quantity_after > 0`인 신규 종목(분산 카드 + 지수 ETF)을 `source: 'auto'` 태그와 함께 `builder.cart`에 병합한다.
     3. 기존 사용자가 직접 담은 종목은 수량을 건드리지 않고(부분 자동 채우기), 새로 채워진 항목에만 `"자동 구성"` 배지를 달아 원하면 즉시 빼거나 수량을 바꿀 수 있게 한다.
     4. 호출 중에는 버튼과 바에 단계별 상태 문구(`군집 분산 후보 분석 중 → 비중 계산 중`)를 표시한다.
4. **트리맵 복귀 (`포트폴리오에 담기`)**:
   - `builder.cart`를 `portfolioStore.rows`에 동기화하고 `/portfolio`로 복귀.
   - 담은 종목들은 주식 프레임 안에 위험 등급 색 칸으로 채워지고, `unallocatedStockKrw > 0`이면 나머지 자리에 점선 빈 칸이 그대로 남아 추가 탐색 또는 진단하기로 이어진다.

#### 2단계 완료 기준
- 백엔드 테스트: `market/test_tree.py` (`price_krw` 포함 확인), `risk/tests/test_proposal_api.py` (`base_allocation` 및 캐시 동작 확인).
- 브라우저 확인: 빈 칸 클릭 시 로딩 공백 없이 확장 → 우주 페이드인 → 군집 A에서 1개 + 군집 B에서 1개 선택 유지 → 수량/남은 예산 실시간 갱신 → `나머지 자동 채우기` 동작 → 복귀 후 트리맵에 담긴 종목 + 남은 빈 칸 표시.

---

### 3단계: 진단 모핑 → 좌우 분할 비교 → 효과 요약 → 절충안(3단 선택 + 강도 슬라이더)

#### 목표
포트폴리오 진단하기를 누르면 기존 트리맵이 조정안으로 모핑된 뒤 좌(원래) / 우(조정)로 나뉘어 비교되고, 핵심 변동성/손실 효과를 즉시 확인하며, 기각·절충안·전체 적용 중 선택해 저장 완료하는 흐름을 구현한다.

#### 수정 / 신규 파일
| 구분 | 파일 | 역할 |
|---|---|---|
| 수정 | `backend/risk/serializers.py`, `backend/risk/views.py`, `backend/risk/proposal.py` | `preserve_holdings` 옵션 추가 (내 종목 유지 절충안 계산) |
| 수정 | `backend/risk/tests/test_proposal.py`, `backend/risk/tests/test_proposal_api.py` | `preserve_holdings=True` 단위·API 테스트 추가 |
| 신규 | `frontend/src/components/portfolio/TreemapCompareStage.vue` | 모핑 → 좌우 분할(모바일 상하/토글) 오케스트레이션 + 좌우 호버 동기화 |
| 신규 | `frontend/src/components/portfolio/DiagnosisDecisionBar.vue` | 3단 선택 카드(`내 구성 유지` / `절충안 · 내 종목 유지` + 강도 슬라이더 / `조정안 전체 적용`) + 핵심 효과 3지표 요약 + 최종 저장 버튼 |
| 수정 | `frontend/src/components/portfolio/HoldingsTreemap.vue` | `embedded`·`overrideResult`·`highlightKey` props 추가(비교 무대에서 두 인스턴스 독립 렌더 및 호버 동기화), 좁은 프레임 텍스트 잘림 수정 |
| 수정 | `frontend/src/portfolio.js` | `blendProposalRows(beforeRows, afterAssets, alpha, seedKrw)` 순수 함수 추가(강도 `α` 정수 주 보간 + 원화 현금 흡수) |
| 수정 | `frontend/src/portfolio.test.js` | `blendProposalRows` 경계값 테스트(`α=0`, `0.5`, `1.0`, 총액 보존, 고가주 반올림) |
| 수정 | `frontend/src/views/PortfolioView.vue` | 빌더 모드에서 `포트폴리오 진단하기` CTA → `TreemapCompareStage` + `DiagnosisDecisionBar` 연결, 비교 모드 시 컨테이너 폭 확장 |
| 수정 | `frontend/src/style-rules.test.js`, `docs/spec.md` | `TreemapCompareStage.vue`의 분할 레이아웃 전환 모션 예외 등록 |

#### 핵심 구현 디테일
1. **진단 API 병렬 호출 & 절충안 생성**:
   - `포트폴리오 진단하기` 클릭 시 2건의 요청을 병렬 실행한다(`Promise.all`):
     - **전체 조정안**: `POST /api/portfolio/proposal` (`fill_mode: 'auto'`, `base_allocation: builder.ratios`)
     - **절충안(내 종목 유지형)**: `POST /api/portfolio/proposal` (`preserve_holdings: true`, `fill_mode: 'core'`, `base_allocation: builder.ratios`)
   - 2단계에서 후보 캐싱이 적용되어 두 요청이 동시에 1~2초 내 완료된다.
2. **2단계 코레오그래피 (모핑 → 좌우 분할)**:
   - `comparePhase = 'loading'`: 트리맵 위 반투명 진행 바(`위험 구조 진단 및 조정안 계산 중…`).
   - `comparePhase = 'morphing'` (0 ~ 650ms): 단일 트리맵의 `overrideResult`를 `before` → `after`(처음 선택된 절충안)로 교체해 기존 `.animate` 트랜지션으로 칸 크기·위치가 미끄러지듯 변형되는 모습을 보여 준다.
   - `comparePhase = 'split'` (650ms 이후): 컨테이너가 확장되며 단일 트리맵 자리에 좌(`내 구성`) / 우(`선택된 안: 조정안 또는 절충안`) 두 트리맵이 중앙에서 좌우로 갈라지며 나란히 배치된다.
   - **반응형**: `≤ 768px` 모바일에서는 좌우 분할 대신 상단에 `[내 구성 | 조정안]` 세그먼트 토글 또는 상하 스택으로 전환한다.
   - **호버 동기화**: 왼쪽 트리맵의 특정 종목에 마우스를 올리면 `highlightKey`로 오른쪽 동일 종목에 테두리 강조 + 변화 요약(`10주 → 8주 · −122만 원`)을 함께 표시한다.
3. **핵심 효과 요약 (접힘 없이 상시 노출)**:
   - 분할 트리맵 바로 아래에 `Before → 선택된 안` 비교 지표 3개를 카드로 즉시 보여 준다:
     - **예상 변동성(연)**: `before.sigma_p → active.sigma_p (Δ%p)`
     - **월간 예상 최대 손실**: `before.monthly_loss_krw → active.monthly_loss_krw (Δ원)`
     - **가장 큰 위험 기여**: `before.max_risk_share → active.max_risk_share (Δ%p)`
   - 기존 `ProposalPanel`의 상세 영수증(`덜기 / 채우기`)과 `왜 이렇게 제안했나요?`는 그 아래 접힌 `<details>`로 유지한다.
4. **3단 큐레이션 선택 & 절충안 강도 슬라이더 (`DiagnosisDecisionBar.vue`)**:
   - **카드 1 · `내 구성 유지 (기각)`**: 오른쪽 트리맵을 원래 구성(미배정 현금 귀속 예고)으로 표시. 변동성 변화 `0.0%p`.
   - **카드 2 · `절충안 · 내 종목 유지` (기본 추천 강조)**:
     - 내가 고른 종목은 유지하고 신규 개별주 없이 지수 ETF·채권·현금으로만 보정된 `compromiseProposal` 표시.
     - 카드 내부에 **`조정 강도` 슬라이더 (`0% ~ 100%`, 25% 눈금, 기본 50%)** 제공:
       - `blendProposalRows(beforeRows, compromiseProposal.assets, alpha, seedKrw)`로 각 자산 수량을 선형 보간 후 정수 주 반올림, 총액 차액은 `cash:KRW`로 흡수.
       - 200ms 디바운스로 `POST /api/portfolio/evaluate` 호출 → 오른쪽 트리맵과 하단 3대 지표가 실시간으로 갱신된다.
   - **카드 3 · `조정안 전체 적용`**: `baseProposal` 100% 반영.
   - **최종 저장 버튼 (`이 구성으로 저장하기`)**:
     - `choice === 'reject'` → `from_proposal: false`, 미배정 주식 예산 → `cash:KRW` 합산 저장.
     - `choice === 'compromise'` → 슬라이더/절충안 수량 적용, 잔액 `cash:KRW` 합산 저장 (`from_proposal: true` 여부: `alpha > 0`이면 `true`).
     - `choice === 'full'` → `baseProposal` 수량 적용, 0주 행 제거 후 `from_proposal: true` 저장.
     - 저장 완료 시 `builder.reset()` 후 기존 `PortfolioView` 관리 화면으로 자연스럽게 전환된다.
5. **좁은 트리맵 프레임 텍스트 잘림 수정 (`HoldingsTreemap.vue`)**:
   - 현재 9.7% `현금` 프레임에서 제목·비중이 잘리는 문제를 `f.w < 72`일 때 `thin`과 동일한 축약 세로/아이콘 표시 + 호버 툴팁 전체 표기로 해결한다(좌우 분할 시 폭이 절반이 되어도 깨지지 않도록).

#### 3단계 완료 기준
- 백엔드 테스트: `preserve_holdings=True` 시 기존 주식 전량 매도 금지 및 `fill_mode='core'` 강제 검증.
- 프론트엔드 테스트: `blendProposalRows` 단위 테스트 + `style-rules.test.js` 전체 통과.
- 브라우저 E2E 검증 (데스크톱 1280px + 모바일 390px):
  1. 가입 → 시드 1,000만 입력 → 드래그로 60/25/15 조정
  2. 주식 빈 칸 클릭 → 확장·우주 페이드인 → 2개 군집에서 3종목 담기(일부만 담고 빈 칸 남김)
  3. 복귀 후 `포트폴리오 진단하기` → 모핑 → 좌우 분할 비교 → 3대 지표 확인
  4. `절충안` 선택 + 강도 슬라이더 조작 시 오른쪽 트리맵·변동성 실시간 갱신 확인
  5. `이 구성으로 저장하기` → 미배정 잔액 현금 합산 확인 → 새로고침 후 정상 유지 및 관리 모드 전환 확인

---

## 5. 작업 순서 체크리스트 (단일 세션 순차 실행용)

1. **[1단계 백엔드]** `POST /api/instruments/quotes` 구현 + 테스트
2. **[1단계 프론트]** `stores/builder.js` + `assetSlice` 예산 모드 + `SeedSetupBar.vue` + `HoldingsTreemap.vue` 경계 드래그·빈 칸·좁은 칸 수정 + `PortfolioView.vue` 저장 정산 + 단위 테스트
3. **[1단계 검증]** `npm test` + 브라우저 확인
4. **[2단계 백엔드]** `tree.py` `price_krw` 포함 + `candidates.py` 캐싱 + `ProposalSerializer` `base_allocation` 추가 + 테스트
5. **[2단계 프론트]** `SpaceWarpOverlay.vue` + `BuilderCartBar.vue` + `StocksView`/`ClusterZoomMap`/`ClusterDetail`/`StockPaneDetail` 빌더 연동 + 자동/부분 채우기 + `style-rules.test.js` 갱신
6. **[2단계 검증]** `npm test` + 브라우저 확인
7. **[3단계 백엔드]** `preserve_holdings` 절충안 로직 + 테스트
8. **[3단계 프론트]** `blendProposalRows` + `TreemapCompareStage.vue`(모핑→좌우 분할·호버 동기화) + `DiagnosisDecisionBar.vue`(3단 선택·강도 슬라이더·3대 지표) + `PortfolioView.vue` 통합 + `style-rules.test.js`·`docs/spec.md` 갱신
9. **[3단계 최종 검증]** 백엔드 전체 테스트 + 프론트엔드 전체 테스트 + 데스크톱/모바일 브라우저 E2E 시뮬레이션
