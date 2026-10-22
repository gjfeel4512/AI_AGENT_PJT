"""재무 Agent가 호출하는 도구 6개: 기업 검색 / 재무제표 조회(+성장률) / 재무비율 계산(+업종 이상치 탐지/순위/듀폰 분해) /
다변량 이상치 탐지(IsolationForest) / DART 자체 재무지표(수익성/안정성/성장성/활동성) / 공시 원문 검색.

각 도구는 항상 dict를 돌려준다. 실패해도 예외를 던지지 않고 {"error": ..., "hint": ...}를 돌려줘서,
Agent가 오류를 읽고 스스로 다시 시도(예: 이전 연도로 재조회)할 수 있게 한다.
"""
from __future__ import annotations

import logging
import statistics
from datetime import date
from typing import Optional

import requests

from agent.financial.dart_financials import (
    FS_CONSOLIDATED,
    FS_SEPARATE,
    GROUP_HINTS,
    FinancialClient,
    NoDataError,
)
from agent.financial.anomaly_ml import SUPPORTED_SECTORS as ML_SUPPORTED_SECTORS
from agent.financial.anomaly_ml import detect_multivariate_anomaly
from agent.financial.ratios import RATIOS, compute_dupont, compute_growth, compute_ratio
from pipeline.config.pilot_companies import PILOT_COMPANIES
from pipeline.dart_client import DartApiError

logger = logging.getLogger(__name__)

DART_VIEWER = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
_FS_LABEL = {FS_CONSOLIDATED: "연결", FS_SEPARATE: "별도"}
_FS_INPUT = {"consolidated": FS_CONSOLIDATED, "separate": FS_SEPARATE}
_SECTOR_BY_STOCK = {c["stock_code"]: c["sector"] for c in PILOT_COMPANIES}

