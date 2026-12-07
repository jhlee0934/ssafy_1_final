# 4단계 종합 점검 보고서

- 기준 커밋: develop `54408a2`, 수정 브랜치 `fix/backend-stage4-check`
- 점검일: 2026-12-07
- 계획서: `docs/superpowers/plans/2026-12-07-stage4-check.md` (결정 D1~D21)

## 항목 표

| # | 카드 | 내용 | Task | 결정 | 결과 | 커밋 | 담당 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 48 | 후보가 같은 as_of 군집의 부분집합인지 검사 | 4 | | 고쳐짐: `orphan_candidates`가 0이 아니면 적재 전 멈춤, 명세서 2.5 | 85e7301 | 정훈 |
| 2 | 48 | `_gold_as_of`를 common으로 | 4 | | 고쳐짐: `common.gold_as_of`, risk_score·cluster_candidates·load_service_db가 씀 | 85e7301 | 정훈 |
| 3 | 48 | `cluster` 태스크 재시도 0 | 2 | D1 | 고쳐짐: `cluster`만 retries 0(monthly_cluster·bootstrap), 명세서 2.4 예외 | 6626f79 | 정훈 |
| 4 | 48·54 | 폐쇄형 펀드·BDC 제외, 업종 없는 주식 묶음 | 4·6 | D2·D3 | 고쳐짐: SIC 6726이 데이터에 없어 미국 `industry_code` 빈 값(380종목) 제외로 바꿈. 업종 없는 주식은 `{market}-solo-{종목}` 묶음 | 85e7301·6fb40c9 | 정훈·지환 |
| 5 | 48 | 큐레이션 `suspended` 거르기 | — | | 고쳐짐(16d6ac8) | | 지환 |
| 6 | 48 | `monthly_train` 요일 | 2 | D20 | 첫 토요일 유지, bootstrap 주석 6단계→7단계 | 6626f79 | 정훈 |
| 7 | 50 | 시장마다 as_of가 다를 때 묶음 읽기 | 6 | D4 | 고쳐짐: 두 시장 공통 cluster@2 날만 쓰고 없으면 대체 묶음, 명세서 4.3 | 6fb40c9 | 지환 |
| 8 | 50·54 | 군집 기준일 캐시와 트리 어긋남 | 6 | | 고쳐짐: `market.tree.cluster_as_of()` 캐시 하나를 트리·evaluate·큐레이션이 함께 읽음 | 6fb40c9 | 지환·정훈 |
| 9 | 52 | 조정안 새 원화 현금 행 | 7 | D5 | 고쳐짐: 새 현금 행으로 5행이 되면 자산 한도까지 보고 다시 계산, 명세서 3.6 | feb553c | 지환 |
| 10 | 53 | 조정안 → 큐레이션 안내·재호출 | 14 | D17 | 문구 `PROPOSAL_TO_CURATION_NOTE`와 명세서 5.3의 7·8번(표가 바뀌면 큐레이션 재호출, `empty_reason` 표시). 화면 연결은 6단계 카드 | e0d117e | 지환 |
| 11 | 54 | 의미 검사 목표 미달·LLM 판정 | 14 | D18 | 명세서 3.5의 4번: 목표 미달로 채택, LLM 판정은 API 키가 생기면 | e0d117e | 정훈 |
| 12a | 54 | 금요일 휴장 주 | 4 | D16 | 명세서 3.5에 앞 주 금요일로 간다고 적음 | 85e7301 | 정훈 |
| 12b | 54 | driver 메모리 | 2 | | 고쳐짐: `spark_submit(conf=)`, 군집 잡에 4g | 6626f79 | 정훈 |
| 12c | 54 | ADR 참조표가 비면 조용히 제외가 꺼짐 | 4 | | 고쳐짐: `adr_symbols`가 빈 표면 ValueError | 85e7301 | 정훈 |
| 12d | 54 | 트리 캐시 중간 상태 | — | | 고쳐짐(56e56fb) | | 정훈 |
| 12e | 54 | 약칭 끝의 `&` | 4 | | 고쳐짐: `short_name`이 끝 `&` 제거 | 85e7301 | 정훈 |
| 12f | 54 | 군집 번호 승계 | 14 | D19 | 미룸: 합동 군집 설계 6절에 이유(중심 종목 63% 교체, 화면은 한 달치만) | e0d117e | 정훈 |
| 12g | 54 | 실험 티커 `"NA"` | 14 | | 고쳐짐: `load_panel`이 빈 칸만 결측으로 읽음 | f0c8a86 | 정훈 |
| 12h | 54 | 실험 상수 위치 | 4 | | 고쳐짐: 일별 군집 상수를 `model/cluster_eval/analyze.py`로 옮김 | 85e7301 | 정훈 |
| 13 | 54 | 역분할과 과거 시가총액 | 10 | D14 | 고쳐짐: 기준점과 날짜 사이에 하루 3배 넘는 종가 점프가 있으면 그 기준점을 쓰지 않고, 앞뒤가 다 막히면 비움. 명세서 2.5 | 5ad04d3 | 정훈 |
| 14 | 55 | 추천 설계 9절 질문 | — | | 고쳐짐(설계 9절, copy.js) | | 정훈 |
| 15 | 55 | 추천이 중소형주로 채워지는지 | 13 | | 측정: 포트폴리오 5 × 투자성향 3의 카드 66장 중 자기 시장 1,000위 밖 23장(35%). 판정선(절반) 아래라 시가총액 하한은 넣지 않음 | 224bfd9 | 정훈 |
| 16 | 56 | 국내 가치 갈래 반영 | 8 | D11·D12 | 고쳐짐: 국내 s_value(업종 안 E/P·B/M), 총점 네 갈래 rec4@1, 가치 비중 1, 국내 branches 4개·미국 3개, 마이그레이션 0009 | 8e6c638 | 지환 |
| 17 | 56 | 수급 기준일 당일 값 | 2 | D21 | 서비스에 쓰지 않아 실험 코드는 두고 `daily_kr` 매일 수집 삭제, 명세서 2.2 | a7eff03 | 지환 |
| 18 | 56 | 설계 9절 수급 결과 한 줄 | 14 | | 가치·수급 설계 9절에 '기준 2 미달(+0.78 → +0.69%p)로 넣지 않음, 매일 수집도 뺌' | e0d117e | 지환 |
| 19 | 57 | 하위 군집 제외 비중 기준 | 7 | D6 | 고쳐짐: `held_exclusions`(위험 기여 ≥ 군집 한도 × 0.5), 명세서 3.5 큐레이션 1번 | feb553c | 정훈 |
| 20 | 57 | 미국 실적 갈래 공백 | 9 | D13 | 고쳐짐: 세전이익·수익 태그 추가, 연간 손익 silver `financial_fy`와 연간 TTM, XOM CIK 별칭. 줄어든 비율은 Task 12. 재실행 뒤 남은 공백으로 지분법 앞 세전이익·은행 순영업수익 태그와 16주 4분기 TTM(245일 하한)을 더함 | 1de4906·e932a2b | 정훈 |
| 21 | 57 | 100개 상한, 목표 초과+현금, 현금만 끊김 | 7 | D7~D9 | 고쳐짐: `select(max_tries)`가 계산한 수를 셈, 응답 `empty_reason`·`EMPTY_REASON` 문구, 넣은 뒤 위험 묶음 2개 이하면 묶음·자산 한도 생략 | feb553c | 정훈 |
| 22 | 58 | 심리 지수 견고성 | 11 | D15 | 고쳐짐: gold에서 빠진 날짜를 서비스 표에서 지움(gold가 비면 안 지움), DAG 상류를 risk_score로. KOSPI가 늦으면 국내 행이 없다는 결과는 코드 그대로 두고 명세서 3.10에 적음. 이동 평균은 pandas 기본이 이미 전체 창이라 바꿀 것 없음 | 6f38729 | 지환 |
| 23 | 58 | 실적 빈 종목 총점 왜곡 | 8 | D10 | 고쳐짐: 실적이 비면 실적 비중 1(F=0 예시 64.0), 명세서 3.9 | 8e6c638 | 지환 |
| 24 | 58 | 비중 조정 백테스트 | 13 | | 측정: 심리 지수 비중이 국내 +1.08 → +1.20%p, 미국 +0.71 → +0.50%p(낙폭은 두 시장 모두 줄어듦). 미국은 0.21%p 나빠졌지만 판정(두 시장 모두 0.1%p 넘게 나쁠 때만 끌지 묻기)에 걸리지 않고 낙폭은 두 시장 모두 줄어 비중 조정 유지 | 224bfd9 | 지환 |
| 25 | 설계 | `cluster@1` 흔적 정리 | 3~6·14 | | HDFS·DB 삭제(Task 3), Spark 호환 분기 삭제(85e7301), Django(6fb40c9), 설계 문서 정리 완료 표시(e0d117e) | 85e7301·6fb40c9·e0d117e | 정훈 |
| 26 | 설계 | 추천 총점 시장 간 분포 실측 | 13 | | 측정: 116개월 평균 \|p90 차이\| 1.5점, 표준편차 비 0.93(가중 1.3점·0.96). 판정선 안이라 총점 하나로 줄 세우기 유지 | 224bfd9 | 정훈 |

