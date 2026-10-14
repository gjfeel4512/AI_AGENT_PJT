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


# 성장률을 의미있게 볼 수 있는 흐름(flow) 계정만 — 자산/부채 같은 저량(stock) 계정은 범위 밖.
GROWTH_ACCOUNTS = ("revenue", "operating_income")


def compute_growth(years: dict[str, dict[str, Optional[int]]]) -> dict:
    """연도별 계정값으로 전년대비 성장률(YoY)과 전체 구간 CAGR을 계산한다.

    기준값이 없거나(None) 0 또는 음수면 그 구간은 None — 특히 CAGR은 시작/끝이 모두
    양수여야 거듭제곱근이 실수로 정의되므로, 적자였던 해가 섞이면 CAGR 자체를 생략한다.
    """
    sorted_years = sorted(years, key=int)
    if len(sorted_years) < 2:
        return {}
    out = {}
    for key in GROWTH_ACCOUNTS:
        yoy_pct = {}
        for prev_y, cur_y in zip(sorted_years, sorted_years[1:]):
            prev, cur = years[prev_y].get(key), years[cur_y].get(key)
            yoy_pct[cur_y] = round((cur - prev) / abs(prev) * 100, 2) if prev and cur is not None else None
        first, last = years[sorted_years[0]].get(key), years[sorted_years[-1]].get(key)
        periods = int(sorted_years[-1]) - int(sorted_years[0])
        cagr_pct = None
        if first and last and first > 0 and last > 0 and periods > 0:
            cagr_pct = round(((last / first) ** (1 / periods) - 1) * 100, 2)
        out[key] = {"yoy_pct": yoy_pct, "cagr_pct": cagr_pct}
    return out


def compute_dupont(accounts: dict[str, Optional[int]]) -> dict:
    """ROE를 순이익률 × 자산회전율 × 레버리지 세 요인으로 분해한다(듀폰 분석).

    네 계정(순이익/매출/자산/자본) 중 하나라도 없거나 분모가 0이면 빈 dict —
    일부만 맞는 분해는 "ROE가 왜 그런지"를 오히려 잘못 설명하니 전부 있을 때만 보여준다.
    """
    net_income, revenue = accounts.get("net_income"), accounts.get("revenue")
    total_assets, total_equity = accounts.get("total_assets"), accounts.get("total_equity")
    if None in (net_income, revenue, total_assets, total_equity) or not revenue or not total_assets or not total_equity:
        return {}
    return {
        "net_margin_pct": round(net_income / revenue * 100, 2),
        "asset_turnover_x": round(revenue / total_assets, 4),
        "leverage_x": round(total_assets / total_equity, 4),
    }