TOOLS: list[dict] = [
    {
        "name": "search_company",
        "description": (
            "상장사를 회사명 또는 6자리 종목코드로 검색한다. 회사명이 애매하거나 "
            "다른 도구가 후보를 돌려줬을 때 정확한 회사를 확인하는 용도."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "회사명 또는 종목코드. 예: 삼성전자, 005930"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_financial_statements",
        "description": (
            "사업보고서 기준 주요 재무계정(매출액, 영업이익, 당기순이익, 자산·부채·자본총계, 유동자산·유동부채)을 "
            "조회한다. bsns_year를 기준으로 당기·전기·전전기 3개년 값이 함께 온다. 금액 단위는 원. "
            "매출액/영업이익의 전년대비 성장률(growth.yoy_pct)과 3개년 CAGR(growth.cagr_pct)도 같이 돌려준다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "회사명 또는 종목코드"},
                "bsns_year": {"type": "integer", "description": "사업연도(가장 최근 연도). 예: 2024"},
                "fs_type": {"type": "string", "enum": ["consolidated", "separate"], "description": "기본값 consolidated(연결)"},
            },
            "required": ["company", "bsns_year"],
        },
    },
    {
        "name": "vector_search",
        "description": (
            "공시 원문 텍스트(사업의 내용, 재무제표 주석 등)를 의미 기반으로 검색한다. "
            "숫자 조회는 get_financial_statements/calc_financial_ratio를 쓰고, 이 도구는 "
            "'왜', '어떻게' 같은 서술형 내용을 찾을 때만 쓴다. 아직 색인된 문서가 적어 결과가 없을 수 있다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "찾고 싶은 내용을 자연어로"},
                "top_k": {"type": "integer", "description": "반환할 결과 수 (기본 5)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "calc_financial_ratio",
        "description": (
            "재무비율을 3개년치 계산한다. 숫자 계산은 직접 하지 말고 반드시 이 도구를 쓴다. "
            "지원 비율: " + ", ".join(f"{k}({v[0]})" for k, v in RATIOS.items()) + ". "
            "파일럿 종목(IT·제조·금융, pipeline.config.pilot_companies)에 속한 회사면 같은 업종 "
            "다른 회사들의 bsns_year 기준 평균도 sector_avg_pct로, 업종 내 순위/상위 몇 %인지도 "
            "sector_rank로 같이 돌려준다. 업종 내 표준편차 기준으로 z-score가 2 넘게 벗어나면 "
            "anomaly.is_anomaly=true로 표시한다. ratio_type=roe면 결과 각 연도에 듀폰 분해"
            "(순이익률×자산회전율×레버리지=ROE)도 dupont로 같이 온다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "회사명 또는 종목코드"},
                "ratio_type": {"type": "string", "enum": list(RATIOS)},
                "bsns_year": {"type": "integer", "description": "사업연도(가장 최근 연도). 3개년이 함께 계산된다."},
                "fs_type": {"type": "string", "enum": ["consolidated", "separate"], "description": "기본값 consolidated(연결)"},
            },
            "required": ["company", "ratio_type", "bsns_year"],
        },
    },
    {
        "name": "detect_financial_anomaly",
        "description": (
            "calc_financial_ratio의 anomaly(z-score)는 비율 1개만 보지만, 이 도구는 영업이익률·"
            "순이익률·ROE·ROA·부채비율·유동비율 6개를 동시에 보고 업종 10개년 피어 데이터로 학습한 "
            "IsolationForest로 '전반적으로 이례적인 프로필'인지 판정한다. "
            f"IT·자동차·2차전지 파일럿 종목만 지원한다({', '.join(sorted(ML_SUPPORTED_SECTORS))}) - "
            "금융 업종은 DART API가 2022년 이전 데이터를 안 줘서 10개년 패널을 못 만들어 지원하지 않는다. "
            "응답에 note가 있으면(지원 안 되는 업종/비파일럿 종목/데이터 부족) 그 이유를 그대로 전달한다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "회사명 또는 종목코드 (IT·자동차·2차전지 파일럿 종목만)"},
                "bsns_year": {"type": "integer", "description": "사업연도"},
            },
            "required": ["company", "bsns_year"],
        },
    },
    {
        "name": "get_financial_indicators",
        "description": (
            "DART가 자체 계산해둔 재무지표(수익성/안정성/성장성/활동성, 50개 이상)를 조회한다. "
            "calc_financial_ratio가 직접 계산하는 것과는 별개 소스라 교차검증용으로도 쓸 수 있고, "
            "이자보상배율·당좌비율·배당성향·재고자산회전율처럼 calc_financial_ratio에 없는 지표도 "
            "여기 있다. 금융업종은 매출액 기반 지표(순이익률 등)가 비어있을 수 있다(ROE 등은 정상 - "
            "지어내지 말고 없으면 없다고 말한다)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "회사명 또는 종목코드"},
                "bsns_year": {"type": "integer", "description": "사업연도"},
            },
            "required": ["company", "bsns_year"],
        },
    },
]


def _topic_particle(word: str) -> str:
    """받침 있으면 '은', 없으면 '는' - 한글 완성형 유니코드의 (code - 0xAC00) % 28로 받침 유무 판단."""
    if not word:
        return "는"
    code = ord(word[-1]) - 0xAC00
    if not (0 <= code < 11172):
        return "는"  # 한글 음절이 아니면(영문/숫자 등) 받침 판단 불가 - 보수적으로 받침 없음 취급
    return "은" if code % 28 else "는"


