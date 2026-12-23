import sys
from pathlib import Path

# 잡은 -pyfs로 pipelines/flink를 경로에 올려 alert_logic을 가져온다. 테스트도 같은 방식으로 가져온다
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