## 실행 기록

**Task 1 (기준선, 12/07)** 카드 JMC(4단계 종합 점검), 브랜치 `fix/backend-stage4-check`. airflow 이미지 재빌드(scipy), batch·service 스택 기동, `market` 마이그레이션 0008까지 적용됨.

| 묶음 | 결과 |
| --- | --- |
| Spark `pytest tests` | 229 passed |
| DAG `pytest tests` | 30 passed |
| collect `pytest tests` | 27 passed |
| Django `manage.py test` | 297 OK |
| 프론트 `npm test` | 69 pass, 0 fail |
| `airflow dags list-import-errors` | 없음 |

시작 전 DB: 군집은 두 시장 모두 `cluster@1` 2026-12-01(kr 2,088행, us 2,754행). 추천 점수 최신 as_of kr 2026-12-02(2,462행, 실적 빈 비율 12.8%), us 2026-12-01(5,448행, 56.5%). 위험 등급 kr 1~5 = 24/637/1,120/566/230(빈 16), us = 94/1,696/1,694/1,143/897(빈 98). `batch_market_sentiment`는 비어 있다(로컬에서 지수 배치를 돌린 적 없음, Task 12에서 채운다).

**Task 3 (cluster@1 데이터 삭제, 사용자 확인 뒤)** HDFS `gold/cluster/as_of=2026-11-02`·`2026-12-01`, `gold/cluster_candidate/as_of=2026-12-01`, `gold/cluster_eval/as_of=2026-11-02`·`2026-12-01`(모두 `cluster@1`)과 DB `batch_cluster` 4,842행·`batch_cluster_candidate` 3,120행을 지웠다. `batch_cluster_meta`는 원래 비어 있었다.

