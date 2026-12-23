# 4단계(진단·조정안) 카드 분할표

명세서 6장 4단계를 카드 여섯 장으로 나누고, 카드끼리 맞물리는 자리를 '약속'으로 정한다. 카드마다 계획서는 담당자가 시작할 때 따로 쓰고, 그 계획서의 `Spec:` 줄에 이 문서의 약속 번호를 적는다. API 응답 모양과 표 규칙의 기준은 명세서(4.2·4.3)이고, 이 문서는 그 절을 가리키며 카드 사이 역할 분담만 더한다. 약속을 바꿀 때는 명세서를 고치고 세션 로그에 결정으로 남겨 영향을 받는 카드에 알린다.

- 완료 기준(명세서 6장): 한도를 넘는 포트폴리오에서 조정안과 큐레이션이 나온다.
- 근거: 명세서 2.4(`monthly_cluster`), 2.5(`cluster.py`, `cluster_candidates.py`), 3.4, 3.5, 3.6, 4.2, 4.3, 5.3의 6~8번, 5.5(`<Disclaimer>`).
- 3단계 카드 분할표는 develop에 올라오지 않아 계획서마다 약속을 옮겨 적어야 했다. 이 문서는 카드를 시작하기 전에 develop에 둔다.

## 카드

작업 순서와 선행 관계: ![4단계 작업 순서](2026-12-04-stage4-flow.png)

| 카드 | 담당 | 브랜치(예정) | 영역 | 하는 일 | 먼저 |
| --- | --- | --- | --- | --- | --- |
| S4-1 군집 배치 | 정훈 | `feature/model-cluster` | 수집·ML | `cluster.py`(3.5 군집 1~5·8번. 6번 대체 묶음은 Django 몫), `cluster_candidates.py`, `load_service_db`에 두 표 추가, `monthly_cluster` DAG, `batch_cluster*.cluster_id`를 문자열로 바꾸는 마이그레이션(약속 1) | 없음 |
| S4-2 군집·업종 비교 실험 | 정훈 | `feature/model-cluster-eval` | ML | `model/`에서 3.5의 7번 비교(무작위·업종·군집, 국내·미국, 위기 구간 따로). 채택 여부를 표로 남긴다 | S4-1의 잔차·군집 함수 |
| S4-3 evaluate 군집 반영 | 지환 | `feature/backend-cluster-groups` | 백엔드 | 시장별 최신 `batch_cluster`를 읽어 자산을 묶는 함수(약속 2). evaluate가 이 함수를 쓰고, S4-4·S4-6도 같은 함수를 쓴다. 명세서 4.3 | 없음(군집이 없으면 대체 묶음으로 동작) |
| S4-4 큐레이션 API·화면 | 정훈 | `feature/backend-curation` | 백엔드·프론트 | `POST /portfolio/curation`(3.5 큐레이션, 약속 4)과 주 화면 5.3의 8번 큐레이션 카드·'넣어 보기', 명세서 4.3 | S4-3(묶음 읽기), S4-1(실제 후보로 확인하고 마치려면) |
| S4-5 집중 진단·조정안 화면 | 지환 | `feature/frontend-diagnosis` | 프론트 | 5.3의 6번 집중 진단 막대, 7번 조정안 표와 '편집 표에 반영' | S4-6(약속 3의 응답 모양으로 목 데이터로 먼저 시작 가능) |
| S4-6 조정안 API | 지환 | `feature/backend-proposal` | 백엔드 | `POST /portfolio/proposal`(3.6, 약속 3), 명세서 4.3 | S4-3 |

- 담당은 기능별로 나눈다. 정훈은 군집을 만들고(S4-1·2) 그 후보를 쓰는 큐레이션을 API부터 화면까지(S4-4), 지환은 묶음 읽기와 조정안을 API부터 화면까지(S4-3·5·6) 맡는다.
- 주 화면(`frontend/src/views`, `stores/portfolio.js`)을 S4-4와 S4-5가 함께 고친다. 큐레이션 영역은 별도 컴포넌트로 두고, `<Disclaimer>` 컴포넌트는 먼저 시작하는 쪽이 만들고 다른 쪽은 가져다 쓴다.
- S4-4·S4-5·S4-6은 약속의 응답 모양만 있으면 S4-1을 기다리지 않고 시작할 수 있다. 군집 표가 비어 있는 동안 evaluate·proposal은 3단계 대체 묶음으로, curation은 빈 목록으로 동작한다.

