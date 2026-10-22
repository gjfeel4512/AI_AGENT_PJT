# invest_agent_new — 담당 분류와 API 의미 분석을 분리한 LangGraph

고객 질문은 종합 분류 → API 상세 분석 → Python 후보 검색·검토·조회 → 전체 결과 수집 → 종합 답변으로 처리한다.
API 상세를 종합 프롬프트에 모두 넣거나, Python이 정한 API 계획을 LLM이 다시 제출하는 단계는 없다.
`sample/invest-agent`와 저장소 루트의 `agent/`는 별도 코드이며 이번 구조 변경 대상이 아니다.

## 1. 시작과 전체 workflow

`main.py` → `llm_demo.py / main()`은 `sample/.env`를 읽고 토큰·마스터를 준비한 뒤 질문과 테스트 시각을 입력받는다.
`run_question()`이 ontology를 읽고 `build_graph()`로 구성·컴파일한 그래프를 `invoke()`한다.
함수를 정의·컴파일하는 단계와 각 노드를 실제 실행하는 단계는 다르다.

```mermaid
flowchart TD
    A["main.py → llm_demo.py · main()"] --> B["master/bootstrap.py · initialize_masters(): 토큰·07:10 캐시 판단"]
    B --> C["질문 / market_time 입력"]
    C --> D["llm_demo.py · run_question(): load() → build_graph() → invoke()"]
    D --> R["workflow.py · supervisor_plan(): 종합 분류 LLM"]
    R --> DIS["supervisor_dispatch(): 선행 결과 확인"]
    DIS -->|API 조회| AN["api_analyze(): API 의미 분석 LLM"]
    AN --> CS["candidate_search(): CSV 확정·ontology 후보 검색"]
    CS --> PR["api_prepare(): 입력·출력 커버리지 검토"]
    PR --> EX["api_execute(): 실제 GET / 응답 처리"]
    EX --> REC["record_api_result(): 담당 결과 보존"]
    REC --> DIS
    DIS -->|재무·보고서·업무처리| NA["unavailable(): 미연결 결과 보존"]
    NA --> DIS
    DIS -->|남은 작업 없음| COL["collect_results(): 모든 담당 결과 수집"]
    COL --> FIN["finalize(): 종합 답변 LLM"]
    FIN --> OUT["계획·관계 경로·담당 결과·고객 답변 출력"]
```

각 노드는 별도 입력·출력을 가지며 trace에서 구분한다. 서로 다른 모델을 사용하려면 아래 환경변수를 지정한다.
지정하지 않으면 모두 기존 `ANTHROPIC_MODEL` 또는 `--model` 값을 사용한다. 같은 모델을 써도 대화와 system 지침은 역할별로 분리된다.

| 역할 | 모델 환경변수 | system 원본 |
| --- | --- | --- |
| 종합 분류 | ANTHROPIC_ROUTER_MODEL | agents/supervisor.md |
| API 의미 분석 | ANTHROPIC_API_MODEL | agents/api.md |
| 종합 답변 | ANTHROPIC_ANSWER_MODEL | agents/answer.md |

## 2. 종합 분류 — planner.py / route_question()

종합 LLM은 `routing_models.py / RoutePlan`을 제출한다.
작업별 `id`, `question`, `service(api/financial/report)`, `action(inquire/process)`, `depends_on`만 결정한다.
종목코드·API ID·파라미터·quote/history 세부 객체는 이 스키마에 없다.

최초 입력은 고객 원문, 오늘 날짜, `capability_catalog.py / service_index()`의 작은 담당 목차다.
목차의 API 지원 주제·상품은 ontology의 실제 등록 값에서 생성한다. 재무·보고서의 연결 상태는 미연결이다.

`check_capability()` 도구는 product/topic/data_kind/series 일부 조건으로 API 후보 존재만 확인한다.
종합 LLM은 API 조회 작업을 제출하기 전에 이 도구로 지원 범위를 확인해야 한다.
`candidate_found`는 API 실행 성공이 아니라 담당에 넘길 근거다. 세부 입력·출력·날짜 지원은 다음 단계에서 확인한다.

예: “삼성전자 현재가와 작년 부채비율을 확인해 보고서를 작성해줘”