def _resolve_company(client: FinancialClient, company: str):
    """기업 하나로 확정하고, 못 하면 (None, 오류 dict)를 돌려준다."""
    examples = GROUP_HINTS.get((company or "").strip())
    if examples:
        # "삼성"/"현대" 같은 그룹명은 DART에 그 자체로 등록된(대개 무관하거나 엉뚱한) 회사로
        # 조용히 잘못 매칭되기 쉽다(2026-10-20 확인: "삼성"이 삼성전자가 아닌 무관한 비상장
        # 회사 1곳으로 "확정"돼버림) - find_company를 부르기도 전에 대표 계열사 예시를 보여주고
        # 정확한 기업명으로 다시 묻게 한다.
        return None, {
            "error": f"'{company}'{_topic_particle(company)} 그룹명이라 특정 기업을 바로 확정할 수 없습니다.",
            "hint": f"정확한 기업명으로 다시 질문하세요. 예: {', '.join(examples)}",
        }
    candidates = client.find_company(company)
    if not candidates:
        return None, {
            "error": f"'{company}'에 해당하는 상장사를 찾지 못했습니다.",
            "hint": "정확한 회사명이나 6자리 종목코드로 다시 시도하거나 search_company를 쓰세요.",
        }
    if len(candidates) > 1:
        return None, {
            "error": f"'{company}'에 해당하는 상장사가 여러 곳입니다.",
            "candidates": [{"corp_name": c.corp_name, "stock_code": c.stock_code} for c in candidates],
            "hint": "종목코드로 다시 호출하세요. 사용자 의도가 불분명하면 사용자에게 물어보세요.",
        }
    return candidates[0], None


def _source(rcept_no: Optional[str]) -> dict:
    return {
        "report": "사업보고서",
        "rcept_no": rcept_no,
        "url": DART_VIEWER.format(rcept_no=rcept_no) if rcept_no else None,
    }


def _ever_filed_periodic_report(client: FinancialClient, corp_code: str) -> bool:
    """사업보고서/반기보고서/분기보고서(DART 공시 카테고리 'A' 정기공시)를 한 번이라도 낸 적 있는지.
    없으면 감사보고서(외부감사관련, 카테고리 'F')만 내는 비상장사일 가능성이 높다 - 이 경우
    fnlttSinglAcnt.json(사업/반기/분기보고서 기준)엔 그 회사 데이터가 영원히 없으므로, bsns_year를
    바꿔 재시도해도 결과가 같다. 2026-10-20 실제 사례(펜타시스템테크놀러지)로 확인."""
    filings = client.search_filings(
        corp_code=corp_code, bgn_de="19990101", end_de=date.today().strftime("%Y%m%d"), pblntf_ty="A",
    )
    return bool(filings)


def _fetch(client: FinancialClient, company: str, bsns_year: int, fs_type: str):
    corp, error = _resolve_company(client, company)
    if error:
        return None, None, error
    fs_div = _FS_INPUT.get(fs_type or "consolidated", FS_CONSOLIDATED)
    try:
        data = client.fetch_key_accounts(corp.corp_code, int(bsns_year), fs_div)
    except NoDataError as exc:
        if not _ever_filed_periodic_report(client, corp.corp_code):
            return None, None, {
                "error": f"'{corp.corp_name}'은 사업보고서/반기보고서/분기보고서를 제출한 적이 없어 재무상태를 조회할 수 없습니다.",
                "hint": "감사보고서만 제출하는 비상장사로 보입니다. 다른 bsns_year로 다시 시도해도 똑같이 실패하니 재시도하지 마세요.",
            }
        return None, None, {
            "error": str(exc),
            "hint": f"아직 공시 전이거나 해당 연도 보고서가 없을 수 있습니다. bsns_year를 {int(bsns_year) - 1}로 바꿔 다시 시도하세요.",
        }
    return corp, data, None


def search_company(client: FinancialClient, query: str) -> dict:
    candidates = client.find_company(query)
    return {
        "query": query,
        "candidates": [
            {"corp_name": c.corp_name, "stock_code": c.stock_code, "corp_code": c.corp_code} for c in candidates
        ],
    }


def get_financial_statements(client: FinancialClient, company: str, bsns_year: int, fs_type: str = "consolidated") -> dict:
    corp, data, error = _fetch(client, company, bsns_year, fs_type)
    if error:
        return error
    return {
        "company": corp.corp_name,
        "stock_code": corp.stock_code,
        "fs_type": _FS_LABEL[data["fs_div"]],
        "unit": "원",
        "years": data["years"],
        "growth": compute_growth(data["years"]),
        "source": _source(data["rcept_no"]),
    }


