# 2단계 develop 취합본 점검 보고서

- 기준 커밋: `c27919b` (develop, JMC-39 병합까지)
- 점검 범위: `8924fae^..c27919b` (JMC-34~39, 리뷰 흐름 chore 2건)
- 점검 날짜: 2026-12-02 · 데이터: `data/data_raw_20261201.zip` 기준 HDFS
- 계획: `docs/superpowers/plans/2026-12-02-stage2-develop-review.md`

심각도: **치명** 완료 기준 실패 또는 서비스 DB 값이 명세와 다름 · **중요** 명세와 다르나 값 영향이 작거나 문서가 코드와 어긋남 · **사소** 주석·이름·중복

## 실행 기록

### Task 1 테스트 기준선

| 묶음 | 명령 | 결과 |
| --- | --- | --- |
| Spark | `pytest tests -q` (`pipelines/spark`) | 93 passed |
| DAG | `pytest tests -q` (`pipelines/dags`) | 20 passed |
| 수집 | `pytest tests -q` (`pipelines/collect`) | 14 passed |
| DAG import | `airflow dags list-import-errors` | 오류 없음 |

### Task 4 bootstrap 실행과 서비스 DB (2단계 완료 기준)

`airflow tasks test bootstrap`으로 `features → train → predict → risk_score → load_service_db --full`을 차례로 돌렸다(14:29~14:35 KST, 모두 SUCCESS). raw(dt=12-02)는 이미 최신이고 `silver.py`는 2단계에서 바뀌지 않아 `raw_upload`·`silver`는 다시 돌리지 않았다.

| 잡 | 출력 |
| --- | --- |
| features | kr 5,680,322행, us 9,771,686행, 캘린더 밖 거래일 0 |
| train | kr 5,318,197행 `trained_through=2026-11-04` b=[-0.254, 0.154, 0.169, 0.427] · us 9,269,265행 `2026-11-02` b=[-0.152, 0.148, 0.160, 0.564] |
| predict | kr `as_of=2026-12-02` 2,465행(har 2,431, rv20 34) · us `2026-12-01` 5,473행(har 5,415, rv20 58) |
| risk_score | kr 등급 {1: 20, 2: 628, 3: 1,129, 4: 631, 5: 169}, insufficient 16 · us는 아래 Task 6 |
| load_service_db | 두 시장 `vol_forecast`·`risk_score` 적재, `price_daily` 새 행 0 |

확인 쿼리(`q_task4.sql`):

| 쿼리 | 결과 | 판정 |
| --- | --- | --- |
| Q1 시장별 최신 `as_of` | kr vol·risk 2026-12-02, us 2026-12-01 (us 12-02 자리표시 행은 건너뜀) | ✓ Review Focus 1·2. 다만 kr 12-02는 장중 봉이다(S2-03) |
| Q2 유니버스 대비 누락 | risk 누락 0. insufficient가 아닌데 예측이 없는 종목 kr 112, us 51 | 원인 분석 아래 |
| Q3 목표 4 | insufficient가 아닌데 total/grade 빈 행 0, insufficient인데 점수 있는 행 0 | ✓ |
| Q4 범위·등급·method | 범위 밖 0, 등급 불일치 0. `pct4@1` 8,098행은 JMC-39 이전 실행분(kr 12-01, us 11-30)이고 30일 뒤 지워진다 | ✓ |
| Q5 페널티 값 | kr 주식 {0, 7.4, 13.5, 빈 값 16}, us {0, 10.5, 11.9, 빈 값 98}, ETF 전부 빈 값 | ✓ |
| Q6 예측 분포 | har 비율 kr 98.6%, us 98.9%. `sigma_ann` 최소 0.0057, 최대 7.16(us rv20 대체분) | ✓ |
| Q7 중복 | `as_of`별 행 수 = 유니버스 수 | ✓ |

**예측 없는 163종목**: kr 거래량 0인 정지 종목 105·`as_of` 행 없음 2·`rv20` 빈 값 5, us 정지 46·`rv20` 빈 값 5. 명세서 3.1·2.5대로 행을 내지 않은 것이라 결함은 아니다. 다만 이 정지 종목들의 점수가 S2-05로 이어진다.

**model_eval(목표 3)**: 두 시장 모두 2019~2026 시험 연도마다 `har@1`·`rv20@1` 두 행. HAR의 QLIKE 평균이 rv20보다 낮은 해는 kr 8/8, us 7/8(2020: 2.45 대 2.26, 중앙값은 HAR이 낮다). us rv20의 QLIKE 평균은 2021·2025·2026에 3만~80만으로 터진다. `rv20≈0` 종목 때문이고, 그래서 `qlike_med`를 남기게 한 명세서 3.1의 이유가 실데이터로 확인된다.

