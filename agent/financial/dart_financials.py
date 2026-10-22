"""DART 주요계정 API 기반 재무 데이터 조회.

- 기업명 -> corp_code 검색 (corpCode.xml을 내려받아 로컬에 캐시)
- 사업보고서 기준 주요계정(fnlttSinglAcnt.json) 조회.
  한 번 호출로 당기/전기/전전기 3개년 값이 함께 내려온다.

공식 가이드: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019016
"""
from __future__ import annotations

import csv
import json
import logging
import os
import re
from pathlib import Path
from typing import Optional

from pipeline.dart_client import STATUS_NO_DATA, STATUS_OK, CorpInfo, DartApiError, DartClient

logger = logging.getLogger(__name__)

REPRT_ANNUAL = "11011"  # 사업보고서
FS_CONSOLIDATED = "CFS"  # 연결재무제표
FS_SEPARATE = "OFS"  # 별도(개별)재무제표

# fnlttCmpnyIndx.json(단일회사 전체 재무지표)의 카테고리 코드.
INDICATOR_CATEGORIES: dict[str, str] = {
    "수익성": "M210000",
    "안정성": "M220000",
    "성장성": "M230000",
    "활동성": "M240000",
}

# 우리가 쓰는 내부 키 -> DART account_nm 후보 (공백 제거 후 비교)
ACCOUNT_ALIASES: dict[str, list[str]] = {
    "revenue": ["매출액", "수익(매출액)", "영업수익"],
    "operating_income": ["영업이익", "영업이익(손실)"],
    "net_income": ["당기순이익", "당기순이익(손실)", "연결당기순이익"],
    "total_assets": ["자산총계"],
    "total_liabilities": ["부채총계"],
    "total_equity": ["자본총계"],
    "current_assets": ["유동자산"],
    "current_liabilities": ["유동부채"],
}

def _load_company_aliases(
    path: Optional[Path] = None,
) -> tuple[dict[str, str], tuple[tuple[str, str], ...], dict[str, list[str]]]:
    """company_aliases.csv에서 닉네임/접두사 변형/그룹명 힌트를 읽는다.

    예전엔 이 테이블들이 코드에 하드코딩돼 있어서 팀원이 별칭 하나 추가하려면 Python을
    고쳐야 했다. CSV로 빼서 코드 수정 없이(PR에서 데이터 한 줄 리뷰만으로) 추가할 수 있게
    했다 - 새 의존성(PyYAML 등) 없이 stdlib csv로 충분한 규모라 YAML은 안 씀."""
    path = path or Path(__file__).with_name("company_aliases.csv")
    nicknames: dict[str, str] = {}
    prefixes: list[tuple[str, str]] = []
    groups: dict[str, list[str]] = {}
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["type"] == "nickname":
                nicknames[row["key"]] = row["value"]
            elif row["type"] == "prefix":
                prefixes.append((row["key"], row["value"]))
            elif row["type"] == "group":
                groups[row["key"]] = row["value"].split("|")
    return nicknames, tuple(prefixes), groups


# DART에는 영문 약칭이 한글로 등록된 회사가 많다 (예: SK하이닉스 -> 에스케이하이닉스).
# 흔히 쓰는 줄임말이 DART 등록명과 달라서, substring 매칭이 엉뚱한 회사(예: 현대차증권)로
# 새는 경우도 있다(exact-match 단계에서 먼저 걸리도록 등록명을 닉네임으로 추가). 전부
# company_aliases.csv에서 읽는다.
_NICKNAME_ALIASES, _PREFIX_ALIASES, GROUP_HINTS = _load_company_aliases()


class NoDataError(RuntimeError):
    """해당 연도의 사업보고서 재무 데이터가 없을 때."""


def parse_amount(raw) -> Optional[int]:
    """DART 금액 문자열('1,234', '-', '(1,234)', '-1,234')을 정수(원)로 바꾼다. 값이 없으면 None."""
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "")
    if s in ("", "-"):
        return None
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        value = int(s)
    except ValueError:
        try:
            value = int(float(s))
        except ValueError:
            return None
    return -value if negative else value


def _norm(text: str) -> str:
    text = re.sub(r"\(주\)|주식회사", "", text or "")
    return re.sub(r"\s+", "", text).lower()


def _name_variants(query: str) -> list[str]:
    variants = [query]
    if query in _NICKNAME_ALIASES:
        variants.append(_NICKNAME_ALIASES[query])
    upper = query.upper()
    for short, full in _PREFIX_ALIASES:
        if upper.startswith(short):
            variants.append(full + query[len(short):])
        if query.startswith(full):
            variants.append(short + query[len(full):])
    return variants


