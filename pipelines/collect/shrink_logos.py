"""종목 목록·트리맵에 쓸 로고를 줄인다: data/raw/{kr,us}/logos → data/serve/logos/{kr,us}/<symbol>.webp

로고를 새로 받았을 때만 손으로 돌린다. 화면 장식일 뿐 계산에 쓰지 않는다(명세서 2.2).
Airflow 이미지를 키우지 않으려고 requirements.txt에 넣지 않았다: pip install "pillow>=11,<13" resvg-py
"""
import hashlib
import io
import shutil
from pathlib import Path

import resvg_py
from PIL import Image

DATA = Path(__file__).resolve().parents[2] / "data"
SIZE = 128  # 목록은 28px, 트리맵은 최대 56px. 고해상도 화면에서도 선명하게 두 배 남짓
WHITE, DARK = (255, 255, 255), (31, 41, 55)
# 회사 로고가 아니라 홈페이지 도구나 로고 사이트의 기본 그림이다(서로 무관한 회사들이 같은 그림을 쓴다).
# 대표 파일 하나를 적으면 같은 그림을 모두 뺀다
PLACEHOLDERS = {"kr": ["001550.png", "0013Y0.png", "065650.png", "038880.ico"],
                "us": ["AIRO.png", "CVBF.png", "AKO_A.jpg", "PCF.png"]}


def load(path: Path) -> Image.Image:
    if path.suffix == ".svg":
        return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_path=str(path), width=256)))).convert("RGBA")
    return Image.open(path).convert("RGBA")


def fingerprint(im: Image.Image) -> str:
    # 같은 그림이 파일 형식·크기만 다른 경우가 있어 파일이 아니라 줄인 화소로 견준다
    return hashlib.md5(im.resize((16, 16)).tobytes()).hexdigest()


def shrink(im: Image.Image) -> Image.Image | None:
    """정사각형으로 맞추고 바탕을 깐다. 다 투명하면 None."""
    box = im.getchannel("A").getbbox()
    if box is None:
        return None
    im = im.crop(box)
    # 화면이 어두워 투명 바탕의 검은 로고가 사라진다. 흰 바탕을 깔되 흰 로고는 어두운 바탕에 둔다
    grey = im.convert("L").histogram(im.getchannel("A").point(lambda a: 255 if a > 127 else 0))
    light = sum(grey[200:]) > 0.8 * sum(grey)
    opaque = im.getchannel("A").getextrema()[0] == 255
    pad = 0 if opaque else SIZE // 12
    scale = (SIZE - 2 * pad) / max(im.size)
    im = im.resize([max(1, round(s * scale)) for s in im.size], Image.LANCZOS)
    # 불투명한 가로형 로고는 위아래 여백을 로고 바탕색으로 채워 띠가 생기지 않게 한다
    back = im.getpixel((0, 0))[:3] if opaque else DARK if light else WHITE
    out = Image.new("RGB", (SIZE, SIZE), back)
    out.paste(im, ((SIZE - im.width) // 2, (SIZE - im.height) // 2), im)
    return out


def main() -> None:
    for market, bad in PLACEHOLDERS.items():
        src, dst = DATA / "raw" / market / "logos", DATA / "serve" / "logos" / market
        skip = {fingerprint(load(src / name)) for name in bad}
        shutil.rmtree(dst, ignore_errors=True)
        dst.mkdir(parents=True)
        done = placeholder = failed = 0
        for path in sorted(p for p in src.iterdir() if p.suffix != ".csv"):
            try:
                im = load(path)
                if fingerprint(im) in skip:
                    placeholder += 1
                    continue
                out = shrink(im)
            except Exception as e:  # 한 장이 깨져도 나머지는 만든다
                print(f"{market} {path.name}: {type(e).__name__} {e}")
                out = None
            if out is None:
                failed += 1
                continue
            # 받을 때 파일 이름에 점 대신 밑줄을 썼다(BRK_B). 서비스 DB의 심볼(BRK.B)로 되돌린다
            out.save(dst / f"{path.stem.replace('_', '.')}.webp", quality=85)
            done += 1
        print(f"{market}: {done}개 만듦, 기본 그림이라 뺌 {placeholder}, 실패 {failed}")


if __name__ == "__main__":
    main()
