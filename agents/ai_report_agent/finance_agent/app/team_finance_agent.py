"""팀 재무 Agent의 /financials 호출. DART 직접 파싱(app/dart.py)은 매출액/영업이익만
지원하고 당기순이익이 없어서, 팀 Agent가 DART 사업보고서 기준으로 계산해 돌려주는
당기순이익만 받아 Evidence로 감싼다. 팀 Agent는 사내망에서만 열려 있는 HTTP(ALB,
TLS 없음)라 HttpClient(HTTPS 전용, GET 전용)는 재사용하지 않는다.
"""
import json
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from urllib.error import URLError
from urllib.request import Request as HttpRequest, urlopen

from .http_client import ProviderError
from .schemas import Evidence, Financial, KST

# 연결 실패뿐 아니라 200을 받았는데 형식이 어긋난 응답(연도/금액 타입 오류, 스키마 위반)도
# 전부 ProviderError로 묶는다 - 팀 Agent 쪽 문제로 리포트 생성 전체가 깨지면 안 됨.
_FAILURE_MODES = (URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError,
                   ValueError, TypeError, KeyError, InvalidOperation)


def fetch_net_income(url, company_name, company_code, request, timeout=8, only_year=None, years=5):
    try:
        body = json.dumps({"company": company_name, "years": years}).encode()
        http_request = HttpRequest(url.rstrip("/") + "/financials", data=body,
                                    headers={"Content-Type": "application/json"})
        with urlopen(http_request, timeout=timeout) as response:
            payload = json.loads(response.read())
        collected = datetime.now(KST)
        documents = []
        for year_text, accounts in payload.get("years", {}).items():
            year = int(year_text)
            value = accounts.get("net_income")
            if value is None or year > request.as_of.year or (only_year is not None and year != only_year):
                continue
            source_id = f"TEAM-FIN-{company_code}-{year}-당기순이익"
            documents.append(Evidence(
                source_id=source_id, company_code=company_code, kind="financial",
                title=f"{year}년 연결 누적 당기순이익 (팀 재무 Agent)", url=http_request.full_url,
                # 팀 Agent 응답에 원 공시 접수일자가 없어 조회 시점(as_of)으로 대신한다 - 정확한
                # 공시일로 가장하지 않음.
                published_at=datetime.combine(request.as_of, time(), KST), published_precision="date",
                collected_at=collected, coverage="body", provider="team-finance-agent", event_id=source_id,
                content=(f"팀 재무 Agent(/financials)가 DART 사업보고서 기준으로 계산한 {year}년 연결 누적 "
                         f"당기순이익 {value}원. 원 공시 접수번호는 팀 Agent 응답에 없어 생략."),
                financial=Financial(metric="당기순이익", value=Decimal(value) / Decimal(100_000_000),
                                    unit="억원", basis="연결", year=year, quarter=4, period="누적"),
            ))
        return documents
    except _FAILURE_MODES:
        raise ProviderError("팀 재무 Agent 연결 실패(상세 URL은 생략)") from None
