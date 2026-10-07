"""재무비율 계산 (순수 함수 — 네트워크/DB 없이 테스트 가능).

모든 비율은 % 단위이며, 소수점 둘째 자리까지 반올림한다.
ROE/ROA는 평균이 아니라 '기말' 자본/자산 기준의 단순 계산이다 (formula에 그대로 표기).
"""
from __future__ import annotations

from typing import Optional

# ratio_type -> (한글 이름, 계산식 설명, 분자 키, 분모 키)
RATIOS: dict[str, tuple[str, str, str, str]] = {
    "operating_margin": ("영업이익률", "영업이익 / 매출액 × 100", "operating_income", "revenue"),
    "net_margin": ("순이익률", "당기순이익 / 매출액 × 100", "net_income", "revenue"),
    "debt_ratio": ("부채비율", "부채총계 / 자본총계 × 100", "total_liabilities", "total_equity"),
    "roe": ("ROE", "당기순이익 / 자본총계 × 100 (기말 자본 기준)", "net_income", "total_equity"),
    "roa": ("ROA", "당기순이익 / 자산총계 × 100 (기말 자산 기준)", "net_income", "total_assets"),
    "current_ratio": ("유동비율", "유동자산 / 유동부채 × 100", "current_assets", "current_liabilities"),
}


def compute_ratio(ratio_type: str, accounts: dict[str, Optional[int]]) -> dict:
    """한 해의 계정 값(accounts)으로 비율 하나를 계산한다.

    값이 없거나 분모가 0이면 value_pct=None과 사유(note)를 돌려준다. 추측해서 채우지 않는다.
    """
    if ratio_type not in RATIOS:
        raise ValueError(f"지원하지 않는 비율입니다: {ratio_type} (지원: {', '.join(RATIOS)})")
    name, formula, num_key, den_key = RATIOS[ratio_type]
    numerator, denominator = accounts.get(num_key), accounts.get(den_key)
    result = {
        "ratio": name,
        "formula": formula,
        "inputs": {num_key: numerator, den_key: denominator},
        "value_pct": None,
    }
    if numerator is None or denominator is None:
        result["note"] = "계산에 필요한 계정 값이 DART 데이터에 없습니다."
    elif denominator == 0:
        result["note"] = "분모가 0이라 계산할 수 없습니다."
    else:
        result["value_pct"] = round(numerator / denominator * 100, 2)
    return result
