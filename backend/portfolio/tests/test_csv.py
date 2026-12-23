from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from market.models import Instrument
from portfolio.csv_import import CsvFileError, parse

HEADER = "market,symbol,quantity,avg_price\n"


class ParseTests(TestCase):
    def setUp(self):
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자(주)  ", is_etf=False,
                                  asset_class="equity")
        Instrument.objects.create(market="us", symbol="BRK.B", currency="USD", name="Berkshire", asset_class="equity")

    def test_parses_stock_and_cash(self):
        rows, errors = parse((HEADER + "kr,005930,10,70000\ncash,KRW,1000000,\n").encode())
        assert errors == []
        assert rows == [
            {"line": 2, "market": "kr", "symbol": "005930", "name": "삼성전자(주)", "currency": "KRW", "is_etf": False,
             "asset_class": "equity", "quantity": 10.0, "avg_price": 70000.0},
            {"line": 3, "cash_currency": "KRW", "quantity": 1000000.0},
        ]

    def test_us_symbol_uppercased_and_avg_price_optional(self):
        rows, errors = parse(b"market,symbol,quantity\nus,brk.b,1\n")
        assert errors == [] and rows[0]["symbol"] == "BRK.B" and rows[0]["avg_price"] is None

    def test_row_errors_keep_good_rows(self):
        body = HEADER + "kr,005930,10,\nkr,999999,1,\nkr,005930,5,\njp,AAA,1,\nkr,005930,-1,\ncash,EUR,1,\n\nus,BRK.B,abc,\n"
        rows, errors = parse(body.encode())
        assert [r["line"] for r in rows] == [2]
        assert errors == [
            {"line": 3, "message": "없는 종목입니다."},
            {"line": 4, "message": "같은 자산이 두 번 들어 있습니다."},
            {"line": 5, "message": "market은 kr, us, cash 중 하나입니다."},
            {"line": 6, "message": "수량은 0보다 큰 수여야 합니다."},
            {"line": 7, "message": "현금 통화는 KRW, USD 중 하나입니다."},
            {"line": 9, "message": "수량은 0보다 큰 수여야 합니다."},
        ]

    def test_kr_code_leading_zeros_restored(self):
        rows, errors = parse(b"market,symbol,quantity\nkr,5930,1\n")
        assert errors == [] and rows[0]["symbol"] == "005930"

    def test_kr_alnum_code_uppercased(self):
        Instrument.objects.create(market="kr", symbol="0080G0", currency="KRW", name="영숫자 코드", is_etf=True,
                                  asset_class="equity")
        rows, errors = parse(b"market,symbol,quantity\nkr,0080g0,1\n")
        assert errors == [] and rows[0]["symbol"] == "0080G0"

    def test_bad_avg_price(self):
        _, errors = parse((HEADER + "kr,005930,1,-5\n").encode())
        assert errors == [{"line": 2, "message": "평균단가는 0 이상의 수여야 합니다."}]

    def test_utf8_bom(self):
        rows, errors = parse(("\ufeff" + HEADER + "kr,005930,1,\n").encode())
        assert errors == [] and len(rows) == 1

    def test_cp949_with_extra_korean_column(self):
        rows, errors = parse("market,symbol,quantity,메모\nkr,005930,1,장기\n".encode("cp949"))
        assert errors == [] and rows[0]["symbol"] == "005930"

    def test_header_case_and_spaces(self):
        rows, errors = parse(b" Market , SYMBOL ,Quantity\nkr, 005930 ,1\n")
        assert errors == [] and rows[0]["quantity"] == 1.0


class FileErrorTests(SimpleTestCase):
    def test_missing_columns(self):
        with self.assertRaisesMessage(CsvFileError, "market, symbol, quantity 열이 필요합니다."):
            parse(b"market,qty\nkr,1\n")

    def test_too_many_rows(self):
        with self.assertRaisesMessage(CsvFileError, "보유 자산은 100줄까지 올릴 수 있습니다."):
            parse((HEADER + "cash,KRW,1,\n" * 101).encode())

    def test_too_large(self):
        with self.assertRaisesMessage(CsvFileError, "파일은 1MB까지 올릴 수 있습니다."):
            parse(b"a" * (1024 * 1024 + 1))

    def test_unclosed_quote_over_field_limit(self):
        # 닫히지 않은 따옴표 뒤로 128KB가 넘으면 csv.Error가 난다
        with self.assertRaisesMessage(CsvFileError, "CSV 형식을 읽지 못했습니다. 따옴표가 닫혔는지 확인해 주세요."):
            parse((HEADER + 'kr,"005930' + "x" * 200_000 + ",1,\n").encode())

    def test_undecodable(self):
        with self.assertRaisesMessage(CsvFileError, "CSV 파일을 읽지 못했습니다. UTF-8이나 CP949로 저장해 주세요."):
            parse(b"\xff\xfe\x00\x81\x00")


class ViewTests(TestCase):
    URL = "/api/portfolio/import-csv"

    def test_view_requires_login(self):
        assert self.client.post(self.URL).status_code == 403

    def test_view_no_file_and_ok(self):
        user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(user)
        r = self.client.post(self.URL)
        assert r.status_code == 400 and r.json()["fields"]["file"] == ["파일을 올려 주세요."]
        r = self.client.post(self.URL, {"file": SimpleUploadedFile("p.csv", (HEADER + "cash,USD,10,\n").encode())})
        assert r.status_code == 200 and r.json() == {"rows": [{"line": 2, "cash_currency": "USD", "quantity": 10.0}],
                                                     "errors": []}
