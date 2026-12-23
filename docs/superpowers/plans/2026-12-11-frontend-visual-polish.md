# 프론트 화면 다듬기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `frontend/src` 화면 전체를 장식 없이 여백·선·글자 위계로 구조를 만든 실무 금융 서비스 모양으로 다듬는다. 기능·API 호출·계산 로직은 그대로 둔다.

**Architecture:** 먼저 금지 항목을 기계로 잡는 규칙 테스트(`style-rules.test.js`)와 공통 토큰·클래스를 만들고, 화면을 하나씩 고치며 그 화면의 파일을 테스트의 `PENDING`(아직 안 고친 파일)에서 뺀다. 마지막 작업이 `PENDING`과 옛 글자 크기 별칭을 지우면 규칙이 `src/` 전체에 걸린다.

**Tech Stack:** Vue 3(`<script setup>`), Vite, ECharts(`vue-echarts`), `node --test`. 새 의존성 없음(결정 D4).

**Spec:** 사용자 요청(2026-12-11 세션, 아래 'Global Constraints'에 옮김)과 `docs/spec.md` 5장. 화면 모양이 바뀐 곳은 5.2~5.5를 함께 고친다.

## Global Constraints

- 스타일은 `src/styles.css`의 토큰과 공통 클래스만 쓴다. 화면별 scoped CSS에는 그 화면에만 있는 배치만 둔다. 새 토큰은 최소로 더하고 명세서 5.5를 함께 고친다.
- 사용자에게 보이는 새 문장(빈 상태, 오류, 불러오는 중)은 `src/copy.js`에 둔다. 짧은 제목·버튼 이름은 지금처럼 템플릿에 둔다. `BANNED_WORDS` 테스트를 통과해야 한다.
- 매수·매도 신호나 저평가·고평가 판정을 내지 않는다. 위험은 등급, 비율, 원화 금액으로만 보여 준다.
- 등급 색(`--grade-1~5`)은 항상 등급 이름 글자와 함께 쓴다. 등급 색을 오류·주의 같은 상태 색으로 쓰지 않는다.
- 쓰지 않는 것: 그라데이션, `backdrop-filter`·blur·반투명 흰 판, 이모지와 장식 기호(✓ ✨ 🚀 ⚠️ ▲ ▼ ✕ ⓘ ─ 등), 보라·남보라 색, 떠 있지 않은 요소의 그림자, 같은 크기 3열 카드 격자, 가운데 정렬 히어로, 아이콘+제목+설명 반복, hover 때 움직이는 애니메이션.
- 전환은 150ms 안팎으로 색과 투명도만 바꾼다.
- 구조는 여백 → 1px 선(`--border`) → 배경 단차(`--background`/`--surface`) → 카드 순으로 나눈다. 카드는 따로 조작하는 단위(조정안, 추천 카드, 보유 종목 편집, 묶음 지도)에만 쓴다.
- 글자 크기는 `--fs-sm` 0.8125rem, `--fs-md` 0.9375rem, `--fs-lg` 1.75rem 세 단계뿐이다. 굵기는 400/600. `--fs-lg`는 한 화면에 한 번: 주인공 숫자가 있는 화면은 그 숫자, 없는 화면은 `h1`.
- 숫자는 tabular-nums, 표에서 오른쪽 정렬. 단위(원, %, %p, 주, 배, 점, 개)는 `--fs-sm` muted. 1억 원 이상 금액은 주인공·요약·문장에서 "1억 2,346만 원"으로 쓴다. 표는 쉼표 원 단위를 유지한다(결정 D7).
- 등락은 부호 `+`/`−`(U+2212)로 구분하고 색은 하나만 쓴다.
- 설명은 한 문장에 한 가지만 담고 무엇이 기준인지 적는다(예: "최근 60거래일 기준"). 화면을 고칠 때 그 화면의 설명 문장을 이 기준으로 함께 본다.
- 제목은 명사형으로 짧게, 버튼은 동사로 짧게, 합니다체, 느낌표 없음. 쓰지 않는 말: 혁신, 스마트, 똑똑한, 손쉽게, 한눈에, 지금 바로, 놓치지 마세요, AI가 분석한.
- 기본은 왼쪽 정렬. 가운데 정렬은 로그인·가입 폼만. 주 정보 2/3, 보조 정보 1/3(`.split`). 내용 최대 너비 72rem(지금 값 유지).
- 표·목록 행 높이 36~44px, 행 구분은 선 하나, 얼룩무늬 없음.
- 불러오는 중은 레이아웃을 유지하는 자리 표시(`.skeleton`), 빈 상태는 이유와 다음 행동 한 줄, 서버 오류는 `form-error` 한 줄.
- 기능, API 호출, 계산 로직은 바꾸지 않는다. 바꿔야 할 것 같으면 멈추고 묻는다.
- 가짜 값(홍길동, example.com, "테스트 1")을 쓰지 않는다. 로컬 서비스 DB의 실제 종목·포트폴리오로 확인한다.

## 점검 결과 (고치기 전, 2026-12-11 develop `318201a`)

경로는 `frontend/src/` 기준. 형식: `파일:줄 — 문제 — 고칠 방향`.

**공통**
- `styles.css:28-34` — 글자 크기 6단계(xs·sm·md·card·page·figure)와 화면마다 0.7~2rem 임의 값 → 3단계 `--fs-sm/md/lg`. 옛 이름은 Task 2에서 별칭으로 두고 Task 8에서 지운다.
- `styles.css:42` — 회색 바탕 위에 모든 덩어리를 흰 카드로 띄움 → 바탕 `--surface`, 단차(`--background`)는 1/3 보조 열과 안내 띠에만.
- `styles.css:17-21` — 오류·주의 글자색이 `--grade-5`/`--grade-4`(등급 이름 없는 등급 색) → `--danger` 토큰 하나 추가, 주의는 `--text` 600 + `--warn-bg` 단차.
- `styles.css:83-88` — "화면의 모든 덩어리는 .card" → `.section`(여백·선)을 기본으로, `.card`는 조작 단위만. `.split`, `.hero`, `.skeleton`, `.empty`, `.unit` 추가.
- `styles.css:61,73-75,92-94` — 0.9rem·0.8rem 임의 크기, 표 행 높이 미정 → 토큰, 행 40px 기준 padding.
- `components/AppLayout.vue:77` — 활성 메뉴 밑줄을 `box-shadow`로 그림 → `border-bottom` 2px.
- `components/AppLayout.vue:79` — 읽지 않은 개수 배지가 `--grade-5` → `--accent`.
- `components/AppLayout.vue:80,85` — 0.7rem·0.8rem → `--fs-sm`.
- `components/SearchBox.vue:108` — 그림자 값을 직접 씀 → `var(--shadow-pop)`. `:112-115` 임의 크기 → 토큰.
- `components/AlertToasts.vue:37,47` — 토스트가 아래에서 떠오름(`translateY`) → 투명도만 150ms. `:23` `×` 글자 → lucide `X`.
- `components/Term.vue:25-26` — 떠 있는 툴팁에 `#fff`·0.8rem 직접, 그림자 없음 → `--surface`, `--fs-sm`, `--shadow-pop`.
- `components/Disclaimer.vue:10` — 0.75rem → `--fs-sm`.
- `copy.js:165` — 등락을 ▲▼로 씀 → `+`/`−` 부호(`formatDiff`).
- `copy.js:272,419` — 주석 구분선 `─` → 일반 주석. `rationale.js:2` 주석의 ○△ → "OO·XX".
- `copy.js:456` — 기능 제목 "놓치지 않게 알린다"(금지어에 가까움), 다섯 제목 모두 문장형 → 명사형(Task 7).