```text
api-1: 삼성전자 현재가 → api
fin-1: 삼성전자 작년 부채비율 → financial
rep-1: 보고서 → report / depends_on=[api-1, fin-1]
```

재무·보고서가 미연결이어도 작업을 삭제하지 않는다. 현재가 결과와 미연결 상태를 함께 최종 답변에 전달한다.
단순히 여러 조회 결과를 한 표로 모으는 요청은 최종 답변 단계가 담당하며 별도 report 구현으로 가장하지 않는다.

## 3. API 의미 분석 — api_analyzer.py / analyze_api()

종합 단계가 넘긴 API 질문만 받는다. 최초 입력은 해당 질문, 날짜, reference 목차, 질문에 등장한 CSV 종목·업종 후보다.
전체 ontology, 모든 API 입출력, 모든 reference 본문을 처음부터 넣지 않는다.

제공 도구는 다음과 같다.

| 도구 | 역할 |
| --- | --- |
| read_reference | 목차에서 선택한 업무별 상세 문서만 읽기 |
| lookup_master | CSV 이름·별칭·오타 추천 확인 |
| check_capability | 세부 분류의 지원 후보 존재 확인 |
| describe_outputs | 해당 분류에서 요청 가능한 출력 열·단위 확인 |

API LLM은 `ApiAnalysis.requests`의 `ApiIntent`로 종목·상품·지표·spot/history·주기·기간·출력 열만 제출한다.
현재가·호가·예상체결·회원사·ETF·history 등 해당 요청의 reference를 읽어야 최종 제출이 통과한다.
읽지 않은 다른 업무 문서는 대화에 포함되지 않는다. 미지원 판단은 지원 범위 도구로 확인한다.

`materialize_request()`는 CSV로 상품을 확인하고 `api_models.py`의 내부 `ApiTask`를 만든다.
`product=auto`이면 일반 주식(ST)/ETF(EF)를 Python이 구분한다. 고정 분류값 business/cardinality,
quote/history 구조·period.kind 등은 내부 코드가 설정한다. 이 내부 구조를 LLM에게 다시 쓰게 하지 않는다.

기간·종목·지표가 다른 요청은 각각 보존한다. 잘못된 한 요청 때문에 나머지 유효 요청까지 보류하지 않는다.

## 4. 후보 검색 — workflow.py / candidate_search()

`kis_planner.py / task_intent()`가 내부 작업을 ontology 검색 조건으로 바꾼다.
`relations.py / search_relations()`는 개념과 API의 supports/produces/handled_by 관계로 후보를 찾는다.

| 원본 | 쓰임 |
| --- | --- |
| knowledge/vocabulary.yaml | 공통 허용 분류와 담당·시장 정의 |
| knowledge/aliases.yaml | 업무 용어 의미 |
| knowledge/quote_apis.yaml | spot tags·입력·출력 매핑·거래소 |
| knowledge/history_apis.yaml | history tags·입력·응답 열·페이지 제약 |
| knowledge/quote_policy.yaml | 현재가 동반 항목·시간대·필드 별칭 |
| knowledge/history_policy.yaml | 날짜/시각 기본값·호출/행 제한 |
| master/stocks.csv, upjong.csv | 실제 종목·업종 이름과 코드 |

후보 경로는 State의 `relation_routes`에 남는다. Graph DB 없이 Python 메모리 그래프를 사용한다.
후보가 있다는 것과 필수 입력·출력·실제 데이터가 준비됐다는 것은 다르다.

## 5. 입력·출력 검토 — workflow.py / api_prepare()

`kis_planner.py / plan_kis_task()`는 LLM을 호출하지 않는다.

- spot은 `quote_tools.py / prepare_quote()`로 필수 입력·요청 출력·보완 API·거래시간을 확인한다.
- history는 `history_tools.py / prepare_history()`로 상품·지표·주기·기간·필수 입력·출력 열을 확인한다.
- 기존 시장 합계·업종 지수는 Python이 입력을 준비하지만 현재 실제 HTTP 실행기는 연결하지 않았다.

요청에 필요한 모든 출력이 한 API에 없으면 등록된 보완 API를 찾는다.
API 입력에 없는 날짜·시각 파라미터를 임의로 추가하지 않는다. 미확정 TODO 입력은 실행하지 않는다.
`prepared_only`는 준비된 명세이며 조회된 수치가 아니다.

