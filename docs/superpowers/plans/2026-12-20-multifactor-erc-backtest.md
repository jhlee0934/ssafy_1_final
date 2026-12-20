# JMC-93 추천 알고리즘 고도화 실험 계획서: 대형·우량 풀 다중 팩터·ERC·Core-Satellite 롤링 백테스트

- 작성일: 2026-12-20
- 카드: JMC-93 ([노션 카드](https://app.notion.com/p/43c6e11db44481d0a1a8c94d5a7dc5b6))
- 브랜치: `feature/model-multifactor-erc-backtest`

## 1. 배경과 질문

현재 서비스(JMC-89)의 카드 선정은 `(시장, 스타일)` 8칸에서 거르기를 통과한 **원화 시가총액 1등**을 기계적으로 뽑고 $1/\hat{\sigma}$ 비중으로 나눈다. 이 방식은 다음과 같은 통계적·논리적 한계를 가진다.

1. **검증 한계**: `2020-01-02` 단일 시작일 1경로(초대형주 강세장) + 무비용 + 같은 기간 내 사후 선택으로 검증됐다.
2. **종목 질 판단 부재**: `rec_risk_score`의 `s_liquidity`가 대형주에서 0에 가까워 거르기가 느슨하고, `recommend_score`가 선정에서 빠져 고평가·저수익 대형주도 시총 1등이면 무조건 뽑힌다.
3. **비중·집중 완화 한계**: $1/\hat{\sigma}$는 종목 간 상관을 무시하며, 2단계 `concentrate()`가 넘치는 비중을 위험 종목이나 한도 근접 보유 종목으로 옮겨 한도를 새로 깨는 경우가 발생한다.
4. **변동성 예측 편의**: HAR 로그 회귀(`train.py`)가 $\exp(\widehat{\ln y})$만 취해 로그정규 편의 보정($\exp(\frac{1}{2}\hat{\sigma}_\epsilon^2)$)이 빠져 있다.

**핵심 질문**: 다중 시작일 롤링 3년 백테스트(왕복 거래비용 `0.25%` 반영)에서, **대형·우량 풀 다중 팩터 + ERC + `concentrate` 안전장치**와 **Core-Satellite(지수 ETF + 개별주)**가 현행 규칙(`baseline`)과 지수 ETF 100%(`core`) 대비 위험 대비 수익률과 최악 구간 방어에서 유의하게 개선되는가?

## 2. 사전 고정 파라미터 (실험 전 확정, 결과 확인 후 변경 금지)

### 2.1 대형·우량 풀 하드 필터 (Step 1)
- 기본 적격: `cluster_candidate`(핵심 소속 `hub`/`core`, 거래대금 상위 50%, 거래정지 제외) + `insufficient=False` + `suspended=False` + `ma_breakdown` 제외
- 유동성 분리 추천 위험 점수:
  $$\text{rec\_risk\_clean} = \min\!\left(100,\; \frac{0.4 \cdot s_{\text{drawdown}} + 0.6 \cdot s_{\text{financial}}}{\sum w_{\text{valid}}} + s_{\text{event}}\right)$$
  성향별 상한은 기존과 동일 (`stable: 60`, `neutral: 70`, `aggressive: 80`).
- 부실·희석 하드 제외: `s_event >= 11.8` (희석성 공시 2건 이상: 국내 17.3, 미국 11.8) 또는 `s_financial >= 95.0` 제외.
- 대형·중대형 시총 풀: 시장(`kr`, `us`)별 유효 후보 중 원화 시가총액(`cap_krw`) **상위 200위 이내**만 후보 풀로 허용.

### 2.2 풀 내 다중 팩터 선별 (Step 2)
`data/sim/inputs/`의 point-in-time(재무 90일 지연 적용) 점수를 그대로 조합해 미래 정보 유입을 차단한다.
- **Quality (`s_quality`)**: `100 - s_financial`(재무 건전성)과 `s_earnings`(영업이익률·이익성장)의 가용 평균 (둘 다 결측이면 `50.0`).
- **Trend·Momentum (`s_tm`)**: `s_trend`와 `s_momentum`의 평균.
- **Value (`s_value`)**: 업종 대비 E/P·B/M 점수 (국내 적용; 미국 결측 시 가용 팩터 가중치 재정규화).
- **복합 점수 (`composite`)**:
  - `s_value`가 있을 때: `0.40 * s_quality + 0.35 * s_tm + 0.25 * s_value`
  - `s_value`가 없을 때: `0.50 * s_quality + 0.50 * s_tm`
- **분산 슬롯 규칙**: 시장별 복합 점수 내림차순으로 훑으며 **같은 `cluster_id` 및 같은 `parent_id`당 최대 1종목**을 선택하고, 국내·미국을 번갈아 최대 `limit`장(`stock`: 8장 = 시장당 4장, `hybrid`: 4장 = 시장당 2장)까지 고른다. 이미 보유 중인 종목 및 보유 위험 기여가 `0.5 * cluster_limit` 이상인 하위 군집은 제외한다.

### 2.3 상관 반영 리스크 패리티 (ERC, Step 3)
- 선택된 카드 $m$개의 예측 변동성 $\hat{\sigma}$와 Ledoit-Wolf 주간 원화 수익률 상관행렬 $R$로 공분산 $\Sigma = \text{diag}(\hat{\sigma}) R \text{diag}(\hat{\sigma})$를 구성한다.
- Spinu(2013) 볼록 최적화 $\min_{x>0} \frac{1}{2} x^T \Sigma x - \frac{1}{m}\sum_{i=1}^m \ln x_i$, $w = x / \sum x$를 풀어 위험 기여 균등 비중을 구한다. (공분산 비정상 또는 수렴 실패 시 $1/\hat{\sigma}$ 폴백)
- 산출된 비중 $w$를 기존 `card_cap` 상한과 정수 주 배분(`split_weights`)으로 수량화한다.

### 2.4 `concentrate()` 안전장치 (Step 4)
- 한도 초과 자산·묶음을 5%씩 줄일 때 수신 후보(`others`)에서:
  1. `risky_holdings` 제외
  2. 이미 `asset_limit`의 90% 이상이거나 소속 묶음이 `cluster_limit`의 90% 이상인 종목 제외
- 안전하게 받을 보유 주식이 없으면 남는 주식 몫을 `core`/`hybrid`에서는 시장 지수 ETF(`069500`, `SPY`), `stock`에서는 원화 현금으로 넘긴다.

### 2.5 Core-Satellite 채우기 모드
- `baseline`: 현행 JMC-89 (시총 1등 + $1/\hat{\sigma}$ + 현행 `concentrate`)
- `core`: 주식 부족분 100%를 `KODEX 200(069500)`·`SPY`에 반반(또는 현재 시장 몫 비례, 보유 없으면 50:50) 채움
- `hybrid`: 주식 부족분의 **70%**는 `KODEX 200`·`SPY`, **30%**는 다중 팩터 대형주 카드(최대 4장, ERC)로 채움
- `stock`: 주식 부족분 100%를 다중 팩터 대형주 카드(최대 8장, ERC)로 채움

## 3. 백테스트 설계와 사전 채택 기준

### 3.1 롤링 3년 백테스트
- **입력**: `data/sim/inputs/` 42개 점검일(`2020-01-02` ~ `2026-11-02`, 2개월 격자) + PostgreSQL `batch_price_daily`, `batch_fx_daily`, `batch_market_sentiment`, `batch_instrument`.
- **롤링 시작일**: `2020-01-02` ~ `2023-11-02` (2개월 간격 **24개 시작일**, 각 3년 = 18개 격자 구간 보유).
- **비용**: 매매 체결액 `|diff_krw|`의 편도 **0.125%** (왕복 **0.25%**)를 현금에서 차감.
- **대표 비교군**: 3성향(`stable`, `neutral`, `aggressive`) × 시드 `1,000만 원` × `6개월` 주기 × 24개 시작일.
- **보조 민감도**: 시드 `300만 원`·`5,000만 원` 및 `2개월` 주기.

### 3.2 사전 채택 기준 (대표 비교군 기준)
1. **기준 A (`stock` 개별주 선정 교체)**: 세 성향 모두에서
   - 최악 시작일 3년 수익률 > `baseline`
   - 위험 대비 수익률(`3년 수익률 ÷ 연환산 실현 변동성`) 중앙값 ≥ `baseline`
   - 최대 낙폭(MDD) 중앙값이 `baseline`보다 2.0%p 넘게 깊어지지 않음
2. **기준 B (`hybrid` Core-Satellite 채택)**: 세 성향 모두에서
   - 최대 낙폭(MDD) 중앙값이 `core`보다 2.0%p 넘게 깊어지지 않음
   - 위험 대비 수익률 중앙값이 `core`의 95% 이상이며 `baseline`보다 높음
3. **기준 C (HAR 로그정규 보정)**: 2019~2026 연도별 워크포워드(국내·미국 각각)에서 `har_adj`($\exp(\hat{\mu} + \frac{1}{2}\hat{\sigma}_\epsilon^2)$)가 `har_raw`보다 평균 QLIKE가 낮고 중앙값 QLIKE 악화가 0.01 이하이며, 보정 비율 `mean(y / yhat)`이 1.0에 더 가까움.

## 4. 구현 파일 구성

- `model/multifactor_erc/selection.py`: Step 1~2(우량 풀 하드 필터, 다중 팩터 점수, 분산 슬롯) 순수 함수
- `model/multifactor_erc/erc.py`: Step 3(Ledoit-Wolf 공분산 기반 ERC 최적화 + 정수 주 배분) 및 Step 4(`safe_concentrate`) 순수 함수
- `model/multifactor_erc/test_selection_erc.py`: 단위 테스트 (필터, 팩터, ERC 위험 기여 균등성, `safe_concentrate` 한도/위험 종목 방어)
- `model/multifactor_erc/har_bias.py`: HAR 로그정규 편의 보정 워크포워드 검증 스크립트
- `model/multifactor_erc/rolling_backtest.py`: 24개 시작일 3년 롤링 백테스트 실행 및 요약 리포트 생성기
- `model/multifactor_erc/RESULT.md`: 실험 결과, 민감도, 한계, 사전 기준 채택 판정

---

## 5. 2차 정밀 실험 (v2) 사전 고정 설계 (2026-12-20 추가)

1차 실험에서 확인된 5가지 설계 한계(요인 미분리, 6개월 모멘텀과 3년 보유 미스매치, 미국 Value·ROE 퀄리티 부재, 정수 주 절삭 왜곡, 현금 단일 시작·2020~2026 겹침 구간)를 해소하기 위해, 2차 실험은 아래 파라미터와 채택 기준을 **실행 전에 고정**한다.

### 5.1 비겹침 3개 국면 (각 3년, 6개월 주기 리밸런싱)
| 국면 | 기간 | 시장 성격 | 점검 시점 |
|---|---|---|---|
| **Regime 1 (`2017-2019`)** | `2017-01-02 ~ 2019-12-30` | 저변동 완만 상승 + 2018 무역분쟁 조정 + 국내 박스권 | 6개월 간격 6회 |
| **Regime 2 (`2020-2022`)** | `2020-01-02 ~ 2022-12-30` | 코로나 급락 + 유동성 급등 + 2022 금리인상 베어마켓 | 6개월 간격 6회 |
| **Regime 3 (`2023-2025`)** | `2023-01-02 ~ 2025-12-30` | AI/반도체 주도 강세장 + 국내 정체·변동성 | 6개월 간격 6회 |

- **시점(Point-in-Time) 무누수 원칙**:
  - 변동성 예측 $\hat{\sigma}$: 각 점검일 $d$ 이전 데이터($t+20\text{영업일} < d$)만으로 학습한 워크포워드 HAR 로그 회귀 + 1차 기준 C에서 검증된 로그정규 편의 보정($\exp(\hat{\mu} + \frac{1}{2}\hat{\sigma}_\epsilon^2)$)을 모든 전략(`M0`~`M5b`)에 동일 적용한다.
  - 재무 지표(한·미 모두): `data/raw/kr/dart/financials_major.csv.gz`와 `data/raw/us/sec/facts_major.csv.gz`에서 `silver.py`와 동일한 계정 우선순위·4분기 역산·CFS 우선·단위 오류 보정 규칙으로 추출하고, **분기말 + 90일 지연(미국은 `filed <= d` 추가 검증)**을 강제한다.
  - 군집·스타일 분류: 미래 군집 유입을 막기 위해 각 점검일 $d$ 이전 주간 원화 수익률(최대 160주, 최소 26주) 상관행렬의 Ward 계층 군집으로 `style_id`(시장당 4개), `cluster_id`(시장당 최대 20개)를 시점별로 생성하고, `parent_id`로 업종(`sector`)을 사용한다.

### 5.2 단계별 Ablation 사다리 (한 번에 1요소만 교체)
| 코드 | 구성 | 분리 검증 대상 |
|---|---|---|
| `M0` | 현행 `baseline`: `(시장, 스타일)`별 시총 1등 + $1/\hat{\sigma}$ + 기존 `concentrate()` | 기준선 |
| `M1` | `M0` + `safe_concentrate()` | 집중 완화 안전장치 순수 효과 |
| `M2` | `M1` + ERC (Ledoit-Wolf 상관 반영 리스크 패리티) | 비중 배분(ERC vs $1/\hat{\sigma}$) 순수 효과 |
| `M3` | `M2` + **장기 우량 다중 팩터**(단기 모멘텀 0%, 시총 상위 200 풀 내 Quality 45% + Value 30% + Low-Vol 25%) | 종목 선별 로직 순수 효과 |
| `M4` | `core`: 주식 부족분 100% 지수 ETF (`KODEX 200` + `SPY`) + `safe_concentrate()` | 순수 지수 패시브 |
| `M5a` | `hybrid_leader`: 지수 ETF 70% + `M2`(시총 1등 + ERC, 최대 4종목) 30% | 코어 + 대형 리더 위성 |
| `M5b` | `hybrid_quality`: 지수 ETF 70% + `M3`(장기 우량 팩터 + ERC, 최대 4종목) 30% | 코어 + 장기 우량 팩터 위성 |

### 5.3 장기 우량 다중 팩터 (`M3`, 단기 모멘텀 제거)
시총 상위 200(시장별) + 유동성 상위 50% + 부실(`s_financial >= 95` 또는 자본잠식)·희석(`dilution_365 >= 2`)·거래정지 제외 풀 내에서, 시장별 로버스트 백분위(0~100)로 세 축을 산출한다.
- **Quality (45%)**:
  - `ROE = ni_ttm / equity` (높을수록 우수, 자본 0 이하 결측)
  - `OP_Margin = op_ttm / rev_ttm` (높을수록 우수)
  - `Margin_Stability`: 최근 4~8분기 영업이익률 표준편차의 역수(낮을수록 안정) 및 흑자 분기 비율
  - `Low_Debt`: `100 - s_financial` (부채비율·연속 적자 반영 건전성)
- **Value (30%, 한·미 동일 적용)**:
  - `E/P = ni_ttm / issuer_cap` (업종 내 백분위, 피어 5 미만 시 시장 내 백분위)
  - `B/M = equity / issuer_cap` (업종 내 백분위, 피어 5 미만 시 시장 내 백분위)
- **Low-Vol / Defense (25%)**:
  - `Low_Sigma`: 예측 변동성 $\hat{\sigma}$ 낮을수록 우수
  - `Low_DD`: 252일 최대 낙폭 낮을수록 우수
- 가용 축이 일부 결측이면 가용 축 가중치를 재정규화한다(단, Quality와 Low-Vol 중 하나라도 전부 결측이면 제외).
- 분산 슬롯: 시장별 복합 점수 내림차순으로 **같은 `cluster_id` 및 같은 `sector`당 최대 1종목**을 선택하며, 국내·미국을 번갈아 최대 8장(`M5b`는 4장)까지 뽑는다.

### 5.4 체결 모드·시작 상태 분리
- **체결 모드 2종**:
  1. **소수점 비중 (`frac`)**: 정수 주 절삭 오차 없이 순수 알고리즘 성능 측정
  2. **실제 정수 주 (`int`)**: 시드 `300만 원`, `1,000만 원`, `5,000만 원`별 실제 매수 가능 수량 반영
  - 모든 모드에서 편도 `0.125%`(왕복 `0.25%`) 거래비용을 차감한다.
- **시작 상태 2종**:
  1. **현금 100% 시작 (`cash`)**: 3개 국면 × 3성향
  2. **편중 포트폴리오 시작 (`conc`)**: 3개 국면 × 3성향 × 3종 편중 보유(1,000만 원어치)
     - `conc_semi`: 삼성전자 45% + SK하이닉스 35% + NVDA 20%
     - `conc_ustech`: AAPL 40% + MSFT 35% + AMZN 25%
     - `conc_kr_highvol`: 삼성전자 30% + 셀트리온 35% + 카카오 35%

### 5.5 2차 사전 채택 기준
1. **기준 V1 (`M1 vs M0`, 집중 완화 안전장치)**: 편중 시작(`conc`)에서 `M1`이 `M0` 대비 제안 직후 한도 초과(또는 위험종목 비중 증가) 빈도를 줄이거나 유지하고, 3개 국면 평균 MDD가 0.5%p 넘게 악화되지 않음.
2. **기준 V2 (`M2 vs M1`, ERC 비중)**: 소수점(`frac`) 현금 시작 9셀(3국면 × 3성향) 중 6셀 이상에서 `M2`가 `M1` 대비 연환산 변동성 또는 MDD를 낮추고, 3국면 평균 RPV ≥ `M1`.
3. **기준 V3 (`M3 vs M2`, 장기 우량 팩터)**: 소수점(`frac`) 현금 시작에서 세 성향 모두 `M3`의 3국면 평균 RPV > `M2`, 최악 국면 수익률 > `M2`, 3국면 평균 MDD 악화 ≤ 1.5%p.
4. **기준 V4 (`M4`/`M5a`/`M5b` & 정수 제약 분리)**: 소수점(`frac`) vs 정수(`300만/1,000만/5,000만 원`) 격차를 정량 보고하고, 시드 구간별 최적 기본 전략(`core` vs `hybrid` vs `stock`)을 데이터 근거로 확정한다.

### 5.6 2차 추가 구현 파일
- `model/multifactor_erc/pit_data.py`: 2017~2025 시점 재무(DART+SEC)·시총·워크포워드 HAR·시점 군집 스냅샷 빌더(로컬 캐시 `data/sim/v2_pit_cache.pkl`)
- `model/multifactor_erc/selection_v2.py`: 장기 우량 다중 팩터(`M3`) 순수 함수
- `model/multifactor_erc/ablation_backtest.py`: `M0~M5b` × 3개 국면 × 소수점/정수 × 현금/편중 시작 백테스트 실행기