**참고**: 두 시장 유니버스에 레버리지·인버스 ETF가 없다(`leveraged` 참 0, ETF는 kr 5·us 16). HAR 학습에서 빼는 코드는 지금 아무것도 빼지 않는다. 그래서 Task 6의 레버리지 표본 확인은 할 수 없다.

### Task 5 일일 경로 재실행과 멱등성 (Review Focus 3)

수집 태스크는 빼고 `features → predict → risk_score → load_service_db`만 `airflow tasks test daily_kr …`로 두 번, `daily_us`도 두 번 돌렸다.

| 확인 | 결과 |
| --- | --- |
| 행 수 | 네 번 실행 전후 `batch_risk_score`(kr 12-01·12-02 각 2,593, us 11-30·12-01 각 5,622), `batch_vol_forecast`, `batch_price_daily`(kr 5,680,860, us 9,775,961)가 한 행도 달라지지 않음 ✓ |
| 계산 재현 | 두 번째 실행의 예측 건수·등급 분포가 첫 번째와 같음(kr {1: 20, 2: 628, 3: 1,129, 4: 631, 5: 169}, us {1: 94, 2: 1,693, 3: 1,696, 4: 1,144, 5: 897}) ✓ |
| `as_of` | kr 12-02, us 12-01. us 12-02 자리표시 행은 `as_of`가 되지 않음 ✓ (Review Focus 2) |
| 같은 `as_of`의 빠진 종목 삭제·다른 시장 보존·30일 삭제 | `_merge_risk_score`가 한 트랜잭션, `i.market = %s`로 묶임. `test_merge_deletes_old_and_dropped_rows_only_in_this_market`·`test_merge_same_as_of_twice_overwrites`가 세 규칙을 모두 단언 ✓ |
| 30일 보존 실데이터 | DB의 위험 점수 이력이 11-30~12-02뿐이라 실데이터로는 확인 못 함(테스트로만) |

### Task 6 숫자 상식 점검 (kr 2026-12-02, us 2026-12-01)

**등급 분포와 갈래 평균**

| 시장 | 1 | 2 | 3 | 4 | 5 | 빈 값(insufficient) |
| --- | --- | --- | --- | --- | --- | --- |
| kr | 20 (0.8%) | 628 (24.2%) | 1,129 (43.5%) | 631 (24.3%) | 169 (6.5%) | 16 |
| us | 94 (1.7%) | 1,693 (30.1%) | 1,696 (30.2%) | 1,144 (20.3%) | 897 (16.0%) | 98 |

- kr 3등급이 43.5%로 계획의 기준(40%)을 넘지만 발견으로 올리지 않았다. 등급마다 네 갈래 평균이 함께 오르고(3등급 52.0·50.0·47.7·46.4) 한 갈래가 끌고 가지 않는다. 백분위 넷을 평균하면 가운데로 모이는 것이 정상이다(균등 분포 넷의 평균은 표준편차 약 14점이라 40~60점에 절반쯤 든다). JMC-37 때처럼 한 갈래가 0점에 몰린 모양은 아니다.
- 페널티를 빼고 계산하면 us 5등급은 394개(7%)다. 페널티가 들어가 897개(16%)로 두 배가 된다. 그런데 `RESULT.md` C 검증에서 미국의 순위 상관 개선은 +0.0005였다. 미리 정한 규칙은 통과했으므로 결함은 아니다. 다만 미국 5등급의 절반 이상이 페널티로 올라온 것이라는 점은 화면 설명·발표 때 고려해야 한다.

**갈래 간 상관** (네 갈래가 모두 있는 종목, 백분위 점수의 상관 = 순위 상관 근사)

| 시장 | n | vol–dd | vol–liq | vol–fin | dd–liq | dd–fin | liq–fin |
| --- | --- | --- | --- | --- | --- | --- | --- |
| kr | 2,431 | 0.703 | −0.566 | 0.180 | −0.267 | 0.293 | −0.017 |
| us | 4,602 | **0.897** | 0.195 | 0.080 | 0.231 | 0.104 | 0.257 |

us 가격 변동–하락이 0.8을 넘는다 → S2-06.

**손계산 두 종목**

