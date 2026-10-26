"""프로젝트 .env만 명시적으로 읽는다. 설정값/키를 출력하지 않는다."""
import os
from pathlib import Path
from pydantic import Field
from .schemas import StrictModel

ROOT = Path(__file__).resolve().parents[1]

def load_project_env():
    path = ROOT / '.env'
    if path.exists():
        from dotenv import load_dotenv
        load_dotenv(path, override=False)
    # 사용자가 제공한 기존 이름도 프로젝트 실행 안에서만 별칭으로 지원.
    aliases = {'FINANCE_AWS_REGION':'AWS_REGION', 'FINANCE_BEDROCK_MODEL_ID':'BEDROCK_CHAT_MODEL',
               'FINANCE_DATABASE_URL':'DATABASE_URL', 'FINANCE_DART_API_KEY':'DART_API_KEY'}
    for target, source in aliases.items():
        if not os.environ.get(target) and os.environ.get(source):
            os.environ[target] = os.environ[source]

def required(name):
    value = os.environ.get(name)
    if not value:
        raise ValueError(f'{name} 설정이 필요합니다(키 값은 채팅에 보내지 마세요)')
    return value

class DataLimits(StrictModel):
    http_calls: int = Field(default=20, ge=1, le=100)
    timeout: float = Field(default=8, gt=0, le=30)
    response_bytes: int = Field(default=15000000, ge=1024)
    zip_bytes: int = Field(default=50000000, ge=1024)
    pages: int = Field(default=2, ge=1, le=10)
    news: int = Field(default=8, ge=1, le=20)
    business_searches: int = Field(default=8, ge=0, le=10)
    disclosures: int = Field(default=6, ge=1, le=10)
    bodies: int = Field(default=2, ge=0, le=5)
    body_chars: int = Field(default=2500, ge=100, le=10000)
    cache_ttl: int = Field(default=3600, ge=0)

    @classmethod
    def from_env(cls):
        return cls(**{k: os.environ['FINANCE_DATA_' + k.upper()]
                      for k in cls.model_fields if 'FINANCE_DATA_' + k.upper() in os.environ})
