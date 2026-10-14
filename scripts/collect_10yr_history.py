"""파일럿 40개사의 10개년 주요계정이 실제로 결측 없이 들어오는지 확인하는 1회성 진단 스크립트.

fnlttSinglAcnt.json은 한 번 호출로 당기/전기/전전기 3개년이 같이 오므로, bsns_year를
3씩 건너뛰며 4번만 호출하면 10개년(예: 2025,2024,...,2016)을 전부 모을 수 있다.
결과는 영구 캐시(Postgres/corp_codes.json)에 쌓이므로 재실행해도 API 호출이 늘지 않는다.

사용법 (저장소 루트에서): python -m scripts.collect_10yr_history
"""
from __future__ import annotations

from datetime import date

from agent.env import load_env
from agent.financial.dart_financials import ACCOUNT_ALIASES, FS_CONSOLIDATED, FinancialClient
from pipeline.config.pilot_companies import PILOT_COMPANIES

NUM_YEARS = 10


def main() -> None:
    load_env()
    client = FinancialClient()
    latest_year = date.today().year - 1  # 올해 사업보고서는 아직 안 나왔을 가능성이 높음 - 작년부터

    wanted_years = {str(y) for y in range(latest_year - NUM_YEARS + 1, latest_year + 1)}
    rows = []  # (sector, name, {year: 완전/부분/결측})

    for company in PILOT_COMPANIES:
        candidates = client.find_company(company["stock_code"])
        if not candidates:
            print(f"! {company['name']}({company['stock_code']}) corp_code 못 찾음 - 건너뜀")
            continue
        corp_code = candidates[0].corp_code
        years = client.fetch_key_accounts_range(corp_code, latest_year, NUM_YEARS, FS_CONSOLIDATED)

        status_by_year = {}
        for y in sorted(wanted_years):
            accounts = years.get(y)
            if accounts is None:
                status_by_year[y] = "결측(상장前/데이터없음)"
            elif all(v is None for v in accounts.values()):
                status_by_year[y] = "전체None"
            elif any(v is None for v in accounts.values()):
                status_by_year[y] = "일부None"
            else:
                status_by_year[y] = "완전"
        rows.append((company["sector"], company["name"], status_by_year))

    print(f"\n조회 대상 연도: {sorted(wanted_years)}\n")
    header = "회사".ljust(14) + "".join(y[-2:].rjust(6) for y in sorted(wanted_years))
    print(header)
    for sector, name, status_by_year in rows:
        marks = "".join(_mark(status_by_year[y]).rjust(6) for y in sorted(wanted_years))
        print(f"[{sector}] {name}".ljust(14) + marks)

    total_cells = len(rows) * NUM_YEARS
    complete_cells = sum(1 for _, _, s in rows for v in s.values() if v == "완전")
    print(f"\n완전 데이터 비율: {complete_cells}/{total_cells} ({complete_cells / total_cells:.0%})")
    print(f"확인한 계정 키: {list(ACCOUNT_ALIASES)}")


def _mark(status: str) -> str:
    return {"완전": "OK", "일부None": "일부", "전체None": "0건", "결측(상장前/데이터없음)": "-"}[status]


if __name__ == "__main__":
    main()
