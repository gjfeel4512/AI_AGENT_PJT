# 프로젝트 도메인 확정: DART 공시 데이터 기반 AI 금융 리서치 에이전트 파이프라인

## 프로젝트 성격 (중요 컨텍스트)

이 프로젝트는 과정(교육/부트캠프) 프로젝트이며, 이후 기업과 함께하는 후속 프로젝트에 선발되기 위한 개인 기여 어필용 포트폴리오 역할을 겸함. 그래서 "아이디어의 참신함"보다 "완성도 + 개인이 어느 인프라 컴포넌트를 직접 담당했는지 명확히 보여줄 수 있는지"가 도메인 선택의 핵심 기준이었음. 후속 기업 프로젝트의 도메인은 아직 미정(2026-09-14 기준).

## 도메인 확정: DART 공시 데이터

법률/판례, 특허(KIPRIS) 도메인과 비교 후 DART로 최종 확정(2026-09-14). 확정 이유:
- 데이터가 구조화(표 형식)되어 있어 정해진 기간 내 파이프라인을 끝까지 완성할 가능성이 가장 높음
- 재무비율 계산 등 정오답이 명확해 데모 리스크가 낮음
- "DART API 연동 / Kafka producer 설계 / Airflow DAG / Terraform 인프라 구성" 등 개인 기여를 인프라 컴포넌트 단위로 구체적으로 나눠 말하기 쉬움
- 후속 기업 프로젝트가 일반 비즈니스 도메인(금융/이커머스/SaaS 등)일 가능성이 법률 전문 도메인보다 높아 범용적으로 어필 가능

## 확정된 주제 문구

"DART 공시 데이터 기반 AI 금융 리서치 에이전트 파이프라인 구축"
부제: "Kubernetes 기반 ML/DL 병렬학습 + LLM Agent를 결합한 기업 공시 분석 플랫폼"

## 팀 프로젝트 이름 후보 (미확정)

DartLine(추천) / FinAgent / DisclosureIQ / 다트비서 — 확정되면 인프라 리소스 프리픽스(예: `dartline-dev-...`)와 Terraform 프로젝트명을 이 이름으로 통일

## 파이프라인 개요

기업 목록 수집 → 공시 조회(DART API) → 원문 다운로드 → 파싱 → 청킹 → 임베딩. 이전 YouTube ETL 프로젝트(GoldLine)의 Bronze/Silver/Gold 레이어 구조 재사용.

Agent 도구(tools) 설계:
- `search_filings(company, report_type, year)` — DART API로 공시 검색/조회
- `vector_search(query)` — 임베딩된 공시 본문에서 의미 기반 검색
- `calc_financial_ratio(...)` — 추출된 수치로 재무비율 계산

## 인프라 스택 (사용자 기존 경험)

AWS ECS Fargate, Terraform, ECR, Apache Airflow(Docker 기반), Kafka, Kubernetes

## 다음 결정 사항 (인프라 설계 진행 중)

1. 대상 범위 — 전체 상장사 vs KOSPI 200 vs 특정 업종 10~20개사
2. 문서 종류 범위 — 사업보고서만 vs 분기/반기/감사보고서 포함