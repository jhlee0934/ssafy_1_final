"""src/의 시안을 CSS·JS까지 한 파일에 넣은 HTML로 만들어 이 폴더에 쓴다.

파일 하나만 여는 미리 보기(앱의 파일 창 등)는 옆의 mock.css·mock.js를 읽지 못해 빈 화면이 된다.
그래서 고칠 때는 src/를 고치고 `python build.py`로 다시 만든다.
"""
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "src"
css = (SRC / "mock.css").read_text(encoding="utf-8")
js = (SRC / "mock.js").read_text(encoding="utf-8")

for page in sorted(SRC.glob("*.html")):
    html = page.read_text(encoding="utf-8")
    html = html.replace('<link rel="stylesheet" href="mock.css" />', f"<style>\n{css}</style>")
    html = html.replace('<script src="mock.js"></script>', f"<script>\n{js}</script>")
    (HERE / page.name).write_text(html, encoding="utf-8", newline="\n")
    print(page.name)
