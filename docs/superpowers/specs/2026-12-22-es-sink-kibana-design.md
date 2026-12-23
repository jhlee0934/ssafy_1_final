# ES 싱크·Kibana 대시보드 설계 (JMC-70)

## 목적

실시간 이벤트(`user.event`·`alert.event`·`disclosure.new`·`price.stat`)와 Airflow 태스크 실행을 ES에 쌓고, Kibana 개발자 대시보드 넷(수집 실패율, 처리 지연, 급변·손절선 감지 건수, 사용자 활동)을 채운다. 명세서 6장 7단계 완료 기준 "Kibana 대시보드가 채워진다"를 맞추고 시연에서 운영 관점을 보여 주는 것이 목적이다.

- 목표: 위 네 대시보드가 실제 데이터로 채워지고, 저장소의 파일만으로 다시 만들어진다.
- 하지 않는 것: 사용자 화면에 Kibana를 붙이기, 운영 오버레이(`docker-compose.prod.yml`)로 Kibana를 바깥에 공개하기, 피드의 누른 횟수(4.4 `clicks`)를 `user-event` 색인으로 바꾸기, 수집 스크립트가 `rows=N`을 찍도록 고치기.
- 실패로 보는 것: 싱크나 콜백이 멈추거나 느려져 기존 서비스(알림, 배치 태스크, 활동 API)가 실패하는 것.

## 접근

| 안 | 내용 | 판단 |
| --- | --- | --- |
| A. 파이썬 컨슈머 (채택) | `pipelines/stream/es_sink.py` 하나가 네 토픽을 읽어 bulk 색인 | 명세서 2.7이 정한 구조. 기존 프로듀서와 같은 이미지·라이브러리로 돈다 |
| B. Kafka Connect ES 싱크 | 커넥터 설정만으로 적재 | 컨테이너와 플러그인이 하나 더 늘고, `indexed_at`·`_id` 규칙을 SMT로 짜야 한다 |
| C. Flink ES 싱크 | 알림 잡에 싱크를 더함 | `user.event`·`disclosure.new`는 Flink를 거치지 않아 잡이 커진다 |

## 설계

**user.event 발행 (백엔드)**
- `POST /events`가 DB 저장 뒤 `alerts.kafka.send("user.event", "{market}:{symbol}", {user_key, event, market, symbol, doc_id, ts})`를 부른다. 발행 실패는 요청을 막지 않는다(`send`가 이미 그렇다). 명세서 4.3 표의 "지금은 저장만" 문장을 고친다.

**es_sink.py**
- 네 토픽을 한 컨슈머 그룹으로 구독하고, 메시지를 모아 `helpers.bulk`로 넣은 뒤 오프셋을 커밋한다(최소 한 번).
- 다시 넣어도 늘지 않게 `_id`를 정한다: `alert-event` = `alert_id`, `disclosure` = `market:symbol:source_id`(배치와 같다), `user-event` = `{partition}:{offset}`, `price-stat` = `market:symbol:ts`.
- 모든 문서에 `indexed_at`(싱크가 넣은 UTC 시각)을 더한다. 처리 지연 = `indexed_at − ts`.
- `disclosure.new`는 별칭 `disclosure`에 쓴다. 다음 날 배치 재색인이 같은 `_id`로 덮는다. 별칭이 옮겨지는 사이에 들어온 공시는 다음 재색인까지 빠질 수 있다(시연 범위에서 허용).
- `user-event`·`alert-event`·`price-stat` 색인은 없으면 매핑 파일로 만든다. 보존 정리는 하지 않는다(개발용).
- `realtime` 프로필 컨테이너 `es-sink`(Airflow 이미지, 다른 프로듀서와 같은 방식). ES가 없거나 bulk가 실패하면 커밋하지 않고 잠시 쉬었다 다시 시도한다.

**매핑** (`infra/elasticsearch/`): `user-event.json`, `alert-event.json`, `price-stat.json`, `pipeline-log.json`. 문자열은 keyword, 시각은 date, 값은 숫자. `price-stat`은 명세서 2.7 표에 새로 더한다.

**pipeline-log (Airflow 콜백)**
- `pipelines/dags/common.py`의 `DEFAULT_ARGS`에 `on_success_callback`·`on_failure_callback`·`on_retry_callback`을 붙인다. `status`는 `success`/`failed`/`up_for_retry`.
- `market`: DAG 이름 끝이 `_kr`/`_us`면 그 값, 아니면 `null`. `seconds`: 태스크 실행 시간. `error`: 실패 예외 문자열. `rows`: BashOperator가 XCom으로 남긴 마지막 출력 줄이 `rows=N`이면 N, 아니면 `null`.
- ES 기록이 실패해도 예외를 삼키고 경고만 남긴다.

**Kibana**
- `service` 프로필에 kibana(ES와 같은 버전, `127.0.0.1:5601`), 헬스체크 `/api/status`.
- 대시보드·데이터 뷰는 `infra/kibana/dashboards.ndjson`(saved objects export). 1회용 `kibana-init`이 kibana가 건강해지면 `_import?overwrite=true`로 불러오고 끝난다.
- 대시보드: 수집 실패율(`pipeline-log`의 DAG별 `failed` 비율), 처리 지연(`alert-event`의 `indexed_at − ts` 분포·추이, 런타임 필드), 급변·손절선 감지 건수(`alert-event` 유형별·시간별, 리플레이 구분), 사용자 활동(`user-event` 이벤트별·종목별).

## 빌더에게 맡기는 것

bulk 크기·커밋 간격, Kibana 시각화 종류, 런타임 필드 정의 방식, 테스트 범위(싱크의 문서 변환과 `_id` 규칙, 콜백의 필드 조립, `events` 발행은 단위 테스트로 확인).