현재가에는 전일대비 등락폭(change)·등락률(change_rate)을 Python 정책이 추가한다.
일반 회원사와 외국계 회원사·외국인 투자자는 구분한다. 일반 회원사 history는 spot으로 대체하지 않는다.
NAV history는 ETF 대상이며 NAV 종목 스냅샷을 과거 시계열로 바꾸지 않는다.

## 6. 실행과 모든 담당 결과 수집

`api_execute()`는 준비가 완료된 작업만 `quote_executor.py / execute_quote()` 또는
`history_executor.py / execute_history()`로 실행한다. API·파라미터는 실행 경계에서 다시 검증한다.
페이지 조회·응답 일시 필터·열 선택·호가 표·필요한 가격 봉 집계는 Python이 담당한다.
조회 실패는 해당 요청의 실패로 남기며 다른 요청 실행과 최종 수집을 이어간다.

`record_api_result()`는 API 상세 요청별 결과를 상위 담당 작업 ID에 보존한다.
재무·보고서·업무처리는 `unavailable()`이 `not_connected` 결과를 남긴다.
이들은 실제 담당 구현이 아니다. `financial_state`, `report_state` 슬롯은 향후 연결을 위해 유지한다.

`result_collector.py / collect_results()`는 원래 담당 작업 목록을 순회해 성공·부분 성공·실패·미연결·
미지원·조건 확인을 모두 수집한다. 선행 작업은 결과 ID가 존재하면 완료된 것으로 취급하되 성공 여부도 최종 근거에 전달한다.
현재 재무·보고서는 실행하지 않으므로 실패한 자료를 바탕으로 보고서를 작성하는 동작은 없다.

## 7. 종합 답변 — answer_writer.py / write_answer()

최종 LLM은 원래 질문과 모든 담당의 선별된 근거만 받는다. API 선택 도구는 제공하지 않는다.
전체 State·CSV·인증정보·API 입력 명세를 다시 전달하지 않는다.

- 현재가·전일대비·등락률과 실제 조회시각을 제공한다.
- 호가는 Python이 만든 10단계 표를 전달한다.
- history는 행·열·단위·조회 범위·누락·표시 상한을 전달한다.
- 실패·미연결 담당·고객에게 필요한 확인 사항을 숨기지 않는다.
- 종목명 보정 안내는 notes로 전달하며 조회를 막지 않는다.
- 고객이 한 표를 요청하면 종목·주기·날짜가 일치하는 행을 맞추도록 지시한다. 누락 값을 만들지 않는다.

LLM이 작성한 최종 문장을 별도의 수치 검증기로 다시 검사하는 기능은 현재 없다.

## 실행·환경설정

프로젝트 폴더에서 실행한다.

```bash
conda activate agent
cd /Users/taewonkim/Documents/AI_AGENT_PJT/sample/invest_agent_new
python -m main
```

설정은 `sample/.env`의 `APP_KEY_REAL`, `APP_SECRET_REAL`, `ANTHROPIC_API_KEY`, 선택적 `ANTHROPIC_MODEL`을 사용한다.
기본 모델은 기존 설정을 유지했다. 계정에서 사용할 수 있는 모델 ID를 설정해야 한다.
역할별 모델은 앞의 세 환경변수로 독립 지정할 수 있다.

```text
질문을 입력하세요: 삼성전자의 현재가와 SK하이닉스 호가를 알려줘
market_time을 입력하세요 : pass
```

`HH:MM`을 입력하면 오늘 한국시간의 시장 판정 테스트, `pass`이면 실제 한국시간을 사용한다.
테스트 시각은 실제 API 가격을 과거 시각 가격으로 바꾸지 않는다. 휴장일은 캘린더 안내가 우선이다.

```bash
python -m main --plan-only --market-time pass
python -m main --initialize-only
python -m main --initialize-only --refresh-masters
```

`--plan-only`는 API 실행을 생략하고 준비·수집·최종 설명은 수행한다. LLM은 호출된다.
`--initialize-only`는 LLM 없이 시작 데이터만 준비한다. `--execute-quotes`는 기존 실행 명령 호환 옵션이다.

## 토큰·마스터 캐시

