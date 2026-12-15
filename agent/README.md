# 재무 Agent

DART 사업보고서의 재무 데이터를 근거로 재무 수치를 조회·계산·비교하는 Claude 툴콜링 Agent.

## 구조

```
agent/
  finance_agent.py        # 툴콜링 루프 + 시스템 프롬프트 (Agent 본체, LLM_PROVIDER로 공급자 전환)
  llm_bedrock.py           # AWS Bedrock Converse API 어댑터 (공급사 무관 - Claude/Nova 둘 다 같은 코드로 동작)
  cli.py                  # 터미널에서 질문하는 진입점
  env.py                  # .env 로더
  Dockerfile               # EKS 배포용 컨테이너 (requirements-agent.txt + agent/ + pipeline/)
  financial/
    dart_financials.py    # 기업명 검색, DART 주요계정 조회 (fnlttSinglAcnt.json, 10개년 조회도 지원)
    ratios.py             # 재무비율 계산 (순수 함수)
    anomaly_ml.py          # 업종 10개년 패널로 IsolationForest 다변량 이상치 탐지
    tools.py              # Agent가 호출하는 도구 6개 + 스키마
scripts/
  collect_10yr_history.py  # 파일럿 40개사 10개년 데이터 결측 여부 확인용 1회성 진단 스크립트
pipeline/
  chunking.py              # 텍스트 청킹 (순수 함수)
  embeddings.py             # 임베딩 생성 (EMBEDDING_PROVIDER: local/bedrock)
  embed_chunks.py           # document_chunks의 빈 embedding을 채우는 워커
tests/                    # 네트워크 없이 도는 단위 테스트 (가짜 DART/가짜 LLM)
evals/financial_questions.json   # 평가 질문 세트 뼈대 (expected는 실제 값으로 채울 것)
```

도구: `search_company`, `get_financial_statements`, `calc_financial_ratio`, `detect_financial_anomaly`, `get_financial_indicators`, `vector_search`.
`get_financial_indicators`는 DART가 자체 계산한 재무지표를 조회한다(교차검증, `calc_financial_ratio`에 없는 지표 확인용).
`vector_search`는 `document_chunks`(공시 원문 텍스트+임베딩)를 코사인 거리로 검색한다 - 다만 공시
원문을 다운로드/파싱해서 `content`를 채우는 워커가 아직 없어서 지금은 항상 빈 결과를 돌려준다
(DB 에러가 아니라 "아직 자료 없음"으로 처리). `pipeline/embed_chunks.py`는 content가 이미 있고
embedding만 비어있는 행을 채우는 다음 단계만 담당 - `EMBEDDING_PROVIDER=local`(기본, 해시 기반
가짜 임베딩, 배선 테스트용)/`bedrock`(Titan v1, 1536차원)로 전환 가능.
도구는 실패해도 예외 대신 `{"error", "hint"}`를 돌려주고, Agent가 이를 읽고 스스로 재시도한다(예: 아직 공시 전인 연도면 전년도로 다시 조회).

## 실행

저장소 루트에서:

```
pip install -r requirements-agent.txt
# .env에 DART_API_KEY 입력
# LLM_PROVIDER=bedrock(기본, AWS 자격증명 필요)이면 BEDROCK_MODEL_ID/BEDROCK_REGION(둘 다 기본값 있음)만,
# =anthropic이면 ANTHROPIC_API_KEY도 입력.
python -m pytest -q
python -m agent.cli "삼성전자와 SK하이닉스의 최근 3개년 영업이익률을 비교해줘" -v
```

## 설계 결정