def get_financial_statements_range(client: FinancialClient, company: str, years: int = 5) -> dict:
    """최근 N개년 매출액/영업이익/당기순이익만 구조화해서 돌려준다 - 보고서 등 다른 Agent가
    자연어 답변을 파싱하지 않고 숫자만 바로 쓰려는 용도(agent/api.py의 /financials가 호출).
    사업보고서는 결산 다음 해에 공시되므로 최신 확정 연도는 작년이다. Agent의 도구 목록(TOOLS)에는
    일부러 안 올린다 - LLM이 호출하는 게 아니라 HTTP 요청이 바로 호출하는 전용 경로."""
    corp, error = _resolve_company(client, company)
    if error:
        return error
    latest_year = date.today().year - 1
    all_years = client.fetch_key_accounts_range(corp.corp_code, latest_year, years)
    filtered_years = {
        year: {k: v for k, v in accounts.items() if k in ("revenue", "operating_income", "net_income") and v is not None}
        for year, accounts in all_years.items()
    }
    return {
        "company": corp.corp_name,
        "stock_code": corp.stock_code,
        "unit": "원",
        "years": filtered_years,
    }


def get_financial_indicators(client: FinancialClient, company: str, bsns_year: int) -> dict:
    corp, error = _resolve_company(client, company)
    if error:
        return error
    indicators = client.fetch_financial_indicators(corp.corp_code, int(bsns_year))
    if not indicators:
        return {
            "company": corp.corp_name,
            "stock_code": corp.stock_code,
            "note": "해당 연도 재무지표 데이터가 없습니다.",
            "hint": f"bsns_year를 {int(bsns_year) - 1}로 바꿔 다시 시도하세요.",
        }
    # 이 지표 API 응답엔 rcept_no가 없어서, 같은 연도 주요계정 조회(보통 캐시 히트)에서 가져온다.
    _, accounts, _ = _fetch(client, company, bsns_year, "consolidated")
    source = _source(accounts["rcept_no"]) if accounts else {"report": "사업보고서", "rcept_no": None, "url": None}
    return {
        "company": corp.corp_name,
        "stock_code": corp.stock_code,
        "bsns_year": str(bsns_year),
        "indicators": indicators,
        "source": source,
    }


ANOMALY_Z_THRESHOLD = 2.0  # 표준정규분포에서 바깥쪽 ~5%에 해당 - 통계 교과서 기본값, 튜닝한 값 아님


def _sector_average_pct(
    client: FinancialClient, sector: str, exclude_stock_code: str, ratio_type: str, bsns_year: int, fs_type: str
) -> Optional[dict]:
    """같은 업종의 다른 파일럿 종목들로 bsns_year 기준 비율 평균/표준편차를 낸다. 조회가 실패한 회사는
    그냥 건너뛴다(업종 평균은 참고용 보강 정보라, 메인 조회처럼 재시도 힌트를 줄 필요는 없다).
    표준편차(stdev)는 이상치 탐지(z-score)에 쓰는데, 표본이 2개 미만이면 정의가 안 되니 None."""
    values = []
    for peer in PILOT_COMPANIES:
        if peer["sector"] != sector or peer["stock_code"] == exclude_stock_code:
            continue
        _, data, error = _fetch(client, peer["stock_code"], bsns_year, fs_type)
        if error:
            continue
        accounts = data["years"].get(str(bsns_year))
        if not accounts:
            continue
        value_pct = compute_ratio(ratio_type, accounts)["value_pct"]
        if value_pct is not None:
            values.append(value_pct)
    if not values:
        return None
    return {
        "value_pct": round(sum(values) / len(values), 2),
        "sample_size": len(values),
        "stdev": round(statistics.stdev(values), 4) if len(values) >= 2 else None,
        "values": values,  # 순위/백분위 계산용 - 최종 출력에는 안 넣음
    }


