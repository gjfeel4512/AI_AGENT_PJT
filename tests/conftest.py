"""테스트용 가짜 DART 데이터. 실제 회사 수치가 아니라 계산 검증용으로 만든 합성 데이터다."""
import pytest

from agent.financial.dart_financials import (
    FS_CONSOLIDATED,
    CorpInfo,
    FinancialClient,
    NoDataError,
    parse_key_accounts,
)

# 계정: (당기, 전기, 전전기)
_ACCOUNTS = {
    "매출액": ("3,000,000", "2,500,000", "2,000,000"),
    "영업이익": ("300,000", "200,000", "100,000"),
    "당기순이익": ("240,000", "180,000", "90,000"),
    "자산총계": ("3,000,000", "2,800,000", "2,500,000"),
    "부채총계": ("1,000,000", "1,000,000", "900,000"),
    "자본총계": ("2,000,000", "1,800,000", "1,600,000"),
    "유동자산": ("1,500,000", "1,400,000", "1,200,000"),
    "유동부채": ("500,000", "500,000", "450,000"),
}


def make_rows(fs_div: str = "CFS") -> list[dict]:
    return [
        {
            "rcept_no": "20250311000001",
            "fs_div": fs_div,
            "account_nm": name,
            "thstrm_amount": cur,
            "frmtrm_amount": prev,
            "bfefrmtrm_amount": prev2,
        }
        for name, (cur, prev, prev2) in _ACCOUNTS.items()
    ]


class FakeFinancialClient(FinancialClient):
    """네트워크 없이 동작하는 클라이언트. 2025년 보고서는 아직 없다고 가정한다."""

    def __init__(self):
        super().__init__(api_key="test-key")
        self.calls = []

    def corp_index(self):
        return [
            CorpInfo("00000001", "테스트전자", "111111", "20250101"),
            CorpInfo("00000002", "에스케이테스트", "222222", "20250101"),
            CorpInfo("00000003", "테스트화학", "333333", "20250101"),
        ]

    def fetch_key_accounts(self, corp_code, bsns_year, fs_div=FS_CONSOLIDATED):
        self.calls.append((corp_code, bsns_year, fs_div))
        if bsns_year >= 2025:
            raise NoDataError(f"{bsns_year}년 사업보고서 재무 데이터가 없습니다.")
        return parse_key_accounts(make_rows(), bsns_year, fs_div)

    def search_filings(self, corp_code, bgn_de, end_de, pblntf_ty=None, pblntf_detail_ty=None, page_count=100):
        # 기본은 "정기보고서를 내는 평범한 회사"로 가정 - 감사보고서만 내는 회사 케이스는
        # 별도 가짜 클라이언트(AuditReportOnlyClient)에서 빈 리스트로 뒤집는다.
        self.calls.append(("search_filings", corp_code, pblntf_ty))
        return ["사업보고서 (2024.12)"] if pblntf_ty == "A" else []


@pytest.fixture
def fake_client():
    return FakeFinancialClient()
