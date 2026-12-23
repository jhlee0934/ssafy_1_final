"""종목 목록·트리맵에 쓸 로고를 줄인다: data/raw/{kr,us}/logos → data/serve/logos/{kr,us}/<symbol>.webp

ETF는 종목마다 로고가 없어 운용사 브랜드 로고(data/raw/{kr,us}/etf_logos)를 심볼마다 넣는다.
배경을 지운 그림을 두 벌 만든다. 목록·상세·트리맵은 바탕이 어두워 검은 부분을 밝게 바꾸고,
종목 지도(data/serve/logos/cut/{kr,us})는 밝은 별빛 위라 원래 색을 그대로 둔다.
로고를 새로 받았을 때만 손으로 돌린다. 화면 장식일 뿐 계산에 쓰지 않는다(명세서 2.2).
Airflow 이미지를 키우지 않으려고 requirements.txt에 넣지 않았다: pip install "pillow>=11,<13" resvg-py numpy scipy
"""
import csv
import hashlib
import io
import shutil
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw
from scipy import ndimage

DATA = Path(__file__).resolve().parents[2] / "data"
SIZE = 128  # 목록은 28px, 트리맵은 최대 56px. 고해상도 화면에서도 선명하게 두 배 남짓
WHITE, DARK = (255, 255, 255), (31, 41, 55)
LUMA = np.array([0.299, 0.587, 0.114])
# 밝은 화소가 이보다 많으면 흰 로고로 본다. 바탕을 고를 때와 지도용을 포기할 때 기준이 다르면 그 사이 로고(아마존)가 흰 바탕에 묻힌다
MOSTLY_LIGHT = 0.6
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
    light = sum(grey[200:]) > MOSTLY_LIGHT * sum(grey)
    opaque = im.getchannel("A").getextrema()[0] == 255
    pad = 0 if opaque else SIZE // 12
    scale = (SIZE - 2 * pad) / max(im.size)
    im = im.resize([max(1, round(s * scale)) for s in im.size], Image.LANCZOS)
    # 불투명한 가로형 로고는 위아래 여백을 로고 바탕색으로 채워 띠가 생기지 않게 한다
    back = im.getpixel((0, 0))[:3] if opaque else DARK if light else WHITE
    out = Image.new("RGB", (SIZE, SIZE), back)
    out.paste(im, ((SIZE - im.width) // 2, (SIZE - im.height) // 2), im)
    return out


def lighten(rgb: np.ndarray, alpha: np.ndarray) -> None:
    """어두운 바탕에 놓을 로고: 검은 부분을 밝게 뒤집는다. 색상은 그대로 두고 명도만 바꾼다."""
    solid = alpha > 127
    light = (rgb.max(axis=2) + rgb.min(axis=2)) / 510
    # 검은 부분에 둘러싸인 흰 무늬(글자 구멍, 검은 원 안의 흰 글자)는 뚫는다. 그대로 두면 밝아진 둘레와 한 덩어리가 된다
    label, n = ndimage.label(solid & (light > 0.8))
    if n:
        ring = np.where((label == 0) & (alpha > 0), ndimage.maximum_filter(label, 7), 0)
        with np.errstate(invalid="ignore"):  # 둘레가 없는 무늬는 nan이 되어 아래 비교에서 빠진다
            around = ndimage.mean(np.minimum(light, 0.8), ring, np.arange(1, n + 1))
        alpha[np.isin(label, np.flatnonzero(around < 0.35) + 1)] = 0
    # 명도 0.35부터 이어지게 바꿔 경계에 얼룩이 생기지 않는다
    want = np.where(light < 0.35, 0.35 + (0.35 - light) / 0.35 * 0.65, light)
    # HSL에서 색상·채도를 두고 명도만 옮기는 식
    room = np.maximum(1 - np.abs(2 * light - 1), 1e-3)
    rgb[:] = np.clip(((rgb / 255 - light[..., None]) * ((1 - np.abs(2 * want - 1)) / room)[..., None] + want[..., None]) * 255, 0, 255)
    # 짙은 파랑은 명도가 높아도 눈에는 어둡다. 눈에 보이는 밝기가 95에 못 미치는 만큼 흰색을 섞는다
    luma = rgb @ LUMA
    rgb += (255 - rgb) * (np.maximum(95 - luma, 0) / (255 - np.minimum(luma, 95)))[..., None]


def cut_out(im: Image.Image, on_dark: bool) -> Image.Image | None:
    """배경을 지운 로고. on_dark는 어두운 바탕용. 지우면 알아보기 어려운 로고(색 바탕 등)는 None."""
    im = im.copy()
    im.thumbnail((256, 256), Image.LANCZOS)
    px = np.asarray(im).astype(float)
    rgb, alpha = px[..., :3], px[..., 3]
    solid = alpha > 127
    rim = solid & ~ndimage.binary_erosion(solid)
    if not rim.any():
        return None
    ys, xs = np.nonzero(solid)
    # 판 위에 그린 로고인지: 원판이 0.785라 그보다 조금 낮게 잡는다. 판이 아닌 흰(검은) 로고를 배경으로 보고 지우지 않게 한다
    card = solid.sum() / ((np.ptp(ys) + 1) * (np.ptp(xs) + 1)) > 0.75
    back = np.median(rgb[rim], axis=0)
    dist = np.abs(rgb - back).max(axis=2)
    plain = back.min() >= 225 or (on_dark and back.max() <= 60)
    if card and plain and (dist[rim] <= 16).mean() > 0.9:
        # 가장자리에서 이어진 배경만 지운다. 색으로만 지우면 로고 안의 흰 무늬까지 뚫린다
        # 흰 배경에 옅은 그라데이션이 깔린 로고가 있어 밝은 회색까지 배경으로 본다
        pale = (back.min() >= 225) & (rgb.min(axis=2) >= 225)
        near = np.pad((dist <= 20) | pale | ~solid, 1, constant_values=True)
        label, _ = ndimage.label(near)
        outside = (label == label[0, 0])[1:-1, 1:-1]
        if (solid & ~outside).mean() < 0.01:
            if solid.mean() > 0.97:
                return None
            # 판이 아니라 로고 자체가 한 색이다(iShares의 i). 지울 배경이 없다
        else:
            # 경계 화소에는 배경색이 섞여 있다. 섞인 만큼 투명하게 하고 색에서 배경을 빼야 테가 남지 않는다
            ring = ndimage.binary_dilation(outside, iterations=2) & ~outside & solid
            part = np.clip(dist / np.maximum(ndimage.maximum_filter(dist, 5), 1), 0.05, 1)
            rgb[ring] = np.clip(back + (rgb[ring] - back) / part[ring][:, None], 0, 255)
            alpha[ring] *= part[ring]
            alpha[outside] = 0
    elif solid.mean() > 0.97:
        return None
    if on_dark:
        lighten(rgb, alpha)
    left = alpha > 127
    if left.mean() < 0.01:
        return None
    # 밝은 로고는 별빛 위에서 보이지 않는다
    if not on_dark and (rgb[left] @ LUMA >= 200).mean() > MOSTLY_LIGHT:
        return None
    out = Image.fromarray(px.astype("uint8"), "RGBA")
    out = out.crop(out.getchannel("A").getbbox())
    # 지도는 국기·이름과 겹치지 않게 여백을 더 둔다
    scale = (SIZE - 2 * (SIZE // (32 if on_dark else 12))) / max(out.size)
    out = out.resize([max(1, round(n * scale)) for n in out.size], Image.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE))
    canvas.paste(out, ((SIZE - out.width) // 2, (SIZE - out.height) // 2))
    return canvas


def rounded(tile: Image.Image) -> Image.Image:
    mask = Image.new("L", (SIZE * 4, SIZE * 4))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, SIZE * 4 - 1, SIZE * 4 - 1), radius=SIZE * 4 * 0.22, fill=255)
    out = tile.convert("RGBA")
    out.putalpha(mask.resize((SIZE, SIZE), Image.LANCZOS))
    return out


def fade(tile: Image.Image) -> Image.Image:
    """지도에서 배경을 지우지 못한 로고: 가장자리로 갈수록 서서히 사라지게 한다."""
    y, x = np.mgrid[:SIZE, :SIZE] - (SIZE - 1) / 2
    away = np.hypot(x, y) / (SIZE / 2)
    out = tile.convert("RGBA")
    out.putalpha(Image.fromarray((np.interp(away, [0.5, 0.75, 1], [1, 0.6, 0]) * 255).astype("uint8")))
    return out


def save(im: Image.Image, out: Path, market: str, symbols: list[str]) -> str:
    tile = shrink(im)
    if tile is None:
        return "failed"
    dark, glow = cut_out(im, on_dark=True), cut_out(im, on_dark=False)
    for symbol in symbols:
        (dark or rounded(tile)).save(out / market / f"{symbol}.webp", quality=85)
        (glow or fade(tile)).save(out / "cut" / market / f"{symbol}.webp", quality=85)
    return "cut" if dark else "kept"


def convert(path: Path, market: str, out: Path, skip: set[str]) -> str:
    try:
        im = load(path)
        if fingerprint(im) in skip:
            return "placeholder"
        # 받을 때 파일 이름에 점 대신 밑줄을 썼다(BRK_B). 서비스 DB의 심볼(BRK.B)로 되돌린다
        return save(im, out, market, [path.stem.replace("_", ".")])
    except Exception as e:  # 한 장이 깨져도 나머지는 만든다
        print(f"{market} {path.name}: {type(e).__name__} {e}")
        return "failed"


def etf_logos(market: str, out: Path) -> None:
    # 파일 이름이 곧 ETF 이름에서 찾을 문구다(KODEX.png → 'KODEX 200'). 브랜드가 이름에 없으면 이름의 앞부분을 쓴다(United States Oil.png)
    with open(Path(__file__).with_name("etf_category.csv"), encoding="utf-8-sig", newline="") as f:
        left = {r["symbol"]: r["name"] for r in csv.DictReader(f) if r["market"] == market}
    total = len(left)
    for path in (DATA / "raw" / market / "etf_logos").glob("*.png"):
        mine = [symbol for symbol, name in left.items() if path.stem in name]
        if save(load(path), out, market, mine) != "failed":
            left = {symbol: name for symbol, name in left.items() if symbol not in mine}
    print(f"{market} ETF: {total - len(left)}개 만듦, 브랜드 로고 없음 {left or 0}")


def main(out: Path = DATA / "serve" / "logos") -> None:
    with ProcessPoolExecutor(max_workers=8) as pool:
        for market, bad in PLACEHOLDERS.items():
            src = DATA / "raw" / market / "logos"
            skip = {fingerprint(load(src / name)) for name in bad}
            for dst in (out / market, out / "cut" / market):
                shutil.rmtree(dst, ignore_errors=True)
                dst.mkdir(parents=True)
            paths = sorted(p for p in src.iterdir() if p.suffix != ".csv")
            n = Counter(pool.map(partial(convert, market=market, out=out, skip=skip), paths, chunksize=32))
            print(f"{market}: {n['cut'] + n['kept']}개 만듦(배경 지움 {n['cut']}), 기본 그림이라 뺌 {n['placeholder']}, 실패 {n['failed']}")
            etf_logos(market, out)


if __name__ == "__main__":
    main()