- 재무 데이터는 DART에서 가져온 뒤 Postgres(`agent_financial_cache`, pgvector 컨테이너)에 영구 캐시한다. 사업보고서 숫자는 공시되면 안 바뀌니 TTL 없이 재사용. DB가 안 떠 있으면 조용히 실시간 호출로 폴백 — DB는 가속용일 뿐 필수 의존성이 아니다.
- 캐시를 채우는 경로가 두 가지다: ① Agent가 요청 시점에 라이브로 채우는 지연(lazy) 방식(기본, 항상 동작) ② Airflow DAG `dart_financial_ratio_batch`(`airflow/dags/`)로 파일럿 40개사 x N개년(기본 10)을 미리 당겨 채우는 배치 방식 — `fetch_key_accounts_range()`(`dart_financials.py`)가 bsns_year를 3씩 건너뛰며 호출해 적은 API 호출로 여러 해를 모은다. 비율 자체(`ratios.py`)는 캐시된 원본 계정값에서 그때그때 계산해도 충분히 빨라서(순수 나눗셈) 비율까지 미리 구워두진 않는다 — 느리고 비싼 부분(DART 호출)만 미리 데워둔다.
- 두 회사 이상 비교는 회사별로 각각 도구를 호출한 뒤 Agent가 표로 정리한다(별도의 "비교 도구"를 만들지 않음).
- `calc_financial_ratio`는 회사가 파일럿 종목(`pipeline/config/pilot_companies.py`, IT·자동차·2차전지·금융 4개 업종 x 10개=40개)에 속하면 같은 업종 다른 회사들의 평균을 `sector_avg_pct`로 같이 돌려준다. 파일럿 밖 회사는 업종 비교 없이 수치만 나온다 — 업종 목록을 늘리려면 그 파일만 수정.
- 같은 결과에 **이상치 탐지**(`anomaly`)도 붙는다 — 업종 피어들의 z-score 기준 2 표준편차 넘게 벗어나면 `is_anomaly=true`. 피어가 2개 미만(자기 자신 뺀 나머지)이면 표준편차가 정의 안 돼서 `anomaly` 필드 자체가 안 붙는다. IsolationForest 같은 모델 대신 z-score를 쓴 이유: 업종당 피어가 최대 9개뿐이라 트리 기반 모델은 이 규모에서 과적합되기 쉬움.
- `calc_financial_ratio`는 `sector_rank`(업종 내 등수/상위 몇 %)도 같이 돌려준다 — `sector_avg_pct`와 같은 피어 값들을 재사용해서 계산(추가 DART 호출 없음). `ratio_type=roe`면 각 연도에 **듀폰 분해**(`dupont`: 순이익률×자산회전율×레버리지=ROE)도 붙어서 ROE가 어떤 요인 때문인지 설명할 수 있다. 네 계정 중 하나라도 없으면 `dupont` 자체를 생략.
- `get_financial_statements`는 이미 받아온 3개년 데이터로 매출액·영업이익의 전년대비 성장률과 CAGR을 `growth`로 같이 계산해준다(추가 호출·모델 없음). CAGR은 시작/끝 연도 값이 둘 다 양수여야 정의되므로, 적자가 섞인 구간은 `cagr_pct`가 `null`.
- `detect_financial_anomaly`는 비율 1개만 보는 z-score와 달리 6개 비율(영업이익률/순이익률/ROE/ROA/부채비율/유동비율)을 동시에 보는 **다변량** 이상치 탐지다. 업종당 피어가 최대 9개뿐이면 IsolationForest가 과적합되지만, `fetch_key_accounts_range`로 10개년치를 모으면 업종당 샘플이 ~90개까지 쌓여서 쓸 만해진다(`scripts/collect_10yr_history.py`로 실측 확인, 2026-10). IT·자동차·2차전지 3개 업종만 지원 — 금융 업종은 fnlttSinglAcnt API가 2022년 이전 데이터를 전혀 안 돌려줘서 10개년 패널 자체를 못 만든다. 비용이 큰 도구라(업종 전체 10개년을 매번 다시 모음) Agent는 "여러 지표를 종합해서" 같은 질문에만 쓴다(`finance_agent.py` 규칙 15).
- 턴 횟수(`max_turns`) 말고 전체 실행시간도 예산으로 둔다(`max_seconds`, 기본 600초, `AGENT_MAX_SECONDS`로 조정). 로컬 CPU 모델은 질문이 복잡하면 턴당 수십초~분이 걸려서, 턴 수만으론 "너무 오래 걸리고 있다"를 못 잡기 때문.
- 한 턴 안에서 도구를 몇 번까지 부를 수 있는지도 따로 제한한다(`max_tool_calls_per_turn`, 기본 10회, `AGENT_MAX_TOOL_CALLS_PER_TURN`로 조정). 로컬 모델이 같은 도구를 한 턴에 20번 넘게 중복 호출하는 걸 실제로 봐서 추가 — 턴 수 제한과는 별개 문제라 따로 막아야 한다. 한도를 넘으면 초과분은 실행하지 않고 "한도 초과" 에러를 돌려줘서 모델이 다음 턴에 스스로 조정하게 한다.
- AWS 배포(`LLM_PROVIDER=bedrock`)는 Claude(`BEDROCK_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0`)를 쓴다. 2026-10-13엔 "이 계정 공유 IAM 정책에 `aws-marketplace:*`가 없어서 Claude-on-Bedrock이 `AccessDeniedException`으로 막혀있다"고 보고 Nova Lite/Pro로 바꿨었는데, 2026-10-14에 agent-service IAM 역할로 직접 재검증해보니 틀린 진단이었다 — 그 역할 정책에 Claude ARN을 애초에 안 넣었던 것뿐. `terraform/envs/dev`에서 모델 허용 목록을 명시적으로 지정하므로, Nova로 되돌리고 싶으면 `BEDROCK_MODEL_ID`만 바꾸면 된다(ARN은 이미 둘 다 허용돼 있음).
- `search_company`/`find_company`는 **상장사로 안 거른다** — 비바리퍼블리카(토스)처럼 비상장인데도 주주수/자산총액 요건(자본시장법 159조)으로 사업보고서를 내는 대형 비상장사도 검색·조회된다(2026-10 확인: 토스는 2023년부터 데이터 있음). 대신 DART 전체 공시대상 회사(~12만개, 상장은 그중 ~4천개)를 다 인덱싱해서 `find_company`의 substring 폴백이 흔한 단어가 포함된 회사명(예: "토스"만 검색하면 무관한 회사가 섞여 나옴)에는 노이즈가 늘어난다 — 정확한 법인명으로 검색하면 exact match가 먼저 걸려서 문제없다.

## 한계 (알고 쓰기)

- 사업보고서 기준 3개년만 다룬다 (분기·반기 미지원).
- DART는 과거 실적만 제공하고 향후 실적 추정치(컨센서스)는 없다. 추정치가 필요한 질문에는 답하지 않는다.
- ROE/ROA는 평균이 아닌 기말 기준 단순 계산이다.
- 회사명은 DART 등록명 기준이다 (SK→에스케이, LG→엘지는 자동 변환, 그 외 영문 약칭은 종목코드로).
- 테스트는 합성 데이터로 계산·루프 로직만 검증한다. 실제 DART 응답 형식과 계정명 매칭은 키로 직접 확인해야 한다.