def parse_key_accounts(rows: list[dict], bsns_year: int, fs_div: str = FS_CONSOLIDATED) -> dict:
    """fnlttSinglAcnt.json의 list를 {연도: {계정키: 금액}} 형태로 정리한다.

    요청한 fs_div(연결/별도)가 없으면 반대쪽으로 대체하고, 실제로 쓴 값을 fs_div로 돌려준다.
    """
    chosen = [r for r in rows if r.get("fs_div") == fs_div]
    used = fs_div
    if not chosen:
        used = FS_SEPARATE if fs_div == FS_CONSOLIDATED else FS_CONSOLIDATED
        chosen = [r for r in rows if r.get("fs_div") == used]
    if not chosen:
        raise NoDataError(f"{bsns_year}년 사업보고서의 연결/별도 주요계정 데이터가 없습니다.")

    year_columns = {
        "thstrm_amount": bsns_year,
        "frmtrm_amount": bsns_year - 1,
        "bfefrmtrm_amount": bsns_year - 2,
    }
    years: dict[str, dict[str, Optional[int]]] = {str(y): {} for y in year_columns.values()}
    for key, aliases in ACCOUNT_ALIASES.items():
        alias_set = {_norm(a) for a in aliases}
        row = next((r for r in chosen if _norm(r.get("account_nm", "")) in alias_set), None)
        for column, year in year_columns.items():
            years[str(year)][key] = parse_amount(row.get(column)) if row else None

    return {"fs_div": used, "rcept_no": chosen[0].get("rcept_no"), "years": years}