| 종목 | 직접 계산(일봉 → RV → HAR) | DB `sigma_ann` | 등급 |
| --- | --- | --- | --- |
| kr 005930 | rv5 0.5990, rv20 0.7642, rv60 0.6529 → exp(ŷ) 0.5708 | 0.57089 `har@1` | 2 (34.4) |
| us AAPL | rv5 0.1610, rv20 0.2698, rv60 0.2162 → 0.2241 | 0.22413 `har@1` | 1 (19.8) |

두 값 모두 소수 넷째 자리까지 같다. 대형주가 낮은 등급이라는 상식에도 맞다. 레버리지 ETF 표본은 유니버스에 없어 보지 못했다(Task 4 참고). 장기 정지 종목 표본은 S2-05에 있다.

### Task 7 적재·DAG·수집·문서와 코드 리뷰

| 확인 | 결과 |
| --- | --- |
| 로더 시그니처 `(spark, market, full, as_of)`, `LOAD_ORDER`에서 `instrument` 뒤 | ✓ |
| `_gold_as_of`: `--as-of`가 없으면 그 시장 폴더(`_SUCCESS`)가 있는 최신, 있으면 그날만 | ✓ |
| gold 없음 → 메시지 찍고 건너뜀 | ✓ |
| `vol_forecast` upsert, 오래된 것 유지 / `risk_score` upsert + 그 시장 30일 초과·그날 gold에 없는 종목 삭제(한 트랜잭션) | ✓ 테스트 두 개가 세 규칙을 모두 단언 |
| `bootstrap`·`daily_*` 태스크 순서, 모든 잡에 `--market` | ✓ |
| Spark `overwrite` 대상 | `stg_*`·gold·silver뿐 ✓ |
| KIS 주문 API | 없음. 새 호출은 `quotations/inquire-price`(FHKST01010100), `quotations/price-detail`(HHDFS76200200) 시세 조회 ✓ |
| 비공식 출처 | 없음. `kr_fsc.py`는 `apis.data.go.kr`(공공데이터포털) ✓ |
| 키 출력 | `print`로 찍는 곳 없음. 예외 메시지 경로는 S2-09 |
| 판정 문구(저평가·고평가·매수·매도) | 출력 문자열에 없음 ✓ |
| `event.filed_at` 형 | `date`(silver에서 `to_date`)라 365일 창 경계가 맞다 ✓ |
| 미국 금융업 이름 | `sector_map.csv`가 미국 SIC 60·61도 `금융`으로 매핑 ✓ |
| `.gitignore` `model/*/out/` | ✓ |
| 명세서 2.2·2.3·2.4·2.5·3.1·3.2·4.2가 설계 9절·페널티 설계 7절의 수정을 담음 | ✓ (2.3 예외, 2.4 bootstrap 학습·`publish_ref` 주석, 3.1 정지일·75%·편의 보정·레버리지, 3.2 경계·재무·순위 대상·유효 거래일·페널티 표, 4.2 `s_event` 설명) |
| `kis_quotes.py`·`kr_fsc.py` 문서 | 명세서 2.2, `pipelines/collect/README.md`·`CLAUDE.md`에 있음 ✓. DAG에는 아직 없음(쓰는 `fundamentals`가 다음 단계) |
| `CLAUDE.md`·`FOR_HUMAN.md` 현재 상태 | `CLAUDE.md`가 낡음 → S2-04 |

**자동 리뷰**

- `/ponytail-review`: 새로 나온 것은 S2-03뿐이다. 그 밖에 의심한 것(공시일 형, 미국 금융업 이름, `kr_fsc` 임시 파일 이름, 워크포워드 공백 계산)은 코드에서 확인해 문제가 없었다.
- 리뷰어 서브에이전트(Opus, 제 대조 결론은 넘기지 않음): Critical·Important 없음, "Ready: Yes". Minor 9건을 하나씩 코드에서 확인했다.