**주 화면 `/portfolio`**
- `views/PortfolioView.vue:78` — "불러오는 중…" 한 줄 → 요약·표 자리 표시.
- `views/PortfolioView.vue:80,99` — 빈 상태가 가운데 정렬 점선 상자 → 왼쪽 정렬 한 줄 `PORTFOLIO_EMPTY`.
- `views/PortfolioView.vue:82-89` — 점검·요약·경고·트리맵·진단·조정안·편집이 같은 폭 카드로 세로 나열, 주인공 숫자 없음 → `.split`: 왼쪽 2/3 요약(주인공)·트리맵, 오른쪽 1/3 비율 점검·집중 진단. 경고는 띠, 조정안·편집은 전체 폭.
- `views/PortfolioView.vue:97-98` — "저장하지 않은 변경" `--grade-4`, 오류 목록 6px·0.85rem → `--text` 600, `--danger`.
- `components/portfolio/SummaryBand.vue:30,46` — 여섯 값이 모두 같은 큰 굵은 글자 → 주인공 하나(결정 D1)만 `--fs-lg`, 나머지 본문. 단위는 `Num`, 금액은 `formatKrwKo`.
- `components/portfolio/SummaryBand.vue:32-33` — ▲▼ 화살표 → `+`/`−`.
- `components/portfolio/CheckupCard.vue:68` — 강조를 `box-shadow` 링으로 → 왼쪽 3px `--accent` 선(강조 문장은 이미 글자로 있음).
- `components/portfolio/CheckupCard.vue:71` — 전환 문장 `--grade-4` → `--text` 600.
- `components/portfolio/WarningList.vue:11` — 카드+주황 테두리+모서리 → `--warn-bg` 단차 띠(테두리·모서리 없음).
- `components/portfolio/RiskTreemap.vue:105,127` — 표 행 전체를 칠하고 2px 흰 틈으로 행을 나눔(얼룩무늬처럼 보임) → 행은 선으로, 색은 '색' 칸 견본 + 배수 글자(결정 D3).
- `components/portfolio/RiskTreemap.vue:121-123` — `.seg`와 같은 전환 단추를 따로 정의 → `.seg`.
- `components/portfolio/RiskTreemap.vue:129-130` — 정렬 표시 ▲▼ → lucide `ArrowUp`/`ArrowDown`.
- `components/portfolio/DiagnosisBars.vue:31,36,41` — 차트 색 hex 직접(`#1d4ed8`는 두 번째 파랑) → `theme.js`(`--text-muted`, `--accent`, `--text`).
- `components/portfolio/HoldingsEditor.vue:34` — 구역 넷이 카드 넷 → 카드 하나(조작 단위) 안에서 선으로 구역을 나눔.
- `components/portfolio/HoldingsEditor.vue:83` — 빼기 단추 `✕` → lucide `X`.
- `components/portfolio/HoldingsEditor.vue:95-110` — 1rem·0.85rem·0.75rem·6px 직접 → 토큰.
- `components/portfolio/ProposalPanel.vue:143` — "반영했어요"(해요체) → "표에 반영". `:165,166,173,176` 임의 크기 → 토큰.
- `components/RecommendReasons.vue:27` — 출처 표시 `ⓘ` 글자 → lucide `Info`.

**종목 대시보드 `/stocks/:market/:symbol`**
- `views/StockDashboardView.vue:119` — "불러오는 중…" 한 줄 → 머리말·점수·차트 자리 표시.
- `views/StockDashboardView.vue:146-183,192-196` — 6칸 격자에 카드 6개 → `.split`: 왼쪽 2/3 주가 차트·공시·뉴스, 오른쪽 1/3 위험 점수(주인공)·가격 수준·업황·실적. 카드 대신 섹션과 선. 명세서 5.4 배치 문장 고침.
- `views/StockDashboardView.vue:199` — 현재가도 큰 굵은 글자 → 본문 600(주인공은 점수).
- `views/StockDashboardView.vue:198` — 거래정지 문장 `--grade-4` → `--text` 600.
- `components/stocks/RiskScoreCard.vue:39` — 2rem 직접 → `--fs-lg`. `:44` 플래그 `--grade-4` → `--text`.
- `components/stocks/NewsCard.vue:39` — "불러오는 중…" → 3줄 자리 표시.
- `components/stocks/PriceChart.vue:24-29` — hex 직접 → `theme.js`.

**종목 목록 `/stocks`**
- `views/StockListView.vue:185` — "불러오는 중…" → 표 머리 + 10행 자리 표시.
- `views/StockListView.vue:196` — 표에 테두리·모서리·흰 바탕(카드 모양) → 선만.
- `views/StockListView.vue:157,198` — 이름·코드 두 줄에 padding 0.5rem이라 행이 52px 안팎 → 코드를 이름 옆 muted로, 행 44px 이하.
- `views/StockListView.vue:51` — 정렬 방향 ▲▼ → lucide `ArrowUp`/`ArrowDown`.
- `views/StockListView.vue:208` — 쪽 이동 가운데 정렬 → 왼쪽.
- `components/stocks/AttentionStrip.vue:15,32` — 카드 안에 같은 크기 칸을 자동으로 채우는 격자 → 섹션 + 선으로 나눈 2열 번호 목록.
- `components/stocks/BranchBars.vue:24` — 갈래 막대를 등급 색으로 칠하는데 옆에 등급 이름이 없음 → 단색 `--text-muted`(결정 D5).

