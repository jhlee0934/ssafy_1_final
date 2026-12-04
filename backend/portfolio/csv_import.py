"""보유 자산 CSV 읽기(명세서 4.3). 저장하지 않고 파일도 남기지 않는다.

1차 형식은 자체 템플릿 market,symbol,quantity,avg_price이고 현금은 market=cash, symbol=통화다.
"""
import csv
import io
import math
from functools import reduce
from operator import or_

from django.db.models import Q

from market.models import Instrument

MAX_BYTES = 1024 * 1024
MAX_ROWS = 100
REQUIRED = ("market", "symbol", "quantity")


class CsvFileError(Exception):
    """파일 전체를 읽을 수 없다. 메시지가 그대로 fields.file이 된다."""


def _decode(raw: bytes) -> str:
    # 엑셀(한국어 Windows)은 CSV를 CP949로 저장하고, UTF-8로 저장하면 BOM을 붙인다
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise CsvFileError("CSV 파일을 읽지 못했습니다. UTF-8이나 CP949로 저장해 주세요.")


def _number(text: str, *, positive: bool) -> float | None:
    try:
        v = float(text.replace(",", ""))
    except ValueError:
        return None
    # 상한은 evaluate·저장 검사(1e15)와 같다
    if not math.isfinite(v) or v > 1e15 or (v <= 0 if positive else v < 0):
        return None
    return v


def _check(row: dict) -> tuple[dict | None, str | None]:
    market = row.get("market", "").lower()
    symbol = row.get("symbol", "")
    if market not in ("kr", "us", "cash"):
        return None, "market은 kr, us, cash 중 하나입니다."
    if market == "cash" and symbol.upper() not in ("KRW", "USD"):
        return None, "현금 통화는 KRW, USD 중 하나입니다."
    quantity = _number(row.get("quantity", ""), positive=True)
    if quantity is None:
        return None, "수량은 0보다 큰 수여야 합니다."
    if market == "cash":
        return {"cash_currency": symbol.upper(), "quantity": quantity}, None
    avg_text = row.get("avg_price", "")
    avg = _number(avg_text, positive=False) if avg_text else None
    if avg_text and avg is None:
        return None, "평균단가는 0 이상의 수여야 합니다."
    if market == "kr" and symbol.isdigit():
        # 엑셀로 템플릿을 고쳐 저장하면 005930이 5930이 된다. 영숫자 코드(0080G0 등)는 그대로 둔다
        symbol = symbol.zfill(6)
    # 미국 티커와 국내 영숫자 코드(0080G0)는 대문자로 저장한다(명세서 1장). 숫자 코드는 바뀌지 않는다
    return {"market": market, "symbol": symbol.upper(), "quantity": quantity,
            "avg_price": avg}, None


def parse(raw: bytes) -> tuple[list[dict], list[dict]]:
    if len(raw) > MAX_BYTES:
        raise CsvFileError("파일은 1MB까지 올릴 수 있습니다.")
    try:
        return _parse(io.StringIO(_decode(raw)))
    except csv.Error as e:
        # 따옴표가 닫히지 않으면 칸 하나가 csv 기본 한도(128KB)를 넘는다. 500 대신 파일 오류로 알린다
        raise CsvFileError("CSV 형식을 읽지 못했습니다. 따옴표가 닫혔는지 확인해 주세요.") from e


def _parse(text: io.StringIO) -> tuple[list[dict], list[dict]]:
    reader = csv.reader(text)
    header = [h.strip().lower() for h in next(reader, [])]
    if not all(c in header for c in REQUIRED):
        raise CsvFileError("market, symbol, quantity 열이 필요합니다.")

    parsed, errors, seen = [], [], set()
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        if len(parsed) + len(errors) >= MAX_ROWS:
            raise CsvFileError("보유 자산은 100줄까지 올릴 수 있습니다.")
        line = reader.line_num
        item, message = _check({h: c.strip() for h, c in zip(header, cells)})
        if item is not None:
            key = (item.get("market"), item.get("symbol"), item.get("cash_currency"))
            if key in seen:
                item, message = None, "같은 자산이 두 번 들어 있습니다."
            seen.add(key)
        if item is None:
            errors.append({"line": line, "message": message})
        else:
            parsed.append({"line": line, **item})

    stocks = [r for r in parsed if "market" in r]
    found = {}
    if stocks:
        q = reduce(or_, (Q(market=r["market"], symbol=r["symbol"]) for r in stocks))
        found = {(i.market, i.symbol): i for i in Instrument.objects.filter(q)}
    rows = []
    for r in parsed:
        if "market" not in r:
            rows.append(r)
            continue
        i = found.get((r["market"], r["symbol"]))
        if i is None:
            errors.append({"line": r["line"], "message": "없는 종목입니다."})
            continue
        rows.append({"line": r["line"], "market": i.market, "symbol": i.symbol, "name": (i.name or "").strip() or None,
                     "currency": i.currency, "is_etf": i.is_etf, "asset_class": i.asset_class,
                     "quantity": r["quantity"], "avg_price": r["avg_price"]})
    errors.sort(key=lambda e: e["line"])
    return rows, errors