| 리뷰어 지적 | 처리 |
| --- | --- |
| 1 `--as-of` 손 실행 시 vol 없는 gold | 받아들임 → S2-07 |
| 2 행 없는 종목 예측 누락, 3 조인 누락 행 수 미표시, 8 vol_forecast 빠진 종목 행 잔존 | 받아들임 → S2-08로 묶음(8은 명세서 2.5상 위반이 아니라 관측성만) |
| 4 `kr_fsc` 캘린더 끝 | 받아들임 → S2-10 |
| 5 희석 분석의 재무 미리보기 | 참고로만. 페널티 설계 5절과 `RESULT.md` '한계'에 이미 적혀 있다. 분기 말 `as_of`가 거래일이면 그 분기 재무가 공시(45~90일 뒤) 전에 쓰여서, 설계 문서의 "약간"보다는 체계적이다. 다만 재무는 묶음 배정에만 끼고 판정은 묶음 안 비교라 결론이 뒤집힐 가능성은 낮다. 다시 분석할 때 재무를 `as_of` − 3개월로 자르는 민감도 확인을 권한다 |
| 6 키가 예외 메시지에 실림 | 받아들임 → S2-09(기존 `kr_dart.py`까지) |
| 7 `HORIZON` 중복 | 받아들임 → S2-11 |
| 9 `--reuse`가 `NA` 티커를 결측으로 읽음 | 버림. 판정이 `symbol`을 쓰지 않아 결과에 영향이 없다 |
| (리뷰어가 판단에서 뺌) 장중 실행 부분 봉 | 리뷰어는 정기 실행이 같은 `as_of`로 덮어 저절로 고쳐진다고 봤다. 그 점은 맞지만, 덮일 때까지 몇 시간 동안 서비스 DB가 장중 값을 그날 확정값처럼 보이고 `price_daily`는 거의 전 종목 이력을 다시 넣는다. 그래서 S2-03을 중요로 둔다 |

## 대조 결과

### Task 2 피처·HAR·예측 (명세서 3.1, 설계 5.3·5.4) — 담당 지환

| 확인 | 결과 | 위치 |
| --- | --- | --- |
| 수익률·직전 거래일(캘린더 격자) | ✓ | `features.py` `build` |
| 거래정지일(행 없음·거래량 0)과 재개일 `r` 비움 | ✓ 정지일 종가를 비워 `lag`로 재개일도 저절로 빈다 | `build` |
| RV 창 5·20·60, `n_valid ≥ ceil(0.75n)` | ✓ (4, 15, 45) | `_ann_vol` |
| 정답 `t+1…t+20`, 격자 안 20일 ∧ 결측 ≤ 5 | ✓ | `valid_ahead` |
| 유효 거래일 60일 미만 제외 | ✓ `count(close)` | `n_days` |
| 기본 `as_of` = 거래량 > 0 최신일, 격자도 거기서 끝 | ✓ | `market_as_of`, `cal` 자르기 |
| 출력 경로·열 | ✓ `gold/features/market=…` 덮어쓰기 | `main` |
| HAR 식·합동 OLS·`XᵀX` 집계 | ✓ | `train.py` `fit_har` |
| 학습 표본(y_valid, 네 값 > 0, `as_of` − 20거래일, 레버리지 제외) | ✓ | `training_rows` |
| 워크포워드(2016~ 확장, 2019~ 연 단위, 20거래일 공백) | ✓ 마지막 학습 행의 정답 창이 시험 첫날에서 끝나 시험 정답과 겹치지 않는다 | `walk_forward` |
| QLIKE·`qlike_med`·RMSE, `har`·`rv20` 둘 다 | ✓ | `walk_forward` |
| 예측값 `exp(ŷ)`, 편의 보정 없음 | ✓ | `har_hat` |
| `current.json` 모양 | ✓ HDFS 실물도 확인(`b` 4개, `har@1`) | `main` |
| 예측 분기 `har@1` → `rv20@1` → 없음 | ✓ | `predict.py` `predict` |
| 캘린더 끝 실패 | ✓ `ValueError`와 `test_calendar_ending_before_as_of_fails` | `build` |
| 캘린더 갱신 절차 | ✓ `pipelines/collect/README.md` 48행(`make_calendar.py`, 끝 2027-06-30, 2027 국내 휴장일은 매년 12월 KRX 공지 뒤 맞춤) | |

참고: 2027년 KRX 휴장일 공지가 나오는 때가 지금(12월)이다. README 절차대로 `make_calendar.py`를 다시 돌릴 시점이라 알림으로만 적는다.

### Task 3 위험 점수·희석성 페널티 (명세서 3.2, 페널티 설계 7절) — 담당 정훈

