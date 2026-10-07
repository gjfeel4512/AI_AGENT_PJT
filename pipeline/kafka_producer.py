"""Kafka producer 헬퍼. dart.filings.* 토픽에 JSON 메시지를 발행할 때 공통으로 쓴다."""
from __future__ import annotations

import json
import os

from kafka import KafkaProducer

_producer: KafkaProducer | None = None


def get_kafka_producer() -> KafkaProducer:
    """모듈 전역에서 하나만 만들어 재사용한다 (Airflow task마다 새로 만들면 연결 비용이 큼)."""
    global _producer
    if _producer is None:
        bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
        _producer = KafkaProducer(
            bootstrap_servers=bootstrap,
            key_serializer=lambda k: k.encode("utf-8") if k is not None else None,
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
        )
    return _producer