사용자 원본의 `master/auth_kis.py / get_access_token()` 파일 캐시 재사용 절차를 유지한다.
`master/kis_token.json`이 유효하면 재사용하고 없거나 만료 60초 이내면 발급·저장한다.
사용자 요청으로 토큰 값은 터미널에 출력하며 앱키·시크릿은 출력하지 않는다. trace에는 토큰 값을 기록하지 않는다.

세 마스터의 마지막 생성 시각은 `master/ready.json / updated_at`에 저장한다.
최근 개장일 07:10 이후 생성된 파일은 재사용하며 새 개장일 07:10 이후 첫 실행에서 갱신한다.
주말·휴장일에는 최근 개장일 파일을 재사용한다. 누락·손상·완료 기록 불일치는 갱신한다.
출력에 마지막 생성 시각과 재사용 여부가 나온다. 프로그램을 실행하지 않을 때 깨우는 예약 작업은 없다.
테스트 market_time은 마스터 갱신 시계에 영향을 주지 않는다.
갱신 중 실패하면 이전 세트를 보존하되 질문 처리로 넘어가지 않는다.

종목 별칭은 `master/stock_aliases.csv`에 보관한다. `삼전`·`닉스`가 질문에 포함되면 후보를 제공한다.
오타는 CSV 이름·별칭 유사도 0.7 이상, 1·2위 차이 0.08 이상인 경우 추천 이름을 반환한다.
API 입력은 추천 문자열 자체가 아니라 모델이 확인한 정확한 CSV 이름에서 확정한다.

## history 범위와 제한

12개 history API와 5개 spot API의 세부 원본은 해당 YAML이다.
history는 주가·투자자·프로그램·외국계·NAV·신용잔고를 지원 조합에 따라 조회한다.

| 항목 | 명시한 경우 | 생략한 경우 |
| --- | --- | --- |
| 종료일 | 입력 날짜 유지 | 최근 개장일 |
| 시작일 | 입력 날짜 유지 | 종료일에서 달력상 10일 전 |
| 종료시각 | 입력 시각 유지 | 현재 한국시간 |
| 시작시각 | 입력 시각 유지 | 종료시각에서 10분 전 |

두 날짜·시각이 생략된 intraday는 10일 전 해당 시각에서 10분 앞선 시각부터다.
명시한 시작일은 보존하며 기본 시각의 자정 넘김을 처리한다.
날짜·시각 입력을 받지 않는 API는 최신 응답만 필터한다. 날짜 없는 응답에 요청한 과거 날짜를 붙이지 않는다.
최신 윈도만 확보하면 partial/latest_window, 요청 구간이 응답에 없으면 no_data다.
available_rows는 API가 반환한 행이며 전체 체결·모든 거래일의 완전 수집을 보장하는 표현이 아니다.

투자자 금액은 백만원·수량은 주, 신용잔고는 결제일 기준이다.
프로그램 금액의 단위가 확인되지 않은 필드는 임의 환산하지 않는다.
기본 호출 상한 80회·답변 행 상한 300행이며 상한 도달과 미확보 범위를 최종 LLM에 전달한다.

## 실행 추적·검증·파일 정리

실행마다 `traces/날짜-시각-고유ID.jsonl`이 생성된다. 각 줄은 하나의 JSON 이벤트다.
`span_id`·`parent_span_id`로 호출 관계, 단계별 모델 프롬프트·도구 읽기·실제 GET·응답·오류를 확인한다.
종합 분류와 API 분석의 스키마 오류는 `llm_client.py / run_tool_agent()`가 tool_result 오류로 돌려준다.
미등록 항목을 조용히 삭제하거나 스키마를 완화하지 않는다. 종합 분류는 최대 6회, API 분석은 최대 10회 모델 응답이다.

기존 거대 `split_question()`과 모든 reference 일괄 주입을 제거했다.
이전 LLM API 재제출 도구와 사용하지 않는 `read_skill`·`read_api_spec` 실행 함수도 제거했다.
실행 내부 모델은 `api_models.py`, 검증은 `api_validation.py`, 종합 분류 모델은 `routing_models.py`로 분리했다.

```bash
python -m pytest sample/invest_agent_new/tests -q
```

테스트는 모의 LLM/HTTP로 실제 StateGraph를 실행한다. 원격 KIS·LLM 통합 호출의 성공을 보장하지 않는다.
API별 명세 근거는 YAML의 source 링크와 첨부 자료다.