| 확인 | 결과 | 위치 |
| --- | --- | --- |
| 하락: 최근 252행(거래량 0 포함) 안 최대 낙폭 | ✓ 누적 최대를 252행 안에서 잡는다 | `risk_score.py` `price_values` |
| 유동성: 최근 60행 평균 `value`의 `ln(1+x)`, 부호 뒤집어 순위 | ✓ | `price_values`, `score` |
| 재무: 최신 분기(`≤ as_of`), 18개월 초과 제외, 자본 ≤ 0 → 100점·`N` 포함, 금융업 따로, 빈 영업이익 분기에서 끊김, 하위 지표 하나면 그것 | ✓ | `financial_values`, `score` |
| 연속 적자 평균 순위, 나머지 최소 순위 | ✓ | `pct(average=True)` |
| 백분위 식, `N`에서 insufficient 제외, 하나면 0점 | ✓ | `pct`, `ok` 마스크 |
| 대상: instrument 전체, 주식·ETF 한 순위, 유니버스 밖 제외 | ✓ | `score` |
| 총점 `min(100, 네 갈래 평균 + s_event)`, 등급 경계 위로 | ✓ 부동소수 오차 반올림까지 | `score`, `grade_of` |
| 플래그(유효 거래일 60·252) | ✓ | `price_values` `n_days` |
| `method = pct4+dil@1` | ✓ | `METHOD` |
| 페널티 상수 = `RESULT.md` | ✓ kr (0, 7.4, 13.5), us (0, 10.5, 11.9) | `DILUTION_PENALTY` |
| 건수(365일, `source_id` 고유), ETF·insufficient 비움 | ✓ | `event_counts`, `score` |
| 판정 규칙 재확인 | ✓ A: kr·us 5/5년, B: kr d1 t=2.5·d2 t=5.0, us t=12.4·10.4, C: 뒤 기간 상관 kr 0.407→0.416, us 0.6751→0.6757 | `RESULT.md` |
| 분석이 서비스 함수를 그대로 씀 | ✓ `risk_score.score`·`price_values`·`financial_values` import | `analyze.py` |

참고(결정 필요 아님): 미국은 페널티가 순위를 거의 바꾸지 않는데(+0.0005) 주식 5,506개 중 2,070개가 +10.5~11.9점을 받고 47개가 총점 100이다. 규칙("나빠지지 않음")은 통과했으므로 결함은 아니지만, 발표 때 "미국은 효과가 작다"를 함께 말해야 한다. `RESULT.md`에도 이미 적혀 있다.

## 발견

중요 4건(S2-03~06), 사소 7건. 치명은 없다.