## 약속

**약속 1. 묶음 ID와 배치 표**

- `cluster_id`는 문자열 `"{market}-{번호}"`(예: `"kr-7"`)다. 명세서 3.5의 5번과 evaluate 응답 예시가 이미 문자열이고, 3단계 대체 묶음(`"kr-sector-반도체"`, `"asset-bond"`)도 문자열이라 화면은 그대로 받는다.
- 지금 `backend/market/models.py`의 `Cluster.cluster_id`·`ClusterCandidate.cluster_id`는 `IntegerField`다. S4-1이 `CharField(max_length=60)`로 바꾸는 마이그레이션을 넣는다(두 표 모두 비어 있다).
- `batch_cluster`에는 군집 대상(3.5의 1번) 중 응집도 기준(3.5의 5번)을 넘는 군집의 종목만 넣는다. 대상에서 빠지거나 기준에 못 미친 종목의 대체 묶음은 Django가 붙인다(약속 2).
- S4-2 결과 군집이 업종보다 낫지 않으면, `cluster.py`가 같은 표에 업종 묶음(`"{market}-sector-{업종}"`, `method`는 `sector@1`)을 쓴다. 표 구조와 Django 코드는 바뀌지 않는다(명세서 3.5의 7번).
- `cluster@1`이면 `cluster_name`은 3.5의 5번 형식(가장 많은 업종 · 거래대금 상위 3종목)이고 비우지 않는다. 비면 화면(`copy.js`의 `groupName`)이 '기타'로 보인다. `sector@1`이면 이름은 업종명이다(명세서 4.2).
- `batch_cluster_candidate`는 군집마다 `rank` 1~10이고, 같은 `as_of`의 `batch_cluster`와 짝을 이룬다.

**약속 2. 묶음 읽기** (명세서 4.3 evaluate 마지막 항목)

- 시장마다 최신 `batch_cluster`를 읽고, 없는 자산은 3단계 대체 묶음(`backend/risk/groups.py`의 `fallback_group`)을 쓴다. `method` 규칙도 명세서 4.3에 있다.
- 묶음 읽기는 한 함수(S4-3)에 두고 evaluate·proposal·curation이 함께 쓴다. 세 API가 같은 보유 목록에 같은 `cluster_id`를 붙여야 화면의 경고·진단·조정안·큐레이션이 서로 맞는다.

**약속 3. `POST /portfolio/proposal`** (명세서 3.6, 4.3)

- 응답 모양, `steps`·`remaining`, 수량 정수 내림과 원화 현금 처리는 명세서 4.3을 따른다.
- 화면(S4-5)은 경고가 있을 때만 버튼을 켜고, '편집 표에 반영'은 `quantity_after`만 편집 표에 옮긴다.

**약속 4. `POST /portfolio/curation`** (명세서 3.5 큐레이션, 4.3)

- 응답 모양, 정렬, `quantity` 계산은 명세서 4.3을 따른다.
- 추천 이유 문장은 화면이 숫자로 만든다. 매수 권유나 '저평가' 같은 판정 문구는 쓰지 않는다(`CLAUDE.md`).

## 열린 질문

- 군집 대상 252거래일에 KOSPI 지수(ECOS `kospi`)와 SPY(KIS 미국 ETF)가 모두 있는지 S4-1이 먼저 확인한다. → 확인했다(12-04): SPY는 빠진 날이 없고, ECOS `kospi`는 KIS 일봉보다 하루 늦게 올라온 날이 있어 군집 창을 지수 마지막 날에서 끝낸다(명세서 3.5의 1번).
- 조정안 반영 뒤 저장할 때 `PUT /portfolio`의 `from_proposal: true`는 S4-5가 붙인다(스냅숏 표시, 명세서 4.3).