def _detect_anomaly(value_pct: Optional[float], sector_avg: dict) -> Optional[dict]:
    """회사 수치가 같은 업종 분포에서 통계적으로 튀는지 z-score로 판정한다.
    표본이 적거나(표준편차 미정) 전부 똑같은 값이면(표준편차 0) 판정을 안 하고 None -
    IsolationForest 같은 모델은 표본 10개 안팎(파일럿 업종당 최대 9개 peer)에서는
    과적합되기 쉬워서, 해석 가능한 통계(z-score)가 이 규모엔 더 정직한 선택."""
    stdev = sector_avg.get("stdev")
    if value_pct is None or not stdev:
        return None
    z = (value_pct - sector_avg["value_pct"]) / stdev
    is_anomaly = abs(z) > ANOMALY_Z_THRESHOLD
    result = {"z_score": round(z, 2), "is_anomaly": is_anomaly}
    if is_anomaly:
        result["note"] = f"업종 평균에서 {abs(z):.1f} 표준편차 떨어져 있어 통계적으로 특이한 값입니다."
    return result


def _sector_rank(value_pct: Optional[float], peer_values: list[float]) -> Optional[dict]:
    """같은 업종(자신 포함) 내에서 값이 몇 위/상위 몇 %인지. 수치가 클수록 상위로 매긴다 -
    부채비율처럼 낮을수록 좋은 지표의 "좋다/나쁘다" 해석은 여기서 하지 않는다."""
    if value_pct is None or not peer_values:
        return None
    all_values = sorted(peer_values + [value_pct], reverse=True)
    rank = all_values.index(value_pct) + 1
    total = len(all_values)
    return {"rank": rank, "of": total, "percentile_top_pct": round(rank / total * 100, 1)}


def calc_financial_ratio(
    client: FinancialClient, company: str, ratio_type: str, bsns_year: int, fs_type: str = "consolidated"
) -> dict:
    if ratio_type not in RATIOS:
        return {"error": f"지원하지 않는 비율입니다: {ratio_type}", "hint": f"지원: {', '.join(RATIOS)}"}
    corp, data, error = _fetch(client, company, bsns_year, fs_type)
    if error:
        return error
    results = []
    for year in sorted(data["years"]):
        item = compute_ratio(ratio_type, data["years"][year])
        year_result = {"year": year, **{k: item[k] for k in ("value_pct", "inputs") if k in item}, **({"note": item["note"]} if "note" in item else {})}
        if ratio_type == "roe":
            dupont = compute_dupont(data["years"][year])
            if dupont:
                year_result["dupont"] = dupont
        results.append(year_result)
    sample = compute_ratio(ratio_type, next(iter(data["years"].values())))
    out = {
        "company": corp.corp_name,
        "stock_code": corp.stock_code,
        "ratio": sample["ratio"],
        "formula": sample["formula"],
        "fs_type": _FS_LABEL[data["fs_div"]],
        "unit_of_inputs": "원",
        "results": results,
        "source": _source(data["rcept_no"]),
    }
    sector = _SECTOR_BY_STOCK.get(corp.stock_code)
    if sector:
        avg = _sector_average_pct(client, sector, corp.stock_code, ratio_type, bsns_year, fs_type)
        if avg:
            out["sector"] = sector
            out["sector_avg_pct"] = avg["value_pct"]
            out["sector_sample_size"] = avg["sample_size"]
            anomaly = _detect_anomaly(sample["value_pct"], avg)
            if anomaly:
                out["anomaly"] = anomaly
            rank = _sector_rank(sample["value_pct"], avg["values"])
            if rank:
                out["sector_rank"] = rank
    return out