| ID | 심각도 | 위치 | 근거 | 재현 | 담당 | 제안 |
| --- | --- | --- | --- | --- | --- | --- |
| S2-03 | 중요 | `pipelines/spark/features.py:22` `market_as_of`, `pipelines/dags/daily_kr.py`·`daily_us.py` | 명세서 2.4(일일 DAG는 장 마감 뒤), 3.1(수정주가 종가) | 12-02 11:27 KST에 `daily_kr`를 손으로 돌려 raw `005930.csv`의 12-02 행이 장중 값(거래량 7,700,224, 전날 17,916,945)이다. `market_as_of`는 거래량 > 0만 보므로 kr `as_of=2026-12-02`가 되어 예측·점수·`batch_price_daily`에 미완성 봉이 들어갔다. 18:30 정기 실행이 같은 `as_of`를 덮어 저절로 고쳐지지만, 그때까지 화면 값이 틀리고 `price_daily`는 종가가 달라진 종목 전체(거의 전 종목)의 이력을 지우고 다시 넣는다 | 지환·정훈 | `market_as_of`가 캘린더의 그날 `close_utc`가 지나지 않은 날짜를 고르지 않게 하거나(`calendar_*.csv`에 이미 있다), 손 실행에서 `trading_day`가 장 마감 전이면 건너뛰게 한다. 명세서 2.4에 "손 실행은 장 마감 뒤" 한 줄(`fix`) |
| S2-04 | 중요 | `CLAUDE.md:9,14` | `CLAUDE.md` 노션 절("작업 흐름·디렉토리 구조를 바꾸면 함께 고친다") | "현재 코드는 `pipelines/collect/`의 수집 스크립트뿐이고 나머지 폴더는 빈 뼈대다"가 남아 있다. 지금은 `pipelines/spark`·`dags`, `backend` 마이그레이션, `model/dilution`이 있다. '수집 현황'에 국내 ETF, 상장주식수(`kr_fsc`, `kis_quotes`), 미국 채권 ETF가 없다. 세션마다 읽는 문서라 Claude가 매번 잘못된 전제로 시작한다 | 정훈 | 두 문장을 현재 상태(2단계 완료: 수집→silver→gold→서비스 DB, 일일 DAG)로 고친다(`docs`) |
| S2-05 | 중요 | `pipelines/spark/risk_score.py:32` `price_values`, 명세서 3.2 | 명세서 3.2("거래정지 중인 종목도 그날까지 자료로 점수", "창은 일봉 행 기준, 거래량 0 행도 센다") | 30일 넘게 정지된 종목이 kr 93·us 7개다. 252행이 모두 같은 종가인 거래량 0 행이라 하락 갈래가 0점이 된다. us `SVA`(2019-02 정지) 3등급 42.9점, us `PC`(2025-10 정지) 2등급 37.4점, kr `016790`(2024-02 정지) 3등급. 팔 수 없는 종목이 '낮음·보통'으로 보인다. kr 정지 종목 평균은 유동성 덕에 71.8점이라 대부분은 높게 나온다 | 정훈 | 명세서 결정 필요: ① `suspended`(최근 N거래일 거래 없음) 플래그를 두고 화면에 표시, ② 하락 창을 유효 거래일로 세기, ③ 장기 정지는 insufficient처럼 점수를 비우기 중 하나. 명세서 3.2·4.2와 함께(`fix`) |
| S2-06 | 중요 | 명세서 3.2 마지막 문단, `pipelines/spark/risk_score.py` | 명세서 3.2("갈래끼리도 순위 상관이 0.8을 넘으면 하나를 뺀다") | us 2026-12-01 `s_vol`–`s_drawdown` 상관 0.897(n=4,602), kr 0.703. 미국은 두 갈래가 거의 같은 정보를 두 번 세어 총점의 절반이 변동성 하나로 정해진다 | 정훈 | 하루치라 판단 근거로 약하다. `model/`에서 과거 분기 말 시점들로 상관을 다시 재고, 0.8을 꾸준히 넘으면 명세서 규칙대로 미국에서 하나를 빼거나(`pct3+dil@1` 등 `method` 변경) 규칙을 고친 이유를 명세서에 적는다(`feature`·`model`) |
| S2-01 | 사소 | `docs/proposal.md:44,77,124` | 명세서 3.2(네 갈래 + 페널티) | `grep -n "다섯 갈래" docs/proposal.md` → 3곳 | 정훈 | 제안서는 제출본이라 고치지 않아도 된다. 발표 자료·화면 문구는 "네 갈래 + 희석성 공시 페널티"로 쓴다(`docs`, 선택) |
| S2-02 | 사소 | `docs/superpowers/specs/2026-12-01-batch-forecast-score-design.md:108-127` | 페널티 설계 7절 | 5.5절이 `s_event` 갈래·`pct5@1`로 남아 있고 대체 안내가 없다 | 정훈 | 5.5 머리에 "3.2의 이벤트 갈래는 `2026-12-02-dilution-penalty-design.md`로 대체" 한 줄(`docs`) |
| S2-07 | 사소 | `pipelines/spark/risk_score.py` `main` (`vol is None` 경로) | 설계 5.5(이 경로는 A2보다 먼저 병합되던 때를 위한 것) | `risk_score.py --as-of 2026-12-02`를 `--market` 없이 손으로 돌리면 us에도 12-02가 적용된다. vol_forecast가 없어 `s_vol`이 전부 빈 gold가 `_SUCCESS`와 함께 생기고, 적재가 그것을 us 최신으로 고른다. DAG는 늘 `--market`만 주므로 손 실행에서만 생긴다 | 정훈 | `--as-of`를 줬는데 그 시장의 vol_forecast나 그날 거래량 있는 일봉이 없으면 그 시장을 건너뛴다. A2가 병합됐으니 `vol is None` 허용을 없애는 것도 방법이다(`fix`) |
| S2-08 | 사소 | `pipelines/spark/risk_score.py` `main`, `load_service_db.py` `vol_forecast`·`risk_score` | 운영 관측성 | 예측이 빠져 `s_vol`이 빈 종목 수(오늘 kr 112, us 51)가 어디에도 찍히지 않는다. gold → DB 조인에서 빠진 행 수도 안 보인다(로더는 upserted만 찍는다). `kis_prices update`에서 종목별 실패가 있던 날 그 종목들이 조용히 세 갈래 점수를 받는다 | 지환·정훈 | risk_score 로그에 `s_vol IS NULL` 수, 로더 로그에 stg 행 수와 upserted 차이를 함께 찍는다(`fix`) |
| S2-09 | 사소 | `pipelines/collect/kr_fsc.py:34`, (기존) `kr_dart.py:47,60` | `CLAUDE.md` "키 값을 출력하지 않는다" | 키를 쿼리 파라미터로 보낸다. 연결 오류나 5xx 재시도 소진 시 requests 예외 메시지에 `serviceKey=…`가 든 URL이 실려 트레이스백·Airflow 로그에 남는다. `kr_dart.py`는 daily_kr DAG에서 돈다 | 정훈 | `requests.RequestException`을 잡아 URL을 지운 메시지로 다시 올리는 도우미 하나를 `common.py`에 두고 두 곳에서 쓴다(`fix`) |
| S2-10 | 사소 | `pipelines/collect/kr_fsc.py` `trading_days` | 명세서 3.1(캘린더가 끝나면 조용히 빠지지 않게) | 2027-07 이후 실행하면 캘린더에 날짜가 없어 아무것도 받지 않고 정상 종료한다. features·DAG는 같은 상황에서 실패한다 | 정훈 | 오늘이 캘린더 끝보다 뒤면 실패시킨다(`fix`) |
| S2-11 | 사소 | `pipelines/spark/train.py:17`, `features.py:16` | 중복 상수 | `HORIZON = 20`이 두 곳에 있다. 한쪽만 바꾸면 학습 cutoff와 정답 창이 어긋나 정답 누수가 생긴다 | 지환 | train이 `features.HORIZON`을 import한다(`MIN_TRADING_DAYS`처럼)(`refactor`) |