**성과 `/portfolio/performance`**
- `views/PerformanceView.vue:125,151` — 두 덩어리를 같은 폭 카드로 세로 나열 → `.split`: 2/3 평가액·차트·지표 표, 1/3 지금 보유 구성 비교.
- `views/PerformanceView.vue:136,169` — 평가액이 `--fs-figure` 700 → 주인공 `--fs-lg`, `formatKrwKo`.
- `views/PerformanceView.vue:148,154,156` — "계산 중"/"불러오는 중" 한 줄 → 차트 높이만큼 자리 표시.
- `components/performance/SimulationSection.vue:68` — 제목 "2020년부터 이 서비스로 관리했다면"(문장형) → "관리 시뮬레이션", 기간은 부제 "2020년부터"(명세서 5.2 고침).
- `components/performance/SimulationSection.vue:86-94` — 숫자 칸이 왼쪽 정렬 → `.num`.
- `components/performance/ValueChart.vue:87` — 심리 지수(미국) 선이 보라 `#6b4fa3` → `--text-muted` 점선. `:26-86` hex 직접 → `theme.js`.
- `components/performance/AllocationChart.vue:13,19-20` — hex 직접 → 주식 `--accent`, 채권 `--text-muted`, 현금 `--border`.

**첫 화면 `/`·피드 `/feed`**
- `views/HomeView.vue:33-38` — 기능 다섯을 번호+제목+설명 같은 크기 카드 격자로 반복 → 선으로 나눈 2열 정의 목록(제목 | 설명), 카드 없음.
- `views/HomeView.vue:57-58` — 2rem·1.15rem 직접 → `h1` `--fs-lg`, 소개 `--fs-md` muted.
- `views/HomeView.vue:43` — 원칙을 카드로 → 섹션.
- `copy.js:451-457` — 기능 제목 문장형 → "위험 표시", "직접 조절", "분산 점검", "성과 비교", "알림"(명세서 5.2 표).
- `views/FeedView.vue:41` — "불러오는 중…" → 5줄 자리 표시. `:45` `ul.card` → 선 목록. `:63` 안내에 주황 테두리·모서리 → `--warn-bg` 단차만.

**나머지**
- `views/AlertsView.vue:85` — "불러오는 중…" → 5줄 자리 표시. `:88` `ul.card` → 선 목록. `:122` `--grade-5` → `--danger`.
- `views/ClusterView.vue:63,80` — "불러오는 중…" → 지도 높이 자리 표시. `:66` 고르기 줄을 카드로 → 카드 없는 줄. `:92` 빈 상태 `p.card` → `.empty`. `:96` 업종 묶음 카드 → 섹션.
- `components/clusters/ClusterDetail.vue:19` — 카드 → 1/3 열 `--background` 단차 섹션.
- `components/clusters/ClusterZoomMap.vue:245,250,255` — SVG 글자 테두리 `#ffffff` 직접 → `theme.js` `surface`. `:20-22` CSS 변수 읽기 → `theme.js`로 합침. `:133` 주석 `⌘` → "Cmd".
- `views/SignupView.vue:78` — 고른 성향에 `box-shadow` 링 → 테두리 `--accent` + 바탕 `--background`. `:72,80,81` 임의 크기 → 토큰. `:64` "가입하기" → "가입".
- `views/MeView.vue:119,139,171,190` — 폼 넷을 카드 넷으로 → 선으로 나눈 섹션. `:206-207` 1rem·1.05rem → 토큰. `:198` "탈퇴하기" → "탈퇴".

**그대로 두는 것**
- `portfolio.js:119-121` 위험 기여 배수 색(붉음·푸름): 데이터를 나타내는 색이고 범례가 있다(명세서 5.3). 트리맵 칸에만 남는다.
- `components/stocks/PriceLevelCard.vue:53` `transform`: 점 위치를 잡는 값이고 애니메이션이 아니다.
- 등급 점 + 등급 이름(`RiskScoreCard`, 종목 목록, 묶음 상세·범례): 규칙에 맞는다.
- 조정안·추천 카드·보유 종목 편집·묶음 지도의 카드: 조작 단위다.

## 결정 (2026-12-11 확정)