**Task 5 (cluster@2 적재)** `monthly_cluster`를 세 번 돌렸다. 처음 두 번은 군집 계산은 끝났지만 트리 노드를 gold에 쓸 때 Spark pickle이 numpy 스칼라(np.float64, np.str_)를 받지 못해 멈췄다(d95af7f, ddc0949로 고침). 세 번째에 `cluster → cluster_candidates → load_cluster`가 모두 성공했다. 두 시장 모두 `cluster@2` 2026-11-27 한 날, kr 1,855행·us 3,463행, 하위 군집 kr 53·us 54, 상위 군집 20(상위 없는 행 0), ID는 모두 `g-`. 트리 노드 103(parent 20, industry 40, theme 14, sector 29), 후보 kr 512·us 1,442, 역할 hub 54·core 2,573·weak 2,691. 업종 없는 미국 종목 중 군집에 든 것은 14개다.

**Task 7 (큐레이션, 중립형)** 설계 8절의 두 포트폴리오와 '삼성전자 10주 + 원화 100만 원'의 카드를 고치기 전과 뒤에 뽑았다. 두 포트폴리오는 보유 하위 군집이 모두 한도 절반 이상이라 카드가 같고, 카드가 없던 세 번째에 `empty_reason: cash_first`가 붙는다.

고치기 전:

| 포트폴리오 | σ 전 | 카드 (이름 · 묶음 업종 · 추천 점수 · 수량 · σ 후) | 빈 사유 | 시간 |
| --- | --- | --- | --- | --- |
| A | 38.3% | (주)파수에이아이(IT·소프트웨어 · 87.8 · 191주 · 37.8%), International Seaways, Inc. Common Stock (운송 · 87.5 · 11주 · 37.9%), CareDx, Inc. - Common Stock(헬스케어 · 86.4 · 15주 · 37.9%), Crocs, Inc. - Common Stock(경기소비재 · 85.4 · 7주 · 37.6%), (주)에프앤가이드(경기소비재 · 84.7 · 106주 · 38.0%) | - | 0.6초 |
| 국내 대형주 | 26.3% | Kiniksa Pharmaceuticals International, plc - Class A Ordinary Shares(헬스케어 · 83.7 · 10주 · 26.1%), SharkNinja, Inc. Ordinary Shares(경기소비재 · 82.7 · 4주 · 26.1%), Riley Exploration Permian, Inc. Common Stock(에너지 · 82.3 · 25주 · 25.9%), Stagwell Inc. - Class A Common Stock(산업재 · 76.2 · 87주 · 26.2%), Concentra Group Holdings Parent, Inc. Common Stock(필수소비재 · 75.6 · 24주 · 25.7%) | - | 1.4초 |
| 삼성전자+현금 | 37.9% | 없음 | - | 0.4초 |

고친 뒤:

| 포트폴리오 | σ 전 | 카드 | 빈 사유 | 시간 |
| --- | --- | --- | --- | --- |
| A | 38.3% | (주)파수에이아이(IT·소프트웨어 · 87.8 · 191주 · 37.8%), International Seaways, Inc. Common Stock (운송 · 87.5 · 11주 · 37.9%), CareDx, Inc. - Common Stock(헬스케어 · 86.4 · 15주 · 37.9%), Crocs, Inc. - Common Stock(경기소비재 · 85.4 · 7주 · 37.6%), (주)에프앤가이드(경기소비재 · 84.7 · 106주 · 38.0%) | None | 0.3초 |
| 국내 대형주 | 26.3% | Kiniksa Pharmaceuticals International, plc - Class A Ordinary Shares(헬스케어 · 83.7 · 10주 · 26.1%), SharkNinja, Inc. Ordinary Shares(경기소비재 · 82.7 · 4주 · 26.1%), Riley Exploration Permian, Inc. Common Stock(에너지 · 82.3 · 25주 · 25.9%), Stagwell Inc. - Class A Common Stock(산업재 · 76.2 · 87주 · 26.2%), Concentra Group Holdings Parent, Inc. Common Stock(필수소비재 · 75.6 · 24주 · 25.7%) | None | 0.7초 |
| 삼성전자+현금 | 37.9% | 없음 | cash_first | 0.6초 |

**Task 9 (미국 실적 공백, 고치기 전)** 미국 추천 2026-12-01: 5,448종목 중 `s_earnings`가 빈 종목 56.5%(총점 빈 종목 9.5%). 시가총액 상위 100 가운데 44개가 비었다: TSM, LLY, SPCX, JPM, BRK.B, XOM, JNJ, ASML, CVX, BRK.A, GE, MRK, BAC, HSBC, AZN, MS, NVS, RY, TM, GS, WFC, CRWD, IBM, SAP, MUFG, AXP, KLAC, C, TD, TTE, PEP, NEE, WELL, DE, SAN, COP, SCHW, PFE, TJX, HDB, CB, UBS, ETN, NVO. 원인은 셋이다. (1) 은행·보험·제약·에너지 다수는 `OperatingIncomeLoss` 태그가 없다(JPM·LLY·XOM 등) → 세전이익 태그를 맨 뒤 순위로 더했다. (2) 20-F 발행사(TSM·ASML·NVS 등)는 분기 손익을 XBRL로 내지 않고, silver `financial_q`는 연간 손익을 4분기 계산에만 쓰고 남기지 않았다 → 연간 손익 표 `financial_fy`(미국)를 새로 두고 추천 실적 갈래만 연간 값으로 채운다. (3) XOM은 2025년 지주회사 전환으로 CIK가 바뀌어(0000034088 → 0002115436) 새 CIK에 2025-06 이후만 있다 → `sec_cik_alias.csv`로 옛 CIK 기간을 채운다. `facts_major`는 로컬 companyfacts.zip(2026-11-08)에서 다시 뽑았다(네트워크 호출 없음).

