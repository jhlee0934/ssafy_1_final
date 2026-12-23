# 성과 화면 구현 계획 (JMC-68)

**목표:** `/portfolio/performance`가 내 성과(평가액 차트·요약·벤치마크 비교표)와 '2020년부터 이 서비스로 관리했다면'(내 성향 시뮬레이션 9개)을 보여 준다.

**구조:** 한 화면 두 부분. 계산은 `src/performance.js` 순수 함수(node --test), 문구는 `src/copy.js`, 차트는 vue-echarts. API는 develop에 있다(명세서 4.3: `GET /portfolio/performance`, `POST /portfolio/benchmark`, `GET /simulations`, `GET /simulations/{id}`).

**근거:** 명세서 3.8, 4.3, 5.2. 사용자와 정한 구성(12/10): 시뮬레이션은 따로 경로 없이 성과 화면 아래, 내 성향 9개만, 원화로만.

## 지킬 것

- 매수·매도·판정어 금지(`BANNED_WORDS`). 시뮬레이션 거래는 "조정안을 그대로 따랐을 때의 수량 변화"로만 쓴다.
- 시뮬레이션 한계(생존 편향, 배당 미반영)를 결과 옆에 한 줄로 쓴다.
- 성과·비교는 `?portfolio={id}`(주 화면에서 고른 포트폴리오). 비교표는 저장된 보유로 부른다.

## Review Focus

- 스냅숏이 없는 계정: `series: []`, `summary: null` → 차트 대신 안내, 시뮬레이션 부분은 그대로.
- 벤치마크 시세 없음 503 → 그 부분만 오류 문장.
- `volatility: null`(수익률 2개 미만), `beta`·`correlation` null → "산출하지 않음".
- 기간 버튼이 첫 적용일보다 앞선 `from`을 보내도 서버가 당긴다. 화면은 응답 `from`을 보인다.
- 벤치마크·기간·시뮬레이션을 빠르게 바꿀 때 늦게 온 응답이 새 선택을 덮지 않는다(`latest()`).

## 작업

1. `src/performance.js`: `periodFrom(asOf, months)`(YYYY-MM-DD, months null이면 null), `drawdownAreas(drawdowns)`(echarts markArea 데이터), `profileSims(results, profile)`(성향 필터), `checkMarks(checks)`(반영한 점검일 목록). 테스트 `performance.test.js`.
2. `src/copy.js`: `BENCHMARKS`, `PERIODS`, `SIM_LIMIT_NOTE`, `NO_SNAPSHOT`, 점검 기록 문장. 판정어 테스트.
3. 컴포넌트 `components/performance/`: `ValueChart.vue`(평가액·벤치마크 선, 하락 음영, 가격 범위 세로선, 선택: 심리 지수 아래 칸·점검일 표시), `MetricsTable.vue`(수익률·변동성·낙폭 나란히), `BenchmarkTable.vue`, `AllocationChart.vue`(자산군 누적 영역), `SimulationSection.vue`(9행 표, 선택, 상세, 점검 기록).
4. `views/PerformanceView.vue`, 라우터 연결.
5. 명세서 5.2 성과 행 수정. `npm test`, `vite build`, 브라우저 확인(시뮬레이션 시험 계정 또는 내 계정).