사용자 결정: **내용·기능은 지금 사이트가 기준이고, 그림 판(https://claude.ai/artifact/4SGt2TEaqqHcPBRcg2qbgU)은 생김새만 가져온다.** 그림 판에 없는 화면도 같은 원칙으로 다시 배치한다. 아래 결정이 위 '점검 결과'의 고칠 방향보다 앞선다.

- **D0 색의 뜻**(그림 판): 파랑 `--accent` = 이 화면의 주인공(나·이 방식·지금 보는 종목)과 링크. 등급 색 = 위험 구간, 칠한 곳 옆에 언제나 등급 이름. 회색 `--compare` = 비교 기준(KODEX 200, '지금'과 '바꾼 뒤'의 '지금'). 자산군은 파랑 단계 `--asset-stock`·`--asset-bond`·`--asset-cash`(주식이 가장 진함). 새 색 계열(청록·자주·황토·보라)은 등급 색과 구분되지 않거나 금지라 쓰지 않는다.
- **D0' 등급 색**: 발산형 5단계 `#32856c #78bfa1 #e9ddc4 #e89960 #c04732`, 보통(3)은 밝아서 `--grade-3-ring #c9b994` 테두리를 함께 쓴다.
- **D0'' 바탕과 글자**: 바탕 `--surface`(흰색), 구조는 여백·1px 선. 글자 크기는 `--fs-sm` 0.8125rem(설명·라벨), `--fs-md` 0.9375rem(본문·제목), `--fs-lg` 3rem(주인공 숫자 전용, 단위는 `--fs-md` muted). `h1`은 `--fs-md` 600.
- **D1 주 화면 주인공 숫자**: 한 달에 잃을 수 있는 돈(`monthly_loss_krw`). 예상 변동성은 바로 옆 목표 대비 막대.
- **D2** 주인공 숫자는 주 화면(월 손실)·종목(위험 등급 이름 + 점수)·성과(수익률 또는 평가액) 셋. 나머지 화면은 큰 글자 없음.
- **D3 위험 기여 트리맵**: 지우지 않는다(기능 유지). 색은 그대로 두되 표는 선으로 나누고 견본 + 배수 글자.
- **D4 아이콘**: 새 의존성 없이 글자로 쓴다("높은 순"/"낮은 순", "닫기", "빼기", "출처"). lucide를 넣지 않는다.
- **D5 갈래 막대**: 점수가 속한 20점 구간의 등급 색 + 옆에 등급 이름(그림 판).
- **D6 서버 오류**: 문구만 고치고 단추는 더하지 않는다.
- **D7 한글 금액 단위**: 주인공·요약·문장만 "1억 2,346만 원", 표는 쉼표 원 단위.
- **D8 차트**: ECharts는 그대로 쓰고 색만 `theme.js`의 토큰으로. 막대·띠 같은 단순 그림(돈·위험 몫, 목표 대비, 조정 전후)은 HTML로 그린다.

## Review Focus

- **긴 이름**: "Taiwan Semiconductor Manufacturing"(TSM), "삼성전자우"(005935), 80자 넘는 공시 제목이 400px에서 줄을 넘기거나 표를 가로로 밀지 않는다. 표는 `.table-scroll` 안에서만 스크롤, 목록 제목은 줄바꿈. → 각 화면 Task의 브라우저 확인 단계에 명시.
- **금액 경계값**: 0원, 9,999만 9,999원, 정확히 1억, 1조 넘는 값, 음수에서 `formatKrwKo`가 어긋나지 않는다. → Task 1 테스트.
- **숫자 폭 흔들림**: 값이 15.2%→9.8%, 1억→9,800만으로 바뀌어도 이웃 글자가 움직이지 않는다(`.num`·`.hero` 최소 폭 + tabular-nums). → Task 3 브라우저 단계에서 수량을 바꿔 확인.
- **자리 표시 접근성**: 자리 표시는 `aria-hidden`이고 감싼 영역이 `aria-busy="true"`와 `.sr-only` `LOADING` 글을 가진다. → Task 2의 공통 클래스 정의와 각 화면 단계.
- **움직임 줄이기**: 토스트 페이드는 `prefers-reduced-motion`에서 꺼지고, hover로 움직이는 것은 없다. → Task 2 규칙 테스트(`@keyframes`는 opacity만, `transition`은 색·투명도만 200ms 이하).

---

### Task 1: 금액·단위·등락 문구 함수와 문구 규칙

**Files:**
- Modify: `frontend/src/copy.js` (`formatDiff` 159-166, 주석 272·419, 새 함수와 상수)
- Modify: `frontend/src/rationale.js:2`, `frontend/src/rationale.test.js:64`(주석의 ○△ → OO·XX)
- Modify: `frontend/src/components/portfolio/SummaryBand.vue:12,17,32-33`(`arrow` → `sign`)
- Test: `frontend/src/copy.test.js`

**Interfaces:**
- Produces: `formatKrwKo(n: number) -> string`, `splitUnit(text: string) -> { num: string, unit: string }`, `formatDiff(delta, kind) -> { sign: '' | '+' | '−', text: string }`, 상수 `LOADING = '불러오는 중'`, `PORTFOLIO_EMPTY = '종목을 더하거나 CSV를 올리면 예상 변동성이 계산됩니다.'`, `MARKETING_WORDS = ['혁신', '스마트', '똑똑한', '손쉽게', '한눈에', '지금 바로', '놓치지 마세요', 'AI가 분석한']`

- [ ] **Step 1: 실패하는 테스트 쓰기** (`copy.test.js`, 기존 `formatDiff` 단언은 아래로 바꾼다)

```js
test('큰 금액은 억·만 단위로 쓴다(1억 미만은 쉼표 원 단위)', () => {
  assert.equal(formatKrwKo(0), '0원')
  assert.equal(formatKrwKo(99_999_999), '99,999,999원')
  assert.equal(formatKrwKo(100_000_000), '1억 원')
  assert.equal(formatKrwKo(123_000_000), '1억 2,300만 원')
  assert.equal(formatKrwKo(123_456_789), '1억 2,346만 원')
  assert.equal(formatKrwKo(1_234_500_000_000), '1조 2,345억 원')
  assert.equal(formatKrwKo(-150_000_000), '−1억 5,000만 원')
})

test('숫자와 단위를 나눈다', () => {
  assert.deepEqual(splitUnit('1,730,000원'), { num: '1,730,000', unit: '원' })
  assert.deepEqual(splitUnit('1억 2,300만 원'), { num: '1억 2,300만', unit: '원' })
  assert.deepEqual(splitUnit('1.2%p'), { num: '1.2', unit: '%p' })
  assert.deepEqual(splitUnit('15.2%'), { num: '15.2', unit: '%' })
  assert.deepEqual(splitUnit('3.5배'), { num: '3.5', unit: '배' })
  assert.deepEqual(splitUnit('없음'), { num: '없음', unit: '' })
})

test('등락은 부호로만 쓴다', () => {
  assert.deepEqual(formatDiff(1500, 'krw'), { sign: '+', text: '1,500원' })
  assert.deepEqual(formatDiff(-0.012, 'pct'), { sign: '−', text: '1.2%p' })
  assert.deepEqual(formatDiff(0, 'krw'), { sign: '', text: '' })
})

test('홍보 문구를 쓰지 않는다', () => {
  const all = [PORTFOLIO_EMPTY, LOADING, ...HOME_FEATURES.flatMap((f) => [f.title, f.text]), ...HOME_PRINCIPLES.flatMap((p) => [p.title, p.text])].join(' ')
  for (const w of [...MARKETING_WORDS, ...BANNED_WORDS]) assert.ok(!all.includes(w), w)
  assert.ok(!all.includes('!'))
})
```

- [ ] **Step 2: 실패 확인** — Run: `cd frontend; npm test` / Expected: FAIL, `formatKrwKo is not a function` 등.
- [ ] **Step 3: 구현** — `formatKrwKo`: |n| < 1e8이면 `formatKrw`, 아니면 만 단위로 반올림한 뒤 조·억·만을 앞에서부터 쉼표 숫자로 쓰고 0인 단위는 뺀 다음 `' 원'`을 붙인다. 음수는 앞에 `−`. `splitUnit`: 끝의 단위를 `%p`, `%`, `원`, `주`, `배`, `점`, `개` 순서로 찾고 앞 공백을 지운다. `formatDiff`는 키 `arrow`를 `sign`으로, ▲▼를 `+`/`−`로. `SummaryBand.vue`의 `arrow` 참조와 `aria-label`의 `'▲'` 비교를 `sign === '+'`로 바꾼다. 주석 구분선 `─`과 ○△를 지운다.
- [ ] **Step 4: 통과 확인** — Run: `cd frontend; npm test` / Expected: 모든 테스트 PASS. (`HOME_FEATURES`에 '놓치지 않게'가 남아 있어도 '놓치지 마세요'와 달라 통과한다. 제목은 Task 7에서 바꾼다.)
- [ ] **Step 5: 커밋** — `git add frontend/src/copy.js frontend/src/copy.test.js frontend/src/rationale.js frontend/src/rationale.test.js frontend/src/components/portfolio/SummaryBand.vue` / `git commit -m "fix(frontend): 금액 한글 단위·단위 분리·등락 부호 문구 함수 추가"`

### Task 2: 규칙 테스트, 공통 토큰·클래스, 레이아웃 뼈대

**Files:**
- Create: `frontend/src/style-rules.test.js`, `frontend/src/theme.js`, `frontend/src/components/Num.vue`
- Modify: `frontend/src/styles.css`, `frontend/src/components/{AppLayout,SearchBox,AlertToasts,Term,Disclaimer}.vue`, `frontend/package.json`·`package-lock.json`(D4)
- Modify: `docs/spec.md` 5.5

**Interfaces:**
- Consumes: Task 1의 `splitUnit`, `LOADING`
- Produces:
  - 토큰: `--fs-sm: 0.8125rem`, `--fs-md: 0.9375rem`, `--fs-lg: 1.75rem`, `--danger: #b42318`. 옛 `--fs-xs`→`var(--fs-sm)`, `--fs-card`·`--fs-figure`→`var(--fs-md)`, `--fs-page`→`var(--fs-lg)` 별칭(Task 8에서 지움). `:root` 바탕 `--surface`.
  - 클래스: `.section`(위 여백 `--space-4`, `h2`는 `--fs-md` 600), `.section + .section`(위 1px 선), `.split`(`grid-template-columns: minmax(0,2fr) minmax(0,1fr)`, 48rem 아래 한 줄), `.side`(`--background` 바탕, `--space-3` 안쪽 여백, 모서리 `--radius-sm`), `.hero`(라벨 `--fs-sm` muted + 값 `--fs-lg` 600, 값에 `min-width`), `.num`(오른쪽 정렬·tabular·nowrap), `.unit`(`--fs-sm` muted, 왼쪽 0.1em), `.skeleton`(블록, `--background`, 모서리 `--radius-sm`, 높이는 `style`로, 애니메이션 없음), `.empty`(왼쪽 정렬 muted 한 줄), `.notice`(`--warn-bg` 단차 띠, 테두리·모서리 없음), `.page.has-hero h1`(`--fs-md` 600). `.card`는 조작 단위 전용이라고 주석을 고친다. `.data-table` 칸 `padding: 0.55rem 0.75rem`, 글자 `--fs-md`, 머리 `--fs-sm`.
  - `theme.js`: `cssVar(name: string) -> string`, `chartColors() -> { text, muted, border, accent, surface }`(값은 `getComputedStyle(document.documentElement)`에서 읽음).
  - `Num.vue`: props `text: String`, 렌더 `<span class="num-v">{{ num }}</span><span v-if="unit" class="unit">{{ unit }}</span>`.
  - `style-rules.test.js`의 `PENDING: Set<string>`(src 기준 경로, `/` 구분).

- [ ] **Step 1: 실패하는 규칙 테스트 쓰기** — `src/` 아래 `.vue`·`.css`·`.js`(`*.test.js` 제외)를 읽어 파일마다 아래를 단언한다. `PENDING`에 든 파일은 건너뛴다.

```js
const PENDING = new Set([
  // 주 화면(Task 3)
  'views/PortfolioView.vue', 'components/portfolio/CheckupCard.vue', 'components/portfolio/WarningList.vue',
  'components/portfolio/RiskTreemap.vue', 'components/portfolio/DiagnosisBars.vue', 'components/portfolio/HoldingsEditor.vue',
  'components/portfolio/ProposalPanel.vue', 'components/portfolio/ProposalCard.vue', 'components/portfolio/SummaryBand.vue',
  'components/portfolio/PortfolioSwitcher.vue', 'components/RecommendReasons.vue',
  // 종목 대시보드(Task 4)
  'views/StockDashboardView.vue', 'components/stocks/RiskScoreCard.vue', 'components/stocks/PriceChart.vue',
  'components/stocks/PriceLevelCard.vue', 'components/stocks/BusinessCard.vue', 'components/stocks/NewsCard.vue',
  // 종목 목록(Task 5)
  'views/StockListView.vue', 'components/stocks/AttentionStrip.vue', 'components/stocks/BranchBars.vue',
  // 성과(Task 6)
  'views/PerformanceView.vue', 'components/performance/ValueChart.vue', 'components/performance/AllocationChart.vue',
  'components/performance/SimulationSection.vue', 'components/performance/MetricsTable.vue', 'components/performance/BenchmarkTable.vue',
  // 첫 화면·피드(Task 7)
  'views/HomeView.vue', 'views/FeedView.vue',
  // 나머지(Task 8)
  'views/AlertsView.vue', 'views/ClusterView.vue', 'components/clusters/ClusterDetail.vue', 'components/clusters/ClusterZoomMap.vue',
  'views/LoginView.vue', 'views/SignupView.vue', 'views/MeView.vue', 'views/PlaceholderView.vue', 'components/FieldError.vue',
])
const PICTO = /[⌀-⏿①-⓿─-╿■-◿☀-➿⬀-⯿️]|[\u{1F000}-\u{1FAFF}]/u
const SHADOW_OK = new Set(['components/AlertToasts.vue', 'components/SearchBox.vue', 'components/Term.vue'])

test('그라데이션·블러를 쓰지 않는다', () => { /* /gradient/i, /backdrop-filter|blur\(/ 0건 */ })
test('이모지·장식 기호를 쓰지 않는다', () => { /* PICTO 0건, 걸린 파일:줄을 메시지로 */ })
test('그림자는 떠 있는 요소에만 --shadow-pop으로', () => { /* box-shadow는 SHADOW_OK 파일에만, 값은 var(--shadow-pop) */ })
test('글자 크기는 세 토큰만', () => { /* .vue·.css의 font-size 값은 var(--fs-sm|md|lg) 또는 inherit */ })
test('움직임은 색·투명도만', () => { /* @keyframes 본문에 opacity 외 속성 없음, transition 값은 opacity|color|background-color|border-color와 200ms 이하 */ })
test('보라색을 쓰지 않고 .vue에 hex 색을 직접 쓰지 않는다', () => { /* 모든 #rrggbb의 색상 250~300도·채도 0.25 이상 0건, .vue 파일 hex 0건 */ })
```

- [ ] **Step 2: 실패 확인** — Run: `cd frontend; npm test` / Expected: FAIL. 걸리는 파일이 PENDING 밖의 `styles.css`(0.9rem 등), `AppLayout.vue`, `SearchBox.vue`, `AlertToasts.vue`, `Term.vue`, `Disclaimer.vue`뿐이다.
- [ ] **Step 3: `lucide-vue-next` 설치(D4)** — Run: `cd frontend; npm install lucide-vue-next` / Expected: `package.json` dependencies에 한 줄. 아이콘은 `:size="16"`, `stroke-width` 기본, 색은 `currentColor`, 장식이면 `aria-hidden="true"`.
- [ ] **Step 4: 공통 토큰·클래스와 뼈대 컴포넌트 고치기** — 위 Interfaces 값대로 `styles.css`를 고치고 `theme.js`·`Num.vue`를 만든다. `AppLayout` 활성 메뉴 `border-bottom: 2px solid var(--accent)`, 배지 `--accent`. `SearchBox` 그림자 토큰. `AlertToasts` `@keyframes`를 opacity만으로 150ms, 닫기 단추 `X` 아이콘. `Term` 툴팁 `--surface` 바탕·`--text` 글자·`--border` 선·`--shadow-pop`. `Disclaimer` `--fs-sm`. 화면 파일의 `--fs-*` 사용처는 별칭 덕에 그대로 둔다.
- [ ] **Step 5: 명세서 5.5 고치기** — 디자인 기준 문단을 세 글자 크기·`--danger`·공통 클래스(`.section`·`.split`·`.side`·`.hero`·`.skeleton`·`.empty`·`.notice`, `.card`는 조작 단위만)·주인공 숫자 규칙·단위 표기·등락 부호·아이콘 네 개로 바꾼다.
- [ ] **Step 6: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: 테스트 PASS, 빌드 성공.
- [ ] **Step 7: 브라우저 확인** — 로컬 서비스(`docker compose -f infra/docker-compose.yml --env-file .env --profile service up -d`)와 Vite(5173)를 띄우고 헤더·검색 드롭다운·토스트·툴팁을 1280px과 400px에서 본다. 고치기 전 화면은 Step 4 전에 같은 크기로 먼저 찍어 둔다. 화면 본문은 별칭 덕에 깨지지 않아야 한다.
- [ ] **Step 8: 커밋** — `git commit -m "fix(frontend): 공통 글자 크기 세 단계·구조 클래스·화면 규칙 테스트 추가"`

### Task 3: 주 화면 `/portfolio`

**Files:**
- Modify: `frontend/src/views/PortfolioView.vue`, `frontend/src/components/portfolio/{SummaryBand,CheckupCard,WarningList,RiskTreemap,DiagnosisBars,HoldingsEditor,ProposalPanel,ProposalCard,PortfolioSwitcher}.vue`, `frontend/src/components/RecommendReasons.vue`
- Modify: `frontend/src/style-rules.test.js`(이 화면 파일 PENDING에서 빼기), `docs/spec.md` 5.3(4번 표 색, 7번 '표에 반영', 8번 ⓘ)

**Interfaces:**
- Consumes: `formatKrwKo`, `formatDiff().sign`, `PORTFOLIO_EMPTY`, `LOADING`, `Num`, `chartColors()`, 클래스 `.page.has-hero`·`.split`·`.side`·`.hero`·`.skeleton`·`.empty`·`.notice`·`.section`

- [ ] **Step 1: 고치기 전 화면 찍기** — 실제 포트폴리오로 1280px·400px.
- [ ] **Step 2: PENDING에서 이 화면 파일을 빼고 실패 확인** — Run: `cd frontend; npm test` / Expected: FAIL, `CheckupCard.vue:68 box-shadow`, `HoldingsEditor.vue:83 ✕`, `DiagnosisBars.vue` hex, `RecommendReasons.vue:27 ⓘ` 등.
- [ ] **Step 3: 배치 고치기** — `PortfolioView`: `<section class="page has-hero">`, 고르기 아래 `.split`(왼쪽: `SummaryBand` → `RiskTreemap`, 오른쪽 `.side`: `CheckupCard` → `DiagnosisBars`), 그 아래 `WarningList`(`.notice`), `ProposalPanel`(`.card`), `HoldingsEditor`(`.card` 하나), `Disclaimer`. 불러오는 중은 같은 `.split` 틀에 `.skeleton`(주인공 2.5rem 1개, 본문 1rem 4줄, 트리맵 360px)과 `.sr-only` `LOADING`. 빈 상태는 `.empty` `PORTFOLIO_EMPTY`.
- [ ] **Step 4: 요약 고치기** — `SummaryBand`: D1에 따라 주인공 하나를 `.hero`로(금액이면 `formatKrwKo`), 바로 아래 한 줄에 다른 하나, 나머지 넷은 `dl`(라벨 `--fs-sm` muted, 값 본문 600 + `Num`). 차이는 `{{ sign }}{{ text }}` muted. 카드 없이 섹션.
- [ ] **Step 5: 나머지 컴포넌트 고치기** — `CheckupCard`: 카드 → `.side` 안 섹션, 강조는 `border-left: 3px solid var(--accent)`, 전환 문장 `--text` 600. `WarningList` → `.notice`. `RiskTreemap`: 전환 단추 `.seg`, 정렬 표시 `ArrowUp`/`ArrowDown`, D3면 행 배경을 빼고 '색' 열에 12px 견본 + 배수 글자. `DiagnosisBars`: 색을 `chartColors()`로. `HoldingsEditor`: 구역 넷을 한 `.card` 안 `.section`으로, 빼기 단추 `X`, 숫자 칸 `.num`. `ProposalPanel`: "반영했어요" → "표에 반영", 임의 크기 → 토큰, 금액 칸 `Num`. `RecommendReasons`: `ⓘ` → `Info` 아이콘(`aria-label`·`title`은 그대로).
- [ ] **Step 6: 명세서 5.3 고치기** — 4번 표 색 문장(D3), 7번 버튼 이름, 8번 'ⓘ 출처' → '출처 아이콘'.
- [ ] **Step 7: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: PASS, 빌드 성공.
- [ ] **Step 8: 브라우저 확인(1280px·400px)** — 고친 뒤 화면을 찍어 Step 1과 나란히 본다. 확인할 것: 주인공 숫자가 가장 큰 글자 하나인지 / 보유 종목 1개·50개 포트폴리오 / 원화 현금만 있는 포트폴리오(0%) / "삼성전자우"·"Taiwan Semiconductor Manufacturing"이 편집 표와 트리맵 표에서 줄을 깨지 않는지 / 수량을 바꿔 값이 바뀌어도 이웃 글자가 움직이지 않는지 / 불러오는 중(아래 '상태 재현 방법') / 서버 오류.
- [ ] **Step 9: 커밋** — `git commit -m "fix(frontend): 주 화면 주인공 숫자·비대칭 배치·자리 표시 수정"`

### Task 4: 종목 대시보드

**Files:**
- Modify: `frontend/src/views/StockDashboardView.vue`, `frontend/src/components/stocks/{RiskScoreCard,PriceChart,PriceLevelCard,BusinessCard,NewsCard}.vue`, `style-rules.test.js`, `docs/spec.md` 5.4 첫 문단

**Interfaces:**
- Consumes: `.page.has-hero`, `.split`, `.side`, `.hero`, `.skeleton`, `chartColors()`, `LOADING`

- [ ] **Step 1: 고치기 전 화면 찍기** — 국내 보통주(005930), 우선주(005935), 미국 종목(TSM), 거래정지 종목(서비스 DB에서 `suspended` 플래그가 있는 종목 하나).
- [ ] **Step 2: PENDING에서 빼고 실패 확인** — Expected: FAIL, `PriceChart.vue` hex, `RiskScoreCard.vue:39` 2rem 등.
- [ ] **Step 3: 배치 고치기** — 머리말 아래 `.split`: 왼쪽 주가와 200일선(현재가는 본문 600) → 최근 공시 → 최근 뉴스, 오른쪽 `.side`: 위험 점수(`.hero`: 점수 `--fs-lg` + "/100" muted + 등급 점·등급 이름) → 가격 수준 → 업황·실적. 섹션 사이는 선. 불러오는 중은 같은 틀의 `.skeleton`. 거래정지 문장 `--text` 600, 플래그 `--text`. 차트 색 `chartColors()`.
- [ ] **Step 4: 명세서 5.4 배치 문장 고치기** — "[위험 점수 | 주가] → …"를 "넓은 화면: 왼쪽 2/3 주가·공시·뉴스, 오른쪽 1/3 위험 점수·가격 수준·업황·실적. 48rem 아래는 위험 점수부터 한 줄"로.
- [ ] **Step 5: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: PASS.
- [ ] **Step 6: 브라우저 확인(1280px·400px)** — Step 1의 종목 넷. 긴 공시 제목이 줄바꿈되는지, 거래정지 문장, 뉴스 서버 503(Elasticsearch 컨테이너만 멈춘 상태가 아니면 '상태 재현 방법'의 오류 서버로) 때 다른 섹션이 그대로인지.
- [ ] **Step 7: 커밋** — `git commit -m "fix(frontend): 종목 대시보드 점수 중심 비대칭 배치로 수정"`

### Task 5: 종목 목록

**Files:**
- Modify: `frontend/src/views/StockListView.vue`, `frontend/src/components/stocks/{AttentionStrip,BranchBars}.vue`, `style-rules.test.js`, `docs/spec.md` 5.2 `/stocks` 행(막대 색, D5)

- [ ] **Step 1: 고치기 전 화면 찍기.**
- [ ] **Step 2: PENDING에서 빼고 실패 확인** — Expected: FAIL, `StockListView.vue:51` ▲▼ 등.
- [ ] **Step 3: 고치기** — 표의 테두리·모서리·바탕을 빼고 `.data-table` 기본 선만. 이름 옆에 `국내 · 005930`을 `--fs-sm` muted로 한 줄(긴 이름은 `max-width` + 말줄임, 원래 이름은 `title`). 정렬 표시 `ArrowUp`/`ArrowDown`. 쪽 이동 왼쪽 정렬. 불러오는 중은 표 머리 + 10행 `.skeleton`. `AttentionStrip`을 섹션 + 2열 번호 목록(행 사이 선). D5면 `BranchBars` 막대 단색 `--text-muted`.
- [ ] **Step 4: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: PASS.
- [ ] **Step 5: 브라우저 확인(1280px·400px)** — 행 높이 36~44px(개발자 도구로 `tr` 높이 확인), 미국 필터에서 긴 이름, 조건에 맞는 종목 없음, 정렬 바꾸기 전후 열 폭이 흔들리지 않는지.
- [ ] **Step 6: 커밋** — `git commit -m "fix(frontend): 종목 목록 표를 선 기반 촘촘한 표로 수정"`

### Task 6: 성과

**Files:**
- Modify: `frontend/src/views/PerformanceView.vue`, `frontend/src/components/performance/{ValueChart,AllocationChart,SimulationSection,MetricsTable,BenchmarkTable}.vue`, `style-rules.test.js`, `docs/spec.md` 5.2 성과 행(시뮬레이션 제목)

- [ ] **Step 1: 고치기 전 화면 찍기.**
- [ ] **Step 2: PENDING에서 빼고 실패 확인** — Expected: FAIL, `ValueChart.vue:87` 보라 hex 등.
- [ ] **Step 3: 고치기** — `.page.has-hero`, `.split`: 왼쪽 평가액(`.hero` `formatKrwKo(lastValue)`, 가격 범위는 아래 muted 한 줄) → 차트 → 지표 표, 오른쪽 `.side` 지금 보유 구성 비교. 불러오는 중·계산 중은 차트 높이 `.skeleton`. 차트 색은 모두 `chartColors()`: 평가액 `text`, 벤치마크 `accent` 점선, 심리 지수 국내 `text`·미국 `muted` 점선, 자산군 주식 `accent`·채권 `muted`·현금 `border`. 시뮬레이션 제목 "관리 시뮬레이션" + 부제 "2020년부터", 숫자 칸 `.num`.
- [ ] **Step 4: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: PASS.
- [ ] **Step 5: 브라우저 확인(1280px·400px)** — 평가액이 하루치뿐인 포트폴리오(`SHORT_HISTORY`), 저장 기록 없음(`NO_SNAPSHOT`), 기간 전환 중 흐려짐이 투명도만인지, 심리 지수 두 선이 범례 글자로 구분되는지.
- [ ] **Step 6: 커밋** — `git commit -m "fix(frontend): 성과 화면 평가액 중심 배치와 차트 색 토큰으로 수정"`

### Task 7: 첫 화면·피드

**Files:**
- Modify: `frontend/src/views/{HomeView,FeedView}.vue`, `frontend/src/copy.js`(`HOME_FEATURES` 제목), `style-rules.test.js`, `docs/spec.md` 5.2 `/` 행(기능 다섯 이름)

- [ ] **Step 1: 고치기 전 화면 찍기** — 로그아웃 상태 첫 화면, 로그인 상태 피드.
- [ ] **Step 2: 실패하는 테스트 쓰기** — `copy.test.js`에 `assert.deepEqual(HOME_FEATURES.map((f) => f.title), ['위험 표시', '직접 조절', '분산 점검', '성과 비교', '알림'])`. PENDING에서 두 화면을 뺀다. Run: `npm test` / Expected: FAIL.
- [ ] **Step 3: 고치기** — 첫 화면: 왼쪽 정렬 머리(`h1` `--fs-lg`, 소개 `--fs-md` muted, 검색 + "가입"·"로그인"), 기능 다섯은 선으로 나눈 2열 `dl`(제목 600 | 설명 muted), 관심도 랭킹, 원칙은 섹션. 피드: `ul.card` → 선 목록, 안내는 `.notice`, 불러오는 중 5줄 `.skeleton`. `HOME_FEATURES` 제목을 위 다섯으로.
- [ ] **Step 4: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: PASS.
- [ ] **Step 5: 브라우저 확인(1280px·400px)** — 긴 뉴스 제목 두 줄 말줄임, 공시 '오늘'/날짜, 보유·관심 종목 없는 계정의 `fallback` 안내, 뉴스 서버 503 문장.
- [ ] **Step 6: 커밋** — `git commit -m "fix(frontend): 첫 화면 기능 목록과 피드를 선 기반 목록으로 수정"`

### Task 8: 나머지 화면과 규칙 전체 적용

**Files:**
- Modify: `frontend/src/views/{AlertsView,ClusterView,LoginView,SignupView,MeView,PlaceholderView}.vue`, `frontend/src/components/clusters/{ClusterDetail,ClusterZoomMap}.vue`, `frontend/src/components/FieldError.vue`, `frontend/src/styles.css`(별칭 삭제), `style-rules.test.js`

- [ ] **Step 1: 고치기 전 화면 찍기.**
- [ ] **Step 2: 규칙 테스트를 전체에 걸기** — `PENDING`을 지우고, 옛 이름 `--fs-(xs|card|page|figure)` 참조 0건 단언을 더한다. Run: `npm test` / Expected: FAIL, 남은 파일들.
- [ ] **Step 3: 고치기** — 알림: 선 목록, 5줄 자리 표시, 지워진 포트폴리오 문장 `--danger`. 묶음: 고르기 줄은 카드 없이, 지도는 `.card`(조작 단위), 상세는 `.side`, 업종 묶음 섹션, 빈 상태 `.empty`, 불러오는 중은 지도 높이 `.skeleton`, `ClusterZoomMap`의 CSS 변수 읽기를 `theme.js`로 바꾸고 `#ffffff` → `surface`, 주석 ⌘ → Cmd. 가입: 고른 성향은 테두리 `--accent` + 바탕 `--background`, "가입". 내 정보: 폼 넷을 선으로 나눈 섹션, "탈퇴". 모든 임의 크기 → 토큰. `styles.css`의 옛 크기 별칭 삭제.
- [ ] **Step 4: 통과 확인** — Run: `cd frontend; npm test; npm run build` / Expected: PASS.
- [ ] **Step 5: 브라우저 확인(1280px·400px)** — 알림 없음·탭 빔·읽음/안 읽음, 묶음 지도 확대 단추·긴 묶음 이름, 가입 오류(이미 있는 이메일), 내 정보 비율 합 100이 아닐 때.
- [ ] **Step 6: 커밋** — `git commit -m "fix(frontend): 나머지 화면 정리와 화면 규칙 전체 적용"`

### Task 9: 완료 기준 확인

- [ ] **Step 1: 검색 확인** — Run: `cd frontend; Select-String -Path src\* -Recurse -Pattern 'gradient|backdrop-filter'` (PowerShell) / Expected: 0건. 이모지·기호·그림자는 `npm test`의 규칙 테스트가 확인한다.
- [ ] **Step 2: 테스트·빌드** — Run: `cd frontend; npm test; npm run build` / Expected: 모두 PASS.
- [ ] **Step 3: 주인공 숫자 3초 확인** — 주 화면·종목 대시보드·성과를 처음 열었을 때 `--fs-lg` 글자가 화면에 하나뿐이고 첫 화면 높이 안에 보이는지 1280px·400px에서 확인한다. 나머지 화면은 `h1`만 `--fs-lg`인지 본다.
- [ ] **Step 4: 명세서 5장 대조** — 5.2~5.5에서 이번에 바꾼 문장(배치, 버튼 이름, 기능 이름, 시뮬레이션 제목, 표 색, 아이콘)이 모두 고쳐졌는지 `git diff develop -- docs/spec.md`로 본다.

## 상태 재현 방법 (브라우저 확인 공통)

- **실제 데이터**: 로컬 서비스 DB의 종목과 사용자 계정의 포트폴리오를 쓴다. 보유 1개·50개, 원화 현금만 있는 포트폴리오가 없으면 화면에서 새 포트폴리오로 만들고(종목은 실제 상장 종목) 확인 뒤 지운다.
- **불러오는 중**: 화면을 연 뒤 `javascript_tool`로 `const f = window.fetch; window.fetch = (...a) => new Promise((r) => setTimeout(() => r(f(...a)), 4000))`를 넣고, 메뉴 링크를 눌러(새로고침하지 않음) 다른 화면으로 옮겨 자리 표시를 찍는다.
- **서버 오류**: 두 번째 Vite를 죽은 주소로 띄운다. `$env:VITE_API_TARGET='http://127.0.0.1:9'; npm run dev -- --port 5174` 후 5174에서 각 화면을 본다. 쓰던 서비스는 건드리지 않는다.
- **너비**: `resize_window`로 1280×900과 400×860. 끝나면 `desktop`으로 되돌린다.