**Task 10 (가격 점프)** silver `price_daily`에서 하루 종가가 3배 넘게 오르내린 날(`|ln(close_t/close_t−1)| ≥ ln 3`): 국내 14건(14종목, 최근 2년 12건. 001470 2026-09-01 ×16.8, 145210 ×10 등), 미국 772건(486종목, 최근 2년 417건. JEM ×7.6, PSIG ×9.6 등). 미국은 소형주 역분할이 대부분이다. 고친 뒤에는 점프를 건너는 날의 시가총액이 비고, 앞 기준점이 막히면 뒤 기준점을 쓴다. 비워진 PER·PBR 수는 Task 12 재실행 뒤 적는다.

**Task 12 (배치 재실행)** 수집(KIS)은 돌리지 않고 미국 `raw_upload`부터, 국내 `silver`부터 일일 DAG 태스크를 `airflow tasks test`로 차례로 돌렸다(미국 12분, 국내 8분, 모두 성공). 첫 재실행 뒤 미국 실적 빈 비율은 56.5% → 37.1%, 시가총액 상위 100의 빈칸은 44 → 24였다. 남은 대형주를 보니 CVX·DE·WELL은 `...MinorityInterestAndIncomeLossFromEquityMethodInvestments` 세전이익 태그를, JPM은 매출에 `RevenuesNetOfInterestExpense`를 썼고, PEP는 12·12·12·16주 달력이라 16주 4분기가 첫 분기인 창의 첫째·넷째 분기 끝 차이가 252일로 TTM 하한(260일)에 걸렸다. 셋을 고치고(e932a2b, `facts_major` 다시 추출) 미국 전체와 국내 재무 태스크를 다시 돌렸다.

| 확인 | 시작 전 | 재실행 뒤 |
| --- | --- | --- |
| 미국 `s_earnings` 빈 비율 | 56.5% | 36.5% |
| 미국 시가총액 상위 100의 실적 빈칸 | 44 | 17 |
| 국내 `s_value` 채움 / 미국 | — | 98.9% / 0% |
| 국내 `s_earnings` 빈 비율 | 12.8% | 12.8% |
| 위험 등급 kr 1~5(빈) | 24/637/1,120/566/230(16) | 같음 |
| 위험 등급 us 1~5(빈) | 94/1,696/1,694/1,143/897(98) | 87/1,714/1,677/1,143/903(98) |
| 심리 지수 최신일·행 수 | 없음 | kr 2026-12-02 2,483행, us 2026-12-01 2,375행(중복 날짜 0) |

미국 위험 등급은 어느 등급도 1%p 넘게 바뀌지 않았다(재무 갈래 `s_financial`이 세전이익 대체로 일부 채워진 결과). 남은 미국 대형주 17개는 TSM·ASML·HSBC·NVS·RY·TM·SAP·MUFG·TD·TTE·SAN·HDB·UBS·NVO(외국 발행사: 자국 통화로만 낸 연도, IFRS 매출 태그 차이), XOM(CIK 전환기 2025-12·2026-03 분기 손익 빈칸), WELL(2025 연간 세전이익 빈칸), SPCX(상장 1년 미만)다. 가격 점프 수정(Task 10)으로 최신일 시가총액이 비게 된 종목은 미국 JEM 하나다(국내 0, 값이 바뀐 종목 0).

## 측정

**시장 간 총점 분포** (Task 13, `model/recommend_backtest/market_spread.py`, 백테스트 월별 표본 116개월, 거래대금 50 이상): 국내/미국 p95 73.6/75.6, p90 69.9/70.9, 표준편차 13.2/14.3. 평균 |p90 차이| 1.5점, 표준편차 비 0.93으로 판정선(3점, 0.8~1.25) 안이다. 심리 지수 비중을 적용해도 1.3점·0.96. 큐레이션 순서는 그대로 둔다(Step 2 하지 않음).

**비중 조정 백테스트** (`backtest.py --weighted`): 상위 20% − 모집단 수익률이 국내 균등 +1.08%p → 가중 +1.20%p, 미국 +0.71%p → +0.50%p. 낙폭 차이는 국내 +0.23 → −0.33%p, 미국 +0.06 → −0.31%p. 상세는 `model/recommend_backtest/RESULT.md`.

