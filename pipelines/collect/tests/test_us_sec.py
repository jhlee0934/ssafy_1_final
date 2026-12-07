import us_sec


def test_alias_ciks_are_fetched():
    # 명세서 2.2: 새 CIK가 유니버스에 있으면 옛 CIK 재무도 받는다(XOM 2025년 지주회사 전환)
    assert us_sec.fact_ciks({"0002115436"}) == {"0002115436", "0000034088"}
    assert us_sec.fact_ciks({"0000320193"}) == {"0000320193"}


def test_fallback_tags_are_collected():
    # silver.CONCEPTS_US의 대체 태그를 받지 않으면 silver가 쓸 값이 없다
    assert "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest" in us_sec.CONCEPTS["us-gaap"]
    assert "RevenueFromContractWithCustomerIncludingAssessedTax" in us_sec.CONCEPTS["us-gaap"]
