import os
from unittest.mock import patch

import pipeline.db as db


def test_connect_uses_secrets_manager_when_arn_set():
    creds = {"host": "rds.example.com", "port": 5432, "dbname": "agent_financial", "username": "agent_app", "password": "x"}
    with patch.dict(os.environ, {"VECTOR_DB_SECRET_ARN": "arn:aws:secretsmanager:us-west-1:1:secret:x"}), \
         patch("pipeline.db._creds_from_secrets_manager", return_value=creds) as mock_fetch, \
         patch("pipeline.db.psycopg2.connect") as mock_connect:
        db._connect()

    mock_fetch.assert_called_once_with("arn:aws:secretsmanager:us-west-1:1:secret:x")
    mock_connect.assert_called_once_with(host="rds.example.com", port=5432, dbname="agent_financial", user="agent_app", password="x")


def test_connect_falls_back_to_env_vars_without_secret_arn():
    env = {"VECTOR_DB_HOST": "vector-db", "VECTOR_DB_PORT": "5433", "VECTOR_DB_NAME": "d", "VECTOR_DB_USER": "u", "VECTOR_DB_PASSWORD": "p"}
    with patch.dict(os.environ, env, clear=True), patch("pipeline.db.psycopg2.connect") as mock_connect:
        db._connect()

    mock_connect.assert_called_once_with(host="vector-db", port=5433, dbname="d", user="u", password="p")


if __name__ == "__main__":
    test_connect_uses_secrets_manager_when_arn_set()
    test_connect_falls_back_to_env_vars_without_secret_arn()
    print("ok")