**큐레이션 카드의 시가총액 순위** (최신일 `fundamentals.market_caps` 순위, 투자성향 셋을 합침):

| 포트폴리오 | σ 전 | 1,000위 밖 카드 / 전체 |
| --- | --- | --- |
| 설계 8절 A | 38.3% | 4 / 11 |
| 국내 대형주 | 26.3% | 5 / 10 (안정형은 `cash_first`로 0장) |
| AAPL·MSFT·NVDA 각 10 + 원화 100만 | 23.2% | 7 / 15 |
| 원화 1,000만만 | 0% | 3 / 15 |
| 채권 ETF 위주 | 5.1% | 4 / 15 |

전체 66장 중 23장(35%)이 자기 시장 1,000위 밖이다. 카드 66장 중 45장(68%)이 미국 종목이다. 총점 분포 차이는 작아, 거래대금 50 이상 미국 후보가 국내의 두 배 넘는 효과로 본다.

## 종단 확인

명세서 6장 4단계 완료 기준 "한도를 넘는 포트폴리오에서 조정안과 추천 결과가 API로 나온다"를 확인했다(Task 15). 시험 계정은 `.env`의 `E2E_TEST_*`·`E2E_BROWSER_*`(커밋하지 않음).

| 호출 | 결과 |
| --- | --- |
| `GET /api/health` | 200 |
| `GET /api/instruments?market=kr`, `?market=us&sort=value` | 200, 200(미국 첫 행 NVDA의 `recommend`에 `branches` 등 6개 키. 국내 첫 행 001470은 추천 점수가 없는 종목이라 비어 있음) |
| `GET /api/instruments/kr/005930`, `/us/AAPL` | 200, `recommend.branches` 4개(trend·momentum·earnings·value)·3개, `forecast.sigma_ann` 0.571·0.224 |
| `GET /api/clusters/tree` | 200, `as_of` 2026-11-27 |
| `GET /api/market/sentiment` | 200, kr `fear`, us `extreme_fear` |
| A(삼성전자 10, SK하이닉스 3, AAPL 5, NVDA 5, 원화 100만, 중립형) | evaluate σ 38.3%·경고 3, proposal 단계 2·남은 초과 3(`cluster_over_limit` 포함), curation 카드 5장 모두 `g-` 묶음·`new`, `over_target` |
| 삼성전자 10 + 원화 100만 | curation 0장, `empty_reason: cash_first` |

**처음 실행에서 어긋난 것**: 삼성전자 갈래가 3개였고 '삼성전자+현금'의 `empty_reason`이 비어 있었다. 원인은 코드가 아니라 backend 컨테이너가 Task 7·8 커밋(11:17·11:26) 전인 10:48에 떠서 옛 코드로 돌고 있던 것이다(daphne는 코드가 바뀌어도 다시 읽지 않는다). `docker compose restart backend` 뒤 두 값 모두 기대대로 나왔다. backend 코드를 바꾼 뒤에는 컨테이너를 다시 띄워야 한다.

**화면** (내장 브라우저, `http://localhost:5173`): 가입(중립형) → 주 화면에서 삼성전자 10주·원화 100만 원 입력 → 재계산(σ 37.9%, 경고 2, 집중 진단 막대) → 조정안 보기 → '편집 표에 반영'(σ 11.4%) → 종목 목록(두 시장 8,215개) → 005930·AAPL 대시보드(위험 점수·200일선·가격 수준·공시) → 내 정보. 깨진 영역은 없고, 콘솔 오류는 로그인 전 `/api/auth/me`의 403(정상 응답)뿐이다.

## 최종 리뷰

브랜치 전체 리뷰(54408a2..224bfd9)는 Critical 0, Important 1, Minor 8이었다.

**Important: 큐레이션 최악 지연.** 시도 상한을 계산한 후보 수로 바꾼 뒤(D7) 1회차가 보유 가지 후보를 건너뛰면서 시도가 수백 위치에 흩어졌는데, 후보는 위치대로 10개씩 읽었다. 그래서 묶음 읽기가 많게는 73번까지 늘었다. 실데이터(삼성전자 10주 + 상위 군집 k개의 hub 1주씩 + 원화 100만 원)로 잰 값:

