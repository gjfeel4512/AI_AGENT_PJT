import os
import traceback
from unittest.mock import MagicMock, patch

import requests

from pipeline.dart_client import DartApiError, DartClient


def test_init_reads_api_key_from_secrets_manager_when_arn_set():
    with patch.dict(os.environ, {"DART_API_KEY_SECRET_ARN": "arn:aws:secretsmanager:us-west-1:1:secret:x"}, clear=True):
        with patch("boto3.client") as mock_boto_client:
            mock_boto_client.return_value.get_secret_value.return_value = {"SecretString": '{"DART_API_KEY": "secret-key-value"}'}
            client = DartClient()
    assert client.api_key == "secret-key-value"


def test_init_falls_back_to_plain_env_var_without_secret_arn():
    with patch.dict(os.environ, {"DART_API_KEY": "plain-key"}, clear=True):
        client = DartClient()
    assert client.api_key == "plain-key"


def test_session_retries_on_transient_server_errors():
    """일시적 5xx/429/타임아웃에 재시도가 실제로 걸려있는지 (아니면 한 번 실패로 Agent
    턴 예산을 그냥 날린다) - requests_mock 등 새 의존성 없이 세션 설정 자체를 검증한다."""
    client = DartClient(api_key="test-key")
    adapter = client._session.get_adapter("https://opendart.fss.or.kr/api/list.json")
    retry = adapter.max_retries

    assert retry.total == 3
    assert {429, 500, 502, 503, 504} <= set(retry.status_forcelist)


def test_search_filings_parses_real_response_shape_without_pblntf_ty():
    # 실제 DART list.json 응답 항목에는 pblntf_ty가 없다(요청 필터 값일 뿐 echo 안 됨,
    # 2026-10-14 실제 호출로 확인) - 요청 때 쓴 값을 Filing에 붙여줘야 한다.
    client = DartClient(api_key="test-key")
    fake_response = MagicMock()
    fake_response.json.return_value = {
        "status": "000",
        "total_page": 1,
        "list": [
            {
                "corp_code": "00126380", "corp_name": "삼성전자", "stock_code": "005930",
                "corp_cls": "Y", "report_nm": "사업보고서 (2025.12)",
                "rcept_no": "20260310002820", "flr_nm": "삼성전자", "rcept_dt": "20260310", "rm": "연",
            }
        ],
    }
    client._get = MagicMock(return_value=fake_response)

    filings = client.search_filings(corp_code="00126380", bgn_de="20260101", end_de="20261014", pblntf_ty="A")
    assert len(filings) == 1
    assert filings[0].rcept_no == "20260310002820"
    assert filings[0].pblntf_ty == "A"


def test_get_does_not_leak_api_key_on_request_failure():
    # requests 예외의 str()/response.url엔 요청 쿼리(crtfc_key=API 키)가 그대로 들어있어,
    # 그대로 올리면 logger.exception()이 CloudWatch에 키를 찍어버린다.
    client = DartClient(api_key="super-secret-key")
    client._session.get = MagicMock(
        side_effect=requests.exceptions.ConnectionError(
            "https://opendart.fss.or.kr/api/list.json?crtfc_key=super-secret-key"
        )
    )
    try:
        client._get("list.json")
        assert False, "DartApiError가 발생해야 한다"
    except DartApiError as exc:
        assert "super-secret-key" not in str(exc)
        # "raise ... from None"은 __context__ 자체는 못 지우지만 __suppress_context__를
        # 세워서, logging.exception()이 쓰는 기본 traceback 포맷터가 체이닝된 원본 예외를
        # 출력하지 않게 한다 - 그게 없으면 위 assert만으론 키 유출을 못 막는다.
        assert exc.__suppress_context__ is True
        formatted = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        assert "super-secret-key" not in formatted


if __name__ == "__main__":
    test_session_retries_on_transient_server_errors()
    print("ok")