def detect_financial_anomaly(client: FinancialClient, company: str, bsns_year: int) -> dict:
    corp, error = _resolve_company(client, company)
    if error:
        return error
    sector = _SECTOR_BY_STOCK.get(corp.stock_code)
    if sector not in ML_SUPPORTED_SECTORS:
        return {
            "company": corp.corp_name,
            "stock_code": corp.stock_code,
            "note": (
                f"'{sector}' 업종은 지원하지 않습니다." if sector else f"'{corp.corp_name}'은 파일럿 종목이 아닙니다."
            ) + f" IT·자동차·2차전지 파일럿 종목만 가능합니다({', '.join(sorted(ML_SUPPORTED_SECTORS))}).",
        }
    result = detect_multivariate_anomaly(client, sector, corp.stock_code, int(bsns_year))
    if result is None:
        return {
            "company": corp.corp_name,
            "stock_code": corp.stock_code,
            "note": "해당 연도 데이터가 없거나 업종 내 샘플이 부족해 판정할 수 없습니다.",
        }
    return {"company": corp.corp_name, "stock_code": corp.stock_code, "sector": sector, **result}


def vector_search(query: str, top_k: int = 5) -> dict:
    """document_chunks를 코사인 거리로 검색한다. DB가 없거나 색인된 청크가 없으면
    에러 대신 빈 결과를 돌려준다 - 아직 파싱/임베딩 워커가 없어 늘 비어있을 수 있어서
    "검색 실패"가 아니라 "아직 자료가 없다"로 다뤄야 한다."""
    try:
        from pipeline.db import get_cursor, search_similar_chunks
        from pipeline.embeddings import embed_text, to_pgvector_literal

        query_vector = to_pgvector_literal(embed_text(query))
        with get_cursor() as cur:
            rows = search_similar_chunks(cur, query_vector_literal=query_vector, top_k=top_k)
    except Exception:
        # DB 연결 예외 문자열에는 호스트/DB명/계정 같은 내부 정보가 그대로 들어있을 수 있다.
        # 서버 로그(exc_info)에만 남기고, 도구 결과(LLM 메시지 기록 -> /ask 응답으로 그대로
        # 나감)에는 일반화된 문구만 둔다.
        logger.debug("vector_search 실패 - 빈 결과로 처리", exc_info=True)
        return {"query": query, "hits": [], "note": "검색을 할 수 없습니다."}

    if not rows:
        return {"query": query, "hits": [], "note": "아직 색인된 공시 문서가 없습니다."}
    return {
        "query": query,
        "hits": [
            {"content": content, "section": section, "distance": round(float(distance), 4), "source": _source(rcept_no)}
            for rcept_no, section, content, distance in rows
        ],
    }


def run_tool(client: FinancialClient, name: str, args: dict) -> dict:
    """도구 이름과 인자를 받아 실행한다. 모든 실패는 error dict로 바꿔서 돌려준다."""
    try:
        if name == "search_company":
            return search_company(client, args["query"])
        if name == "get_financial_statements":
            return get_financial_statements(client, args["company"], args["bsns_year"], args.get("fs_type", "consolidated"))
        if name == "calc_financial_ratio":
            return calc_financial_ratio(
                client, args["company"], args["ratio_type"], args["bsns_year"], args.get("fs_type", "consolidated")
            )
        if name == "detect_financial_anomaly":
            return detect_financial_anomaly(client, args["company"], args["bsns_year"])
        if name == "get_financial_indicators":
            return get_financial_indicators(client, args["company"], args["bsns_year"])
        if name == "vector_search":
            return vector_search(args["query"], args.get("top_k", 5))
        return {"error": f"알 수 없는 도구입니다: {name}"}
    except KeyError as exc:
        return {"error": f"필수 인자가 빠졌습니다: {exc}"}
    except DartApiError as exc:
        return {"error": f"DART API 오류: {exc}"}
    except requests.RequestException as exc:
        return {"error": f"DART 연결 오류: {exc}", "hint": "잠시 후 다시 시도하세요."}
