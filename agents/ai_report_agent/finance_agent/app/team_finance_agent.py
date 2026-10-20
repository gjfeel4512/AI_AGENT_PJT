"""팀 재무 Agent /financials의 연도별 매출액·영업이익·당기순이익을 읽는다."""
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


def fetch_financials(url, company_name, company_code, request, timeout=8, only_year=None, years=5):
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
            if year > request.as_of.year or (only_year is not None and year != only_year):
                continue
            for key, metric in (("revenue", "매출액"), ("operating_income", "영업이익"),
                                ("net_income", "당기순이익")):
                value = accounts.get(key)
                if value is None:
                    continue
                source_id = f"TEAM-FIN-{company_code}-{year}-{metric}"
                documents.append(Evidence(
                    source_id=source_id, company_code=company_code, kind="financial",
                    title=f"{year}년 연결 누적 {metric} (팀 재무 Agent)", url=http_request.full_url,
                    # 원 공시 공개일이 응답에 없으므로 기준일 당시 이용 가능 여부는 별도 확인 필요.
                    published_at=datetime.combine(request.as_of, time(), KST), published_precision="date",
                    collected_at=collected, coverage="body", provider="team-finance-agent", event_id=source_id,
                    content=(f"팀 재무 Agent(/financials)가 반환한 {year}년 연결 누적 "
                             f"{metric} {value}원. 원 공시 접수번호·공개일은 응답에 없어 미확인."),
                    financial=Financial(metric=metric, value=Decimal(str(value)) / Decimal(100_000_000),
                                        unit="억원", basis="연결", year=year, quarter=4, period="누적"),
                ))
        return documents
    except _FAILURE_MODES:
        raise ProviderError("팀 재무 Agent 연결 실패(상세 URL은 생략)") from None
