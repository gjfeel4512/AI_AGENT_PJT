-- DartLine 로컬 벡터DB(Postgres+pgvector, docker-compose의 vector-db 서비스) 스키마.
--
-- 이 파일은 vector-db 컨테이너의 docker-entrypoint-initdb.d/ 에 마운트되어,
-- "볼륨이 비어있는 최초 기동 시에만" 자동 실행된다(공식 postgres 이미지 규칙).
-- 이미 한 번 떠 있던 볼륨이 있다면 새로 적용되지 않으니, 아래 순서로 다시 만들어야 한다.
--   docker compose down
--   docker volume rm dartline-local_vector_db_data
--   docker compose up -d
-- (vector-db만 초기화되고 kafka_data/minio_data 등 다른 볼륨은 그대로 남는다.)
--
-- 레이어 대응:
--   companies, filings              -> 파이프라인 상태 추적용 메타데이터(운영 테이블)
--   document_chunks                 -> Silver(텍스트 청크) + Gold(임베딩, embedding 컬럼)
--   financial_statements            -> Silver(재무제표 원본 구조화 데이터)
--   financial_ratios                -> Gold(사전 계산된 재무비율, Agent가 우선 조회)

CREATE EXTENSION IF NOT EXISTS vector;

-- 1) 기업 마스터. corpCode.xml에서 채워짐(pipeline.db.upsert_company)
CREATE TABLE IF NOT EXISTS companies (
    corp_code    CHAR(8) PRIMARY KEY,
    corp_name    TEXT NOT NULL,
    stock_code   CHAR(6),
    sector       TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_companies_stock_code ON companies (stock_code);

-- 2) 공시별 파이프라인 진행 상태 추적.
--    dart_discover_filings DAG이 새 공시를 찾으면 stage='discovered'로 행을 만들고,
--    이후 다운로드/파싱/임베딩 워커가 자기 단계를 마칠 때마다 stage를 갱신한다.
--    rcept_no가 PK라서 같은 공시를 여러 번 조회해도 중복 행이 생기지 않는다(idempotent).
CREATE TYPE pipeline_stage AS ENUM (
    'discovered', 'downloaded', 'parsed', 'embedded', 'failed'
);

CREATE TABLE IF NOT EXISTS filings (
    rcept_no           CHAR(14) PRIMARY KEY,      -- DART 접수번호
    corp_code          CHAR(8) NOT NULL REFERENCES companies(corp_code),
    report_nm          TEXT NOT NULL,
    rcept_dt           DATE NOT NULL,
    pblntf_ty          CHAR(1) NOT NULL,
    pblntf_detail_ty   TEXT,
    stage              pipeline_stage NOT NULL DEFAULT 'discovered',
    bronze_path        TEXT,                      -- MinIO 원문 저장 경로 (다운로드 후 채움)
    error_message      TEXT,                      -- stage='failed'일 때 사유
    discovered_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_filings_corp_code ON filings (corp_code);
CREATE INDEX IF NOT EXISTS idx_filings_stage ON filings (stage);

-- 3) 문서 청크 + 임베딩. 파싱 워커가 content까지 채우고, 임베딩 워커가 embedding을 채운다
--    (그래서 embedding은 NULL을 허용함 — 파싱 직후엔 비어있는 게 정상).
--    vector(1536)은 OpenAI text-embedding-3-small 기준 임시값이다. 실제 임베딩 모델을
--    정하면 이 차원 수를 맞춰서 테이블을 다시 만들어야 한다(데이터 없는 지금이 바꾸기 제일 쉬움).
CREATE TABLE IF NOT EXISTS document_chunks (
    id            BIGSERIAL PRIMARY KEY,
    rcept_no      CHAR(14) NOT NULL REFERENCES filings(rcept_no),
    chunk_index   INT NOT NULL,
    section       TEXT,                            -- 예: "사업의 내용", "재무제표 주석" (선택)
    content       TEXT NOT NULL,
    token_count   INT,
    embedding     vector(1536),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (rcept_no, chunk_index)
);
-- ANN(근사 최근접) 검색용 인덱스. 데이터가 어느 정도 쌓인 뒤에 만드는 게 일반적이라
-- (빈 테이블에 인덱스를 만들면 비효율적) 일단 주석 처리. 임베딩 워커 완성 후 실행할 것:
-- CREATE INDEX idx_document_chunks_embedding ON document_chunks
--     USING hnsw (embedding vector_cosine_ops);

-- 4) 재무제표 원본 구조화 데이터(Silver). DART 재무제표 API 연동 워커가 채울 예정.
CREATE TABLE IF NOT EXISTS financial_statements (
    id                  BIGSERIAL PRIMARY KEY,
    rcept_no            CHAR(14) NOT NULL REFERENCES filings(rcept_no),
    corp_code           CHAR(8) NOT NULL REFERENCES companies(corp_code),
    fs_div              CHAR(3) NOT NULL,          -- CFS(연결) / OFS(별도)
    sj_div              CHAR(2) NOT NULL,          -- BS/IS/CF 등
    account_nm          TEXT NOT NULL,
    thstrm_amount       NUMERIC,
    frmtrm_amount       NUMERIC,
    bfefrmtrm_amount    NUMERIC,
    ord                 INT,
    currency            TEXT NOT NULL DEFAULT 'KRW',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_fs_corp_code ON financial_statements (corp_code);
CREATE INDEX IF NOT EXISTS idx_fs_rcept_no ON financial_statements (rcept_no);

-- 5) 재무비율(Gold, 사전 계산). calc_financial_ratio 도구가 매번 재계산하지 않고
--    여기부터 조회한다. (corp_code, fiscal_year, ratio_type)가 자연키라 재계산 시
--    같은 조합이면 덮어써야 해서 PK로 둠.
CREATE TABLE IF NOT EXISTS financial_ratios (
    corp_code        CHAR(8) NOT NULL REFERENCES companies(corp_code),
    fiscal_year      INT NOT NULL,
    ratio_type       TEXT NOT NULL,                -- 'operating_margin' | 'roe' | 'debt_ratio' 등
    value            NUMERIC,
    source_rcept_no  CHAR(14) REFERENCES filings(rcept_no),
    calculated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (corp_code, fiscal_year, ratio_type)
);

-- 6) 재무 Agent 전용 캐시. fetch_key_accounts()의 반환값(JSON)을 그대로 저장한다.
--    위 financial_statements/financial_ratios는 filings(FK)가 먼저 있어야 하는 파이프라인
--    운영 테이블이라, 공시 메타데이터 없이 DART 숫자만 바로 받아오는 Agent 쪽에는 안 맞는다.
--    사업보고서 숫자는 한번 공시되면 바뀌지 않으므로 TTL 없이 영구 캐시로 둔다.
CREATE TABLE IF NOT EXISTS agent_financial_cache (
    corp_code     CHAR(8) NOT NULL,
    bsns_year     INT NOT NULL,
    fs_type       TEXT NOT NULL,                    -- 요청한 'consolidated' | 'separate'
    payload       JSONB NOT NULL,                   -- fetch_key_accounts() 반환값 그대로
    cached_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (corp_code, bsns_year, fs_type)
);