## 수정 카드 제안

> 점검 뒤 이 제안대로 나누지 않고, 점검 한 일로 보아 JMC-40(`fix/model-stage2-review`) 하나에서 모두 고쳤다. 결과는 아래 '수정 결과'.

카드 하나 = 브랜치 하나 = MR 하나. 같은 파일·같은 원인끼리 묶었다. 순서는 우선순위다.

| 순서 | 브랜치(안) | 담당(안) | 담는 발견 | 내용 | 카드 |
| --- | --- | --- | --- | --- | --- |
| 1 | `docs/docs-stage2-status` | 정훈 | S2-04, S2-02 (S2-01 선택) | `CLAUDE.md` 현황 두 문장, 옛 설계 5.5 대체 안내. 매 세션 전제가 틀리므로 가장 먼저, 작아서 바로 끝난다 | 없음(`docs`) |
| 2 | `fix/model-intraday-as-of` | 지환 | S2-03, S2-11 | `market_as_of`가 캘린더 `close_utc` 전인 날을 고르지 않게, 명세서 2.4·3.1 한 줄씩, 테스트 하나(장중 행이 있는 일봉 → 전날이 `as_of`). `HORIZON` import는 같은 파일 묶음이라 따로 커밋해 함께 | 있음 |
| 3 | `feature/model-suspended-stock` | 정훈 | S2-05 | 장기 거래정지 종목 처리를 명세서 3.2에서 먼저 정하고(플래그·유효 거래일 창·점수 비움 중 하나) 구현. 플래그면 `batch_risk_score`에 열이 늘어 마이그레이션과 4.2를 같은 MR에서 고치고 지환 님에게 알린다 | 있음 |
| 4 | `feature/model-branch-correlation` | 정훈 | S2-06 | `model/`에서 과거 분기 말 시점의 갈래 간 순위 상관을 시장별로 재고, 미국 vol–dd가 꾸준히 0.8을 넘으면 명세서 규칙대로 결정(`method` 변경 포함). 결과는 `model/…/RESULT.md`와 명세서 3.2 | 있음 |
| 5 | `fix/model-risk-score-guards` | 정훈 | S2-07, S2-08 | `--as-of` 손 실행 방어, `s_vol` 빈 종목 수와 gold → DB 누락 행 수 로그 | 있음 |
| 6 | `fix/collect-key-in-errors` | 정훈 | S2-09, S2-10 | 요청 예외에서 키가 든 URL 지우기(`kr_fsc`, `kr_dart`), `kr_fsc` 캘린더 끝 실패 | 있음 |

참고로 남기는 것(카드 아님): 2027년 KRX 휴장일 공지 뒤 `make_calendar.py` 다시 돌리기(12월), 희석 분석 재무 미리보기 민감도 확인(다음에 페널티를 다시 정할 때), 미국 페널티의 효과가 작다는 점(발표·화면 설명).

## 수정 결과 (JMC-40)

같은 브랜치에서 고쳤다. 확인: 테스트 spark 96·dags 20·collect 16 통과, bootstrap `features → train → predict → risk_score → load_service_db` 다시 실행(16:28~16:46 KST), 서비스 DB 조회.

