"""pgvector RAG. 무료 해시 벡터는 어휘 유사도이며 의미 임베딩이 아니다."""
import hashlib
import math
import re
import os
from datetime import datetime, time, timedelta
from pathlib import Path
from .schemas import Evidence, KST
from .http_client import ProviderError

DIMENSIONS = 384

class HashEmbedding:
    name = 'local-hash-char-v1-384'
    dimensions = DIMENSIONS

    def embed(self, text):
        vector = [0.0] * self.dimensions
        words = re.findall(r'[a-z0-9]+|[가-힣]+', text.lower())
        features = []
        for word in words:
            features.append(word)
            if re.search('[가-힣]', word):
                features += [word[i:i+2] for i in range(len(word)-1)]
        for feature in features or ['빈자료']:
            digest = hashlib.sha256(feature.encode()).digest()
            vector[int.from_bytes(digest[:4], 'big') % self.dimensions] += 1 if digest[4] % 2 else -1
        norm = math.sqrt(sum(x*x for x in vector)) or 1
        return [x/norm for x in vector]

def chunks(document, size=600):
    text = document.title + '\n' + document.content
    return [text[i:i+size] for i in range(0, len(text), size)]

class PgVectorSearch:
    def __init__(self, dsn, embedder=None):
        self.dsn = dsn
        self.embedder = embedder or HashEmbedding()
        if self.embedder.dimensions != DIMENSIONS:
            raise ValueError('벡터 차원이 스키마와 다릅니다')
        self.embedding_calls = 0
        self.max_embedding_calls = int(os.environ.get('FINANCE_MAX_EMBEDDING_CALLS', '200'))

    def embed(self, text):
        from .harness import LimitExceeded
        if self.embedding_calls >= self.max_embedding_calls:
            raise LimitExceeded('로컬 임베딩 호출 상한 초과')
        self.embedding_calls += 1
        return self.embedder.embed(text)

    def connect(self):
        import psycopg
        from pgvector.psycopg import register_vector
        try:
            conn = psycopg.connect(self.dsn, connect_timeout=5, options='-c statement_timeout=8000')
            register_vector(conn)
            return conn
        except Exception:
            raise ProviderError('PostgreSQL/pgvector 연결 실패: 주소/인증값은 생략') from None

    def initialize(self):
        import psycopg
        path = Path(__file__).resolve().parents[1] / 'sql/001_vector.sql'
        try:
            with psycopg.connect(self.dsn, connect_timeout=5) as conn:
                conn.execute(path.read_text(encoding='utf-8'))
        except Exception:
            raise ProviderError('pgvector 스키마 초기화 실패: 확장 설치 권한과 DB 연결을 확인하세요') from None

    def ingest(self, conn, documents):
        from psycopg.types.json import Jsonb
        for d in documents:
            payload = d.model_dump(mode='json')
            # 수집시각이 달라도 같은 본문을 다시 임베딩하지 않는다.
            content_hash = hashlib.sha256((d.title + '\n' + d.content).encode()).hexdigest()
            for index, chunk in enumerate(chunks(d)):
                present = conn.execute('''SELECT 1 FROM finance_agent.chunks
                    WHERE company_code=%s AND source_id=%s AND content_hash=%s AND chunk_index=%s AND embedding_model=%s''',
                    (d.company_code, d.source_id, content_hash, index, self.embedder.name)).fetchone()
                if present:
                    # 메타데이터 최신 수집시각을 보존한다. 출처별 정보는 모델이 변경하지 않는다.
                    conn.execute('''UPDATE finance_agent.chunks SET metadata=%s
                        WHERE company_code=%s AND source_id=%s AND content_hash=%s AND chunk_index=%s AND embedding_model=%s''',
                        (Jsonb(payload), d.company_code, d.source_id, content_hash, index, self.embedder.name))
                    continue
                embedding = self.embed(chunk)
                conn.execute('''INSERT INTO finance_agent.chunks
                    (company_code,source_id,content_hash,chunk_index,embedding_model,published_at,kind,content,metadata,embedding)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                    (d.company_code, d.source_id, content_hash, index, self.embedder.name,
                     d.published_at, d.kind, chunk, Jsonb(payload), embedding))

    def search(self, documents, query, request, code, max_chars):
        # 디스크에 오래된 자료가 남아도 현재 실행의 source_id 범위만 검색한다.
        valid = [d for d in documents if d.company_code == code and d.published_at.astimezone(KST).date() <= request.as_of]
        if not valid:
            return []
        vector = self.embed(query)
        cutoff = datetime.combine(request.as_of + timedelta(days=1), time(), KST)
        news_start = datetime.combine(request.as_of-timedelta(days=request.news_days-1), time(), KST)
        disclosure_start = datetime.combine(request.as_of-timedelta(days=request.disclosure_days-1), time(), KST)
        with self.connect() as conn:
            self.ingest(conn, valid)
            rows = conn.execute('''WITH ranked AS (
                SELECT source_id, metadata, embedding <=> %s::vector AS distance,
                       ROW_NUMBER() OVER (PARTITION BY source_id ORDER BY embedding <=> %s::vector) AS rank
                FROM finance_agent.chunks
                WHERE company_code=%s AND published_at < %s AND embedding_model=%s
                  AND (source_id,content_hash) IN (SELECT unnest(%s::text[]), unnest(%s::text[]))
                  AND (kind='financial' OR (kind='news' AND published_at >= %s)
                       OR (kind='disclosure' AND published_at >= %s))
                ) SELECT metadata,distance FROM ranked WHERE rank=1 ORDER BY distance, source_id LIMIT 30''',
                (vector, vector, code, cutoff, self.embedder.name, [d.source_id for d in valid],
                 [hashlib.sha256((d.title+'\n'+d.content).encode()).hexdigest() for d in valid], news_start, disclosure_start)).fetchall()
        # 현재 입력과 정확히 같은 메타데이터를 사용한다. 다른 버전 청크의 메타데이터를 섞지 않는다.
        by_id = {d.source_id:d for d in valid}
        ordered = [by_id[r[0]['source_id']] for r in rows]
        # 계산에 필요한 재무계정은 순위와 무관하게 보존한다.
        ordered.sort(key=lambda d: d.kind != 'financial')
        result, used = [], 0
        for d in ordered:
            size = len(d.model_dump_json())
            if used + size <= max_chars:
                result.append(d)
                used += size
        return result