| k | 카드 | 고치기 전 묶음 읽기·시간 | 고친 뒤 |
| --- | --- | --- | --- |
| 5 | 1 | 22번 · 2.1초 | 14번 · 1.3초 |
| 10 | 0 (`cash_first`) | 28번 · 2.1초 | 10번 · 1.1초 |
| 15 | 0 (`cash_first`) | 73번 · 7.0초 | 10번 · 1.1초 |
| 19 | 0 (`cash_first`) | 58번 · 4.3초 | 11번 · 1.3초 |

보유 가지 후보와 그 밖 후보를 따로 묶어 읽게 고쳤다(c870301, 명세서 3.5 큐레이션 6번 df3a14f). k = 0·1·3·5·10·15·19와 투자성향 셋, 21개 조합 모두 묶음 읽기 14번·1.3초 이하이고 카드 수는 그대로다.

**Minor(미룸)**:
- `market_spread.py --weighted`가 한 달 앞의 심리 지수를 쓴다. 판정 여유(1.3 대 3)가 커서 결론은 같을 것으로 본다.
- 묶음 2개 이하면 한도를 생략하는 근거(D9)가 공격형 군집 한도 0.6에는 맞지 않는다.
- 조정안 두 번째 계획에서 현금이 0이 되면 4행인데 자산 한도 경고가 남을 수 있다.
- 심리 지수 DELETE가 손으로 돌린 `--as-of` 뒤 이후 날짜 행을 지운다. 다음 정기 회차가 되살린다.
- 헤더만 남은 `sec_cik_alias.csv`면 silver가 스키마를 추론하지 못한다.
- `market_caps` 기준점 종가가 0이면 `_k`와 `_kj`의 짝이 어긋난다.
- 세전이익 대체 태그로 TTM과 1년 전 값의 정의가 섞여 성장률이 틀어질 수 있다.
- 스타일 세 곳.


## 최종 테스트

| 묶음 | 결과 |
| --- | --- |
| Spark `pytest tests` | 248 passed |
| DAG `pytest tests` | 33 passed |
| collect `pytest tests` | 29 passed |
| `model/cluster_eval` · `recommend_value` · `recommend_backtest` | 36 · 17 · 12 passed |
| Django `manage.py test` | 311 OK |
| 프론트 `npm test` | 70 pass, 0 fail |
| `airflow dags list-import-errors` | 없음 |

## 지환이 볼 커밋

지환 담당 항목(4·7·8·9·10·16·17·18·22·23·24)을 고친 커밋이다. 나머지는 정훈 담당이다.

| 커밋 | 항목 | 볼 곳 |
| --- | --- | --- |
| a7eff03 | 17 | `daily_kr` 수급 매일 수집 삭제 |
| 6fb40c9 | 4·7·8 | 군집 기준일 공용 캐시, 두 시장 공통 cluster@2 날, 업종 없는 주식 묶음 |
| feb553c | 9 (21·19 함께) | 조정안 새 현금 행, 큐레이션 `held_exclusions`·`empty_reason` |
| 8e6c638 | 16·23 | 국내 가치 갈래 rec4@1, 실적 빈 종목 비중, 마이그레이션 0009 |
| 6f38729 | 22 | 심리 지수 옛 행 삭제, DAG 상류 순서 |
| e0d117e | 10·18 | `PROPOSAL_TO_CURATION_NOTE`, 명세서 5.3, 가치·수급 설계 9절 |
| 224bfd9 | 24 | `backtest.py --weighted`, RESULT.md |


## 6단계로 넘긴 것

- 주 화면 큐레이션 카드 연결: 조정안 아래 안내 문구(`PROPOSAL_TO_CURATION_NOTE`), 편집 표가 바뀌면 큐레이션 다시 부르기, `empty_reason`이면 `EMPTY_REASON` 문구, 미국 종목 3갈래 안내(명세서 5.3 7·8항). 새 카드 대신 같은 화면 카드 **JMC-66**(주 화면 완성, 6 프론트 완성)의 대략 계획 5번에 덧붙였다.
