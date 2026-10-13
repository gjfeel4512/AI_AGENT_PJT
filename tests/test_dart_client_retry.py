import os
from unittest.mock import patch

from pipeline.dart_client import DartClient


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


if __name__ == "__main__":
    test_session_retries_on_transient_server_errors()
    print("ok")