class FinancialClient(DartClient):
    """DartClient에 기업명 검색과 재무 주요계정 조회를 더한 클라이언트."""

    def __init__(self, api_key: Optional[str] = None, cache_dir: Optional[str] = None, timeout: int = 30):
        super().__init__(api_key=api_key, timeout=timeout)
        self.cache_dir = Path(cache_dir or os.environ.get("AGENT_CACHE_DIR", ".cache"))
        self._corps: Optional[list[CorpInfo]] = None
        self._accounts_cache: dict[tuple, dict] = {}

    # --- 기업 검색 -------------------------------------------------------
    def corp_index(self) -> list[CorpInfo]:
        """DART 공시대상 전체 기업 목록(상장사 + 비상장 사업보고서 제출대상법인 포함).

        비바리퍼블리카(토스)처럼 비상장인데도 주주수/자산총액 요건으로 사업보고서를 내는
        대형 비상장사도 검색되게, 상장 여부로 거르지 않는다(stock_code 유무와 무관하게 전부
        포함 - 2026-10 확인: 비바리퍼블리카도 2023년부터 사업보고서 데이터가 실제로 있음).
        처음 한 번만 DART에서 받고 이후엔 로컬 캐시를 쓴다."""
        if self._corps is not None:
            return self._corps
        cache_file = self.cache_dir / "corp_codes.json"
        if cache_file.exists():
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            self._corps = [CorpInfo(**item) for item in data]
            return self._corps
        all_corps = self.fetch_corp_codes()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            json.dumps([c.__dict__ for c in all_corps], ensure_ascii=False), encoding="utf-8"
        )
        self._corps = all_corps
        return all_corps

    def find_company(self, query: str, limit: int = 5) -> list[CorpInfo]:
        """회사명, 6자리 종목코드, 8자리 corp_code 중 무엇이든 받아서 후보를 돌려준다."""
        q = (query or "").strip()
        index = self.corp_index()
        if re.fullmatch(r"\d{6}", q):
            return [c for c in index if c.stock_code == q][:limit]
        if re.fullmatch(r"\d{8}", q):
            return [c for c in index if c.corp_code == q][:limit]
        wanted = {_norm(v) for v in _name_variants(q)}
        exact = [c for c in index if _norm(c.corp_name) in wanted]
        if exact:
            # 이름이 완전히 같은 비상장 회사가 따로 등록돼 있는 경우가 있다(예: "카카오"가
            # 상장사 035720과 비상장 회사 둘 다로 존재, 2026-10-20 확인). 상장사가 하나라도
            # 있으면 그쪽이 사용자가 말하려던 회사일 가능성이 압도적으로 높아 그쪽만 돌려준다.
            # 전부 비상장이면(토스처럼 유일한 비상장 대형사) 기존처럼 전체를 돌려준다.
            listed = [c for c in exact if c.stock_code]
            return (listed or exact)[:limit]
        return [c for c in index if any(w and w in _norm(c.corp_name) for w in wanted)][:limit]

    # --- 재무 주요계정 ---------------------------------------------------
    def fetch_key_accounts(self, corp_code: str, bsns_year: int, fs_div: str = FS_CONSOLIDATED) -> dict:
        """사업보고서 기준 주요계정 3개년치를 조회한다.
        메모리 캐시 -> Postgres 캐시(agent_financial_cache) -> DART 실시간 호출 순으로 찾는다.
        사업보고서 숫자는 공시 후 안 바뀌므로 한번 받으면 영구 캐시해도 된다.
        DB가 안 떠 있어도(docker-compose 미기동 등) 조용히 실시간 호출로 넘어간다."""
        cache_key = (corp_code, bsns_year, fs_div)
        if cache_key in self._accounts_cache:
            return self._accounts_cache[cache_key]

        cached = self._read_db_cache(corp_code, bsns_year, fs_div)
        if cached is not None:
            self._accounts_cache[cache_key] = cached
            return cached

        data = self._get(
            "fnlttSinglAcnt.json",
            corp_code=corp_code,
            bsns_year=str(bsns_year),
            reprt_code=REPRT_ANNUAL,
        ).json()
        status = data.get("status")
        if status == STATUS_NO_DATA:
            raise NoDataError(f"{bsns_year}년 사업보고서 재무 데이터가 없습니다.")
        if status != STATUS_OK:
            raise DartApiError(f"DART API 오류 status={status} message={data.get('message')}")
        result = parse_key_accounts(data.get("list", []), bsns_year, fs_div)
        self._accounts_cache[cache_key] = result
        self._write_db_cache(corp_code, bsns_year, fs_div, result)
        return result

    def fetch_financial_indicators(self, corp_code: str, bsns_year: int) -> dict[str, dict[str, float]]:
        """DART가 자체 계산해둔 재무지표(수익성/안정성/성장성/활동성, 50개+)를 가져온다.

        calc_financial_ratio/ratios.py가 계정값으로 직접 나눠서 계산하는 것과는 별개 소스라
        교차검증용으로도 쓸 수 있고, 이자보상배율·당좌비율·배당성향·재고자산회전율처럼 우리가
        안 만든 지표도 여기 있다. 금융업종은 매출액 기반 지표(순이익률 등)가 DART 쪽 계산에서도
        비어있다(ROE 등 자본 기반 지표는 정상) - fnlttSinglAcnt.json과 같은 근본 원인으로 보임.
        카테고리별로 데이터가 없으면(STATUS_NO_DATA) 그 카테고리만 건너뛴다."""
        result: dict[str, dict[str, float]] = {}
        for category, idx_cl_code in INDICATOR_CATEGORIES.items():
            data = self._get(
                "fnlttCmpnyIndx.json", corp_code=corp_code, bsns_year=str(bsns_year),
                reprt_code=REPRT_ANNUAL, idx_cl_code=idx_cl_code,
            ).json()
            status = data.get("status")
            if status == STATUS_NO_DATA:
                continue
            if status != STATUS_OK:
                raise DartApiError(f"DART API 오류 status={status} message={data.get('message')}")
            values: dict[str, float] = {}
            for item in data.get("list", []):
                raw = item.get("idx_val")
                if not raw:
                    continue
                try:
                    values[item["idx_nm"]] = float(raw)
                except ValueError:
                    continue
            if values:
                result[category] = values
        return result

    def fetch_key_accounts_range(
        self, corp_code: str, latest_year: int, num_years: int = 10, fs_div: str = FS_CONSOLIDATED
    ) -> dict[str, dict]:
        """latest_year부터 과거 num_years개년치를 모은다.

        fnlttSinglAcnt.json은 한 번 호출로 당기/전기/전전기 3개년이 같이 오므로, bsns_year를
        3씩 건너뛰며 호출하면 적은 호출 수로 여러 해를 채울 수 있다. 상장 전이라 특정 call_year에
        보고서가 없으면 NoDataError가 나는데, 그 호출이 커버하던 3개년(당기/전기/전전기)이
        통째로 빠지고 나머지 호출의 연도는 그대로 돌아간다."""
        oldest_year = latest_year - num_years + 1
        years: dict[str, dict] = {}
        for call_year in range(latest_year, oldest_year - 1, -3):
            try:
                result = self.fetch_key_accounts(corp_code, call_year, fs_div)
            except NoDataError:
                continue
            for year, accounts in result["years"].items():
                if int(year) >= oldest_year:
                    years[year] = accounts
        return years

    def _read_db_cache(self, corp_code: str, bsns_year: int, fs_div: str) -> Optional[dict]:
        try:
            from pipeline.db import get_cached_accounts, get_cursor

            with get_cursor() as cur:
                return get_cached_accounts(cur, corp_code=corp_code, bsns_year=bsns_year, fs_type=fs_div)
        except Exception:
            logger.debug("Postgres 캐시 조회 실패 - 실시간 호출로 진행", exc_info=True)
            return None

    def _write_db_cache(self, corp_code: str, bsns_year: int, fs_div: str, result: dict) -> None:
        try:
            from pipeline.db import get_cursor, set_cached_accounts

            with get_cursor(commit=True) as cur:
                set_cached_accounts(cur, corp_code=corp_code, bsns_year=bsns_year, fs_type=fs_div, payload=result)
        except Exception:
            logger.debug("Postgres 캐시 저장 실패 - 무시하고 계속", exc_info=True)
