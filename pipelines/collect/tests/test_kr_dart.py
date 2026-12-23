import kr_dart
import pytest


@pytest.mark.parametrize("title,etype", [
    ("주요사항보고서(유상증자결정)", "rights_offering"),
    ("[기재정정]주요사항보고서(전환사채권발행결정)", "cb"),
    ("주요사항보고서(신주인수권부사채권발행결정)", "bw"),
    ("주요사항보고서(무상증자결정)", None),
    ("주요사항보고서(자회사의 유상증자결정)", None),
    ("분기보고서 (2026.09)", None),
])
def test_dilution_etype(title, etype):
    assert kr_dart.dilution_etype(title) == etype


def test_is_correction():
    assert kr_dart.is_correction("[기재정정]주요사항보고서(유상증자결정)")
    assert not kr_dart.is_correction("주요사항보고서(유상증자결정)")
