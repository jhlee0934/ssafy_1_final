#!/usr/bin/env bash
# flink-alert-job 컨테이너가 realtime 프로필을 띄울 때마다 돈다(명세서 2.1·2.6).
# 잡매니저는 HA가 없어 다시 뜨면 잡이 사라지므로 매번 확인하고, 이미 돌고 있으면 두 번 올리지 않는다.
set -euo pipefail

JM=flink-jobmanager:8081

if flink list -r -m "$JM" | grep -q ': alert_job ('; then
  echo "alert_job 이미 실행 중"
  exit 0
fi

flink run -d -m "$JM" -py /opt/project/pipelines/flink/alert_job.py -pyfs /opt/project/pipelines/flink
