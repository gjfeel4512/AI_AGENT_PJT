"""DART(전자공시시스템) Open API 클라이언트.

공식 개발가이드: https://opendart.fss.or.kr/guide/main.do
API 키는 https://opendart.fss.or.kr 에서 무료로 발급받아 DART_API_KEY 환경변수로 주입한다.

이 모듈은 Airflow에 의존하지 않는 순수 파이썬이라, DAG 밖에서도
(예: 로컬 테스트, 다른 워커) 그대로 재사용할 수 있다.
"""
from __future__ import annotations

import io
import logging
import os
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

BASE_URL = "https://opendart.fss.or.kr/api"

# DART가 반환하는 status 코드 중 "정상적으로 빈 결과"인 경우.
# (013 = 조회된 데이타가 없습니다 — 에러가 아니라 그냥 검색 결과가 0건이라는 뜻)
STATUS_OK = "000"
STATUS_NO_DATA = "013"


class DartApiError(RuntimeError):
    """DART API가 정상(000)도 빈결과(013)도 아닌 status를 반환했을 때 발생."""


def _dart_api_key_from_env() -> str:
    """EKS에선 DART_API_KEY_SECRET_ARN(IRSA로 Secrets Manager 접근)을 쓰고, 로컬
    docker-compose/CLI에선 DART_API_KEY 평문 env var를 그대로 쓴다(vector_db 자격증명과
    같은 패턴 - pipeline/db.py의 VECTOR_DB_SECRET_ARN 참고)."""
    secret_arn = os.environ.get("DART_API_KEY_SECRET_ARN")
    if not secret_arn:
        return os.environ["DART_API_KEY"]
    import json

    import boto3  # 로컬에서 평문 env var만 쓰면 boto3 없이도 동작하게 지연 임포트

    client = boto3.client("secretsmanager")
    secret = client.get_secret_value(SecretId=secret_arn)
    return json.loads(secret["SecretString"])["DART_API_KEY"]


@dataclass
class CorpInfo:
    corp_code: str  # DART 내부 고유번호 (8자리) — 다른 API를 호출할 때 이 값을 씀
    corp_name: str
    stock_code: Optional[str]  # 비상장사면 None
    modify_date: str


@dataclass
class Filing:
    corp_code: str
    corp_name: str
    rcept_no: str  # 접수번호 (14자리) — 원문 다운로드 시 이 값을 씀
    report_nm: str
    rcept_dt: str  # YYYYMMDD
    pblntf_ty: str


class DartClient:
    def __init__(self, api_key: Optional[str] = None, timeout: int = 30):
        self.api_key = api_key or _dart_api_key_from_env()
        self.timeout = timeout
        self._session = requests.Session()
        # DART는 공공 API라 가끔 일시적 5xx/타임아웃이 난다. 재시도 없이는 그런 일시적
        # 실패 하나가 Agent의 max_tool_calls_per_turn/max_turns 예산을 그냥 날려버린다.
        retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
        self._session.mount("https://", HTTPAdapter(max_retries=retry))

    def _get(self, path: str, **params) -> requests.Response:
        query = {"crtfc_key": self.api_key}
        query.update({k: v for k, v in params.items() if v is not None})
        try:
            resp = self._session.get(f"{BASE_URL}/{path}", params=query, timeout=self.timeout)
            resp.raise_for_status()
        except requests.exceptions.RequestException:
            # requests 예외의 str()/response.url에는 요청 쿼리(crtfc_key=API 키)가 그대로
            # 들어있어, 그대로 올리면 logger.exception()이 로그에 키를 찍어버린다. "from
            # None"으로 원본 예외 체이닝까지 끊어야 traceback에도 안 남는다.
            raise DartApiError(f"DART API 요청 실패: {path} (URL/키는 로그에 남기지 않음)") from None
        return resp

    def fetch_corp_codes(self) -> list[CorpInfo]:
        """전체 공시대상 회사의 고유번호 목록을 받아온다 (응답: ZIP 안에 XML 1개)."""
        resp = self._get("corpCode.xml")
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            xml_bytes = zf.read(zf.namelist()[0])
        root = ET.fromstring(xml_bytes)

        corps: list[CorpInfo] = []
        for node in root.findall("list"):
            stock_code = (node.findtext("stock_code", "") or "").strip() or None
            corps.append(
                CorpInfo(
                    corp_code=(node.findtext("corp_code", "") or "").strip(),
                    corp_name=(node.findtext("corp_name", "") or "").strip(),
                    stock_code=stock_code,
                    modify_date=(node.findtext("modify_date", "") or "").strip(),
                )
            )
        logger.info("corpCode.xml: %d개 회사 로드", len(corps))
        return corps

    def search_filings(
        self,
        corp_code: str,
        bgn_de: str,
        end_de: str,
        pblntf_ty: Optional[str] = None,
        pblntf_detail_ty: Optional[str] = None,
        page_count: int = 100,
    ) -> list[Filing]:
        """지정 기간 동안의 공시 목록을 조회한다 (여러 페이지면 자동으로 이어붙임)."""
        filings: list[Filing] = []
        page_no = 1
        while True:
            resp = self._get(
                "list.json",
                corp_code=corp_code,
                bgn_de=bgn_de,
                end_de=end_de,
                pblntf_ty=pblntf_ty,
                pblntf_detail_ty=pblntf_detail_ty,
                page_no=page_no,
                page_count=page_count,
            )
            data = resp.json()
            status = data.get("status")
            if status == STATUS_NO_DATA:
                break
            if status != STATUS_OK:
                raise DartApiError(f"DART API 오류 status={status} message={data.get('message')}")

            for item in data.get("list", []):
                # list.json 응답 항목에는 pblntf_ty가 안 들어있다(요청 필터 값일 뿐 echo 안 됨,
                # 2026-10-14 실제 응답으로 확인) - 요청 때 쓴 값을 그대로 붙여준다.
                filings.append(
                    Filing(
                        corp_code=item["corp_code"],
                        corp_name=item["corp_name"],
                        rcept_no=item["rcept_no"],
                        report_nm=item["report_nm"],
                        rcept_dt=item["rcept_dt"],
                        pblntf_ty=pblntf_ty,
                    )
                )

            total_page = int(data.get("total_page", 1) or 1)
            if page_no >= total_page:
                break
            page_no += 1

        return filings

    def download_document(self, rcept_no: str) -> bytes:
        """공시서류 원문을 ZIP(binary) 그대로 반환한다. 호출부에서 압축을 풀어 파싱한다."""
        resp = self._get("document.xml", rcept_no=rcept_no)
        return resp.content
