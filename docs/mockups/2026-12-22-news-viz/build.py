"""extract.py를 backend 컨테이너에서 돌려 받은 자료를 template.html에 넣어 index.html을 만든다.

  python build.py            # 자료를 새로 뽑는다(스택이 떠 있어야 한다)
  python build.py out.txt    # 이미 받아 둔 출력으로 만든다

자료를 한 파일에 넣는 까닭: 파일 하나만 여는 미리 보기는 옆 파일을 읽지 못한다.
자료를 다시 뽑으면 template.html의 FACTS(12/22 자료를 보고 쓴 글) 숫자와 어긋날 수 있다.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
MARK = "@@JSON@@"

if len(sys.argv) > 1:
    out = Path(sys.argv[1]).read_text(encoding="utf-8")
else:
    out = subprocess.run(["docker", "exec", "-i", "jmc-backend-1", "python", "manage.py", "shell"],
                         input=(HERE / "extract.py").read_bytes(), capture_output=True, check=True).stdout.decode("utf-8")
data = next(line for line in out.splitlines() if line.startswith(MARK))[len(MARK):]
# 기사 제목에 '</script>'가 있어도 스크립트가 끊기지 않게 한다
html = (HERE / "template.html").read_text(encoding="utf-8").replace("/*DATA*/null", data.replace("</", "<\\/"))
(HERE / "index.html").write_text(html, encoding="utf-8", newline="\n")
print("index.html", len(html))
