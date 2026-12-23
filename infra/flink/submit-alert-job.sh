#!/usr/bin/env bash
# flink-alert-job 컨테이너가 realtime 프로필을 띄울 때마다 돈다(명세서 2.1·2.6). 운영(prod 덧씌우기)은 5분마다 돌린다.
# 잡매니저는 HA가 없어 다시 뜨면 잡이 사라지므로 매번 확인하고, 이미 돌고 있으면 두 번 올리지 않는다.
set -euo pipefail

JM=flink-jobmanager:8081

# 목록 조회가 실패하면 제출하지 않고 끝낸다. 실패를 "잡 없음"으로 읽으면 돌고 있는 잡을 한 번 더 올린다
# -r은 막 제출돼 아직 시작 전(CREATED)인 잡을 빼므로, 예약된 잡까지 함께 보는 기본 목록을 쓴다
running=$(flink list -m "$JM")
if grep -q ': alert_job (' <<<"$running"; then
  echo "alert_job 이미 실행 중"
  exit 0
fi

flink run -d -m "$JM" -py /opt/project/pipelines/flink/alert_job.py -pyfs /opt/project/pipelines/flink
