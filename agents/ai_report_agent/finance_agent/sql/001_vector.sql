-- 기존 학습 DB 테이블을 변경하지 않는 전용 스키마.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS finance_agent;
CREATE TABLE IF NOT EXISTS finance_agent.chunks (
    company_code text NOT NULL,
    source_id text NOT NULL,
    content_hash text NOT NULL,
    chunk_index integer NOT NULL,
    embedding_model text NOT NULL,
    published_at timestamptz NOT NULL,
    kind text NOT NULL,
    content text NOT NULL,
    metadata jsonb NOT NULL,
    embedding vector(384) NOT NULL,
    PRIMARY KEY (company_code,source_id,content_hash,chunk_index,embedding_model)
);
CREATE INDEX IF NOT EXISTS finance_chunks_company_date ON finance_agent.chunks(company_code,published_at);
-- 작은 학습 데이터는 정확 검색. ANN 인덱스는 필터 후 회수율을 평가하고 추가한다.