| ID | 결과 | 커밋 | 확인 |
| --- | --- | --- | --- |
| S2-03 | 고침. 처음에는 `market_as_of`가 실행 시각과 `close_utc`를 비교했으나(`75c8f0c`), 장중에 받아 둔 raw를 마감 뒤에 돌리면 새어 든다는 MR 리뷰로 받을 때 거르는 방식으로 바꿨다. `kis_prices.drop_unfinished`가 받는 시각이 그날 `close_utc` 전인 봉을 저장하지 않고, `market_as_of`는 원래대로 되돌렸다. 명세서 2.4 | `4fb8a37` | `test_bar_before_close_is_dropped`(15:00 KST에 받으면 그날 봉이 빠지고 15:31이면 남는다), 20:59 `update kr_etf`에서 12-02 장중 봉이 확정값으로 바뀜 |
| S2-11 | 고침. train이 `features.HORIZON`을 import | `75c8f0c` | 테스트 통과 |
| S2-04 | 고침. `CLAUDE.md` 코드 현황(배치·DB·model 있음, frontend·flink·stream은 빈 뼈대)과 수집 현황(국내 ETF, 상장주식수, 미국 채권·현금성 ETF) | `2085f20` | |
| S2-02 | 고침. 옛 설계 5.5 머리에 페널티 설계로 대체됐다는 안내 | `2085f20` | |
| S2-05 | 고침(플래그 + 하락 창 보정). 하락 창을 유효 거래일 252일로, `batch_risk_score.suspended`(`as_of`에 거래량 있는 일봉 없음) 추가, 마이그레이션 `0003`, 명세서 3.2·4.2, `method = pct4+dil@2` | `9dc419a` | DB: 정지 종목 kr 109·us 60(점수 있음) 중 하락 0점 없음. `016790` 3→4등급(77.6), `PC` 2→4(66.7), `SVA` 3등급 유지(56.8, 2019 정지 전 창의 낙폭 41.9) |
| S2-07 | 고침. `--as-of`를 줬는데 그 시장 예측이 없으면 건너뛴다 | `e913ebb` | 코드 경로만 확인(손 실행 재현은 안 함) |
| S2-08 | 고침. risk_score 로그에 `no_vol`·`suspended`, 로더 로그에 `staged`·`unmatched` | `e913ebb` | 재실행 로그 `no_vol=112`(kr)·`51`(us), `unmatched=0` |
| S2-09 | 고침. `common.get_with_key`가 요청 예외 메시지에서 키(원문·URL 인코딩)를 가리고 원 예외를 잇지 않는다. `kr_fsc`, `kr_dart` 두 곳 | `8dad7b4` | `tests/test_common.py` |
| S2-10 | 고침. `kr_fsc.trading_days`가 오늘이 캘린더 끝보다 뒤면 실패 | `8dad7b4` | `test_trading_days_fails_past_calendar_end` |
| S2-06 | 규칙 수정, 점수 그대로(네 갈래). `model/branch_corr`에서 분기 말 39개로 다시 쟀다. 미국 가격 변동–하락 평균 0.82, 28개 시점 0.8 초과(2021 2분기부터 전부), 국내 평균 0.47. 처음엔 미국 하락을 뺐으나(`549efb8`), 빼면 총점과 이후 60거래일 낙폭의 순위 상관이 0.68 → 0.56으로 떨어져 되돌렸다(`80caed8`). 명세서 3.2 규칙에 "빼서 설명력이 떨어지면 둘 다 남기고 수치를 적는다"를 더했다 | `a4987fb`, `549efb8`, `80caed8` | `model/branch_corr/RESULT.md` |
| S2-01 | 하지 않음(범위 밖, 제안서는 제출본) | | |

**딸려 바뀐 것: 희석성 페널티.** 하락 창이 바뀌어 `model/dilution`을 다시 돌렸더니, 정지 중인 종목의 총점은 올랐는데 '이후 60거래일'이 거래량 0 행이라 낙폭 0으로 잡혀 1점당 낙폭(β)을 끌어내렸다(kr 7.4 → 9.0으로 부풀었다). 정지 중에는 이후 낙폭을 관측할 수 없어 표본에서 빼고 다시 정했다: kr `(0, 7.4, 17.3)`(2건 이상 13.5 → 17.3), us `(0, 10.5, 11.8)`. A·B·C 모두 통과. 명세서 3.2, `model/dilution/RESULT.md`.

**남은 한계.**
- (해소) 장중에 받아 둔 raw를 마감 뒤에 처리할 때 미완성 봉이 쓰이던 것, 단계마다 실행 시각으로 `as_of`를 골라 마감 시각을 걸친 손 실행에서 단계끼리 `as_of`가 갈리던 것은 `4fb8a37`에서 받을 때 거르는 방식으로 바꿔 함께 없어졌다. 이제 `as_of`는 실행 시각이 아니라 silver 일봉으로만 정해진다.
- 미국 두 가격 갈래가 겹치는 것은 그대로다. 화면에서 네 갈래 막대를 보일 때 둘이 거의 같이 움직인다는 점을 설명에 쓸지 화면 작업(3단계)에서 정한다.

