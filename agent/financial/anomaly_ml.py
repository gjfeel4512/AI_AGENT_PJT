"""업종 10개년 패널로 여러 재무비율을 한꺼번에 보는 다변량 이상치 탐지 (IsolationForest).

tools.py의 z-score 이상치 탐지는 비율 1개만 보는 단변량 판정이라, "마진도 높은데 부채비율도
낮고 ROE도 높다"처럼 여러 지표가 동시에 유별난 경우를 못 잡는다. IsolationForest는 업종당
피어가 9개뿐인 단일 연도로는 과적합되지만(agent/README.md 참고), 10개년치를 모으면 업종당
~90개 샘플이 쌓여서 쓸 만해진다 — 다만 비금융 3개 업종만 된다: 금융 업종은 fnlttSinglAcnt
API가 2022년 이전 데이터를 전혀 안 돌려줘서(scripts/collect_10yr_history.py로 확인, 2026-10)
10개년 패널 자체를 못 만든다.
"""
from __future__ import annotations

from typing import Optional

from agent.financial.dart_financials import FS_CONSOLIDATED, FinancialClient
from agent.financial.ratios import compute_ratio
from pipeline.config.pilot_companies import PILOT_COMPANIES

# 스케일이 서로 다른 비율을 섞어도 된다 - 트리 기반 분할이라 거리 기반 모델과 달리
# 피처별 정규화가 필요 없다.
FEATURE_RATIOS = ["operating_margin", "net_margin", "roe", "roa", "debt_ratio", "current_ratio"]
NUM_YEARS = 10
MIN_SAMPLE_SIZE = 20  # 이보다 적으면 트리 분할이 사실상 의미 없음
SUPPORTED_SECTORS = {"IT", "자동차", "2차전지"}


def _feature_row(accounts: dict) -> Optional[list[float]]:
    values = [compute_ratio(r, accounts)["value_pct"] for r in FEATURE_RATIOS]
    return None if any(v is None for v in values) else values


def build_sector_panel(
    client: FinancialClient, sector: str, latest_year: int
) -> tuple[list[list[float]], list[tuple[str, str]]]:
    """같은 업종 파일럿 종목들의 (종목코드, 연도)별 비율 벡터를 모은다. 결측 있는 연도는 뺀다."""
    rows: list[list[float]] = []
    labels: list[tuple[str, str]] = []
    for peer in PILOT_COMPANIES:
        if peer["sector"] != sector:
            continue
        candidates = client.find_company(peer["stock_code"])
        if not candidates:
            continue
        years = client.fetch_key_accounts_range(candidates[0].corp_code, latest_year, NUM_YEARS, FS_CONSOLIDATED)
        for year, accounts in years.items():
            row = _feature_row(accounts)
            if row:
                rows.append(row)
                labels.append((peer["stock_code"], year))
    return rows, labels


def detect_multivariate_anomaly(client: FinancialClient, sector: str, stock_code: str, bsns_year: int) -> Optional[dict]:
    """업종 10개년 패널 전체로 IsolationForest를 학습해서, 이 회사/연도가 업종 전체 프로필상
    이상치인지 본다. 업종이 비지원이거나 샘플이 모자라거나 이 회사/연도 자체가 결측이면 None."""
    if sector not in SUPPORTED_SECTORS:
        return None
    rows, labels = build_sector_panel(client, sector, bsns_year)
    key = (stock_code, str(bsns_year))
    if key not in labels or len(rows) < MIN_SAMPLE_SIZE:
        return None

    # scikit-learn(+numpy/scipy)은 무겁다(import만으로 수십MB) - 이 도구가 실제로 쓰일 때만
    # 들여서, 단순 비율 조회처럼 이 함수를 안 타는 요청에는 그 비용을 안 물린다.
    from sklearn.ensemble import IsolationForest

    model = IsolationForest(n_estimators=200, contamination="auto", random_state=0)
    model.fit(rows)
    idx = labels.index(key)
    target_row = [rows[idx]]
    is_anomaly = bool(model.predict(target_row)[0] == -1)
    result = {
        "method": "isolation_forest",
        "features": list(FEATURE_RATIOS),
        "sample_size": len(rows),
        "score": round(float(model.decision_function(target_row)[0]), 4),  # 낮을수록(음수) 이상치
        "is_anomaly": is_anomaly,
    }
    if is_anomaly:
        result["note"] = "여러 재무비율을 함께 볼 때 업종 내에서 전반적으로 이례적인 프로필입니다."
    return result
