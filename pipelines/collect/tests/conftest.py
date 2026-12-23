import sys
from pathlib import Path

# 수집 스크립트는 `import kis`처럼 같은 폴더 모듈을 부른다
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
