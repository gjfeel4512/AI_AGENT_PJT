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
    C --> D["llm_demo.py · run_question()<br/>load() → build_graph() → graph.invoke({'question': question})"]
    D --> START([START])
    START --> R["workflow.py · supervisor_plan()<br/>종합 분류 LLM: 요청 분해·service·선행 관계 지정"]
    R --> DIS["supervisor_dispatch()<br/>Python: 선행 작업이 끝난 작업 선택"]
    DIS -->|선택된 작업 있음| ROUTE{"route(): service / action 확인<br/>설명용 분기 표시"}
    ROUTE -->|api / inquire| AN["api_analyze(): API 의미 분석 LLM"]
    AN --> CS["candidate_search(): CSV 확정·ontology 후보 검색"]
    CS --> PR["api_prepare(): 입력·출력 커버리지 검토"]
    PR --> EX["api_execute(): 실제 GET / 응답 처리"]
    EX --> REC["record_api_result(): 담당 결과 보존"]
    REC --> DIS
    ROUTE -->|financial| FE["financial_execute(): 재무 Agent HTTP 호출(/ask)"]
    FE --> DIS
    ROUTE -->|report: 보고서 담당 미연결| NA["unavailable(): 미연결 결과 보존"]
    ROUTE -->|api / process: 업무처리 미연결| NA
    NA --> DIS
    DIS -->|남은 작업 없음 또는 거절| COL["collect_results(): 모든 담당 결과 수집"]
    COL --> FIN["finalize(): 종합 답변 LLM"]
    FIN --> END([END])
    END --> OUT["계획·관계 경로·담당 결과·고객 답변 출력"]
```

고객 질문은 `llm_demo.py / run_question()`의 `graph.invoke({'question': question})`로 초기 State에 들어간다.
`START`는 시작 표시이며 질문을 분석하는 함수가 아니다. 실제 첫 노드인 `supervisor_plan()`이
`state['question']`을 `planner.py / route_question()`에 전달하여 요청별 담당을 정한다.
이후 `supervisor_dispatch()`가 실행할 작업을 고르고, 조건부 엣지의 `route()`가 이동할 노드를 반환한다.

그림의 `route()` 마름모는 조건부 엣지를 설명하기 위한 표시이며 별도 LangGraph 노드가 아니다.
재무·보고서 분류는 존재하지만 현재 두 담당의 실제 실행 노드는 없으므로 모두 같은 `unavailable` 노드로 이동한다.
API 결과와 미연결 상태를 저장할 때마다 dispatch로 돌아가 다음 작업을 순차 처리하고,
마지막에는 모든 결과를 모아 하나의 고객 답변을 작성한다. `workflow.py / build_graph()`에 등록된 실행 노드는 총 10개다.

각 노드는 별도 입력·출력을 가지며 trace에서 구분한다. 서로 다른 모델을 사용하려면 아래 환경변수를 지정한다.
지정하지 않으면 모두 기존 `ANTHROPIC_MODEL` 또는 `--model` 값을 사용한다. 같은 모델을 써도 대화와 system 지침은 역할별로 분리된다.

| 역할 | 모델 환경변수 | system 원본 |
| --- | --- | --- |
| 종합 분류 | ANTHROPIC_ROUTER_MODEL | agents/supervisor.md |
| API 의미 분석 | ANTHROPIC_API_MODEL | agents/api.md |
| 종합 답변 | ANTHROPIC_ANSWER_MODEL | agents/answer.md |

### YAML·CSV·Markdown과 Python의 역할

YAML은 분류·API 명세·정책을 저장하고, Python이 읽어서 검색·입력 구성·실행 검사를 수행한다.
Markdown은 LLM의 역할과 업무별 해석 지침이다. 파일이 존재하는 것과 실행에서 실제 사용하는 것은 구분한다.

| 파일 | 읽은 뒤 저장되는 위치 | 사용하는 함수·현재 동작 |
| --- | --- | --- |
| knowledge/vocabulary.yaml | Ontology.vocabulary / axes / markets / agents | loader.load(), api_validation.validate_plan(): 허용 분류·담당·시장 검사 |
| knowledge/aliases.yaml | Ontology.aliases | relations의 관계 그래프 구성: 용어→개념 관계. 기존 match_terms()로 질문을 분해하는 방식은 현재 주 경로에 없음 |
| knowledge/capabilities.yaml | Ontology.capabilities의 기본 API | service_index(), check_capability(), search_relations(), plan_kis_task(): 기존 시장·업종 명세 포함 |
| knowledge/quote_apis.yaml | Ontology.capabilities에 병합 | prepare_quote(), required_inputs(), check_quote_outputs(): spot 선택·입력·출력 매핑 |
| knowledge/history_apis.yaml | Ontology.capabilities에 병합 | prepare_history(), history_params(), execute_history(): 기간 조회·입력·응답·페이지 처리 |
| knowledge/quote_policy.yaml | Ontology.quote_policy 및 추가 분류 축 | prepare_quote(), market_clock.quote_context(): 동반 출력·거래시간·거래소 안내. relations에서 필드 별칭 연결 |
| knowledge/history_policy.yaml | Ontology.history_policy | history_window(), execute_history(): 기본 기간·호출 상한·표시 제한 |
| knowledge/data_contracts.yaml | Ontology.contracts | kis_planner.validate_kis_plan(): 기존 일반 KIS 계획의 출력 계약 검사. spot/history의 직접 출력 매핑과는 별도 |
| knowledge/rules/*.yaml | Ontology.rules | load()로 보관하지만 현재 그래프에서 이 규칙 목록을 순회하는 범용 실행기는 없음 |
| knowledge/quote_inventory.yaml | Ontology.quote_inventory | load()로 보관하는 목록. 현재 그래프의 API 선택 함수가 직접 사용하지 않음 |
| master/stocks.csv / upjong.csv / calendar.csv | Ontology.stocks / sectors / calendar | master.lookup.read_master_files(), MasterIndex.resolve(), quote_context(), history_window(): 코드·상품·영업일 확인 |
| master/stock_aliases.csv | 마스터 조회용 별칭 | read_master_files(), MasterIndex의 질문 후보 검색·이름 조회에 사용 |
| agents/supervisor.md / api.md / answer.md | 역할별 system 문자열 | harness.read_agent(): 종합 분류·API 분석·최종 답변에서 각각 사용 |
| skills/*/SKILL.md 및 references/*.md | reference 목차·선택한 본문 | reference_index(), read_reference(), required_references(): 필요한 업무 지침만 모델에 제공 |

`ontology/loader.py / _read_yaml()`은 YAML을 Python dict/list로 읽고, `load()`가 이를 Ontology 객체로 묶는다.
`onto.capabilities`는 YAML의 `apis` 아래 딕셔너리다. `for api_id, api in onto.capabilities.items()`는
최상위 `apis` 문자열이 아니라 그 아래 API ID와 명세를 순회한다. 현재 버전은 파일 버전 해시를 생성하지 않는다.

## 2. 종합 분류 — planner.py / route_question()

종합 LLM은 `routing_models.py / RoutePlan`을 제출한다.
작업별 `id`, `question`, `service(api/financial/report)`, `action(inquire/process)`, `depends_on`만 결정한다.
종목코드·API ID·파라미터·quote/history 세부 객체는 이 스키마에 없다.

최초 입력은 고객 원문, 오늘 날짜, `capability_catalog.py / service_index()`의 작은 담당 목차다.
목차의 API 지원 주제·상품은 ontology의 실제 등록 값에서 생성한다. 보고서의 연결 상태는 미연결, 재무는 연결됨(HTTP).

`check_capability()` 도구는 product/topic/data_kind/series 일부 조건으로 API 후보 존재만 확인한다.
종합 LLM은 API 조회 작업을 제출하기 전에 이 도구로 지원 범위를 확인해야 한다.
`candidate_found`는 API 실행 성공이 아니라 담당에 넘길 근거다. 세부 입력·출력·날짜 지원은 다음 단계에서 확인한다.

예: “삼성전자 현재가와 작년 부채비율을 확인해 보고서를 작성해줘”

```text
api-1: 삼성전자 현재가 → api
fin-1: 삼성전자 작년 부채비율 → financial
rep-1: 보고서 → report / depends_on=[api-1, fin-1]
```

보고서가 미연결이어도 작업을 삭제하지 않는다. 현재가·재무 결과와 보고서 미연결 상태를 함께 최종 답변에 전달한다.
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

### 질문 하나가 실제 구조로 바뀌는 예

아래는 “삼성전자의 현재가와 시가·고가·저가를 알려줘”의 **설명용 예상 입력·출력**이다.
실제 LLM 응답이나 조회 로그를 인용한 것이 아니며 작업 ID·문장은 실행마다 달라질 수 있다.

```mermaid
flowchart TD
    Q["고객 원문"] --> IN["llm_demo.py · run_question()<br/>State.question에 저장"]
    IN --> ROUTER["planner.py · route_question()<br/>supervisor.md + 담당 목차 + check_capability"]
    ROUTER --> TASK["ServiceTask<br/>service=api / action=inquire"]
    TASK --> ANALYZER["api_analyzer.py · analyze_api()<br/>api.md + 현재가 reference + CSV 후보"]
    ANALYZER --> INTENT["ApiIntent<br/>삼성전자 / price / spot / time<br/>price, open, high, low"]
    INTENT --> MATERIAL["api_analyzer.py · materialize_request()<br/>CSV 상품 확인 → 내부 ApiTask.quote 생성"]
    MATERIAL --> SEARCH["kis_planner.py · task_intent()<br/>relations.py · search_relations()"]
    SEARCH --> PREP["quote_tools.py · prepare_quote()<br/>CSV 코드·출력 커버리지·필수 입력 확정"]
    PREP --> HTTP["quote_executor.py · execute_quote()<br/>request_quote() → KIS GET"]
    HTTP --> CHECK["quote_tools.py · check_quote_outputs()<br/>응답 필드·숫자 추출"]
    CHECK --> COL["result_collector.py · collect_results()<br/>수치·단위·출처·상태를 수집"]
    COL --> ANSWER["answer_writer.py · write_answer()<br/>고객에게 설명"]
```

| 단계 | 주요 입력 | 주요 출력 예시 |
| --- | --- | --- |
| 종합 분류 | 고객 원문·날짜·지원 업무 목차 | `{id: t1, service: api, action: inquire, depends_on: []}` |
| API 의미 분석 | t1의 질문·현재가 reference·CSV 후보 | `{entity: 삼성전자, product: stock, topic: price, data_kind: spot, series: time, requested_fields: [price, open, high, low]}` |
| 내부 구조 생성 | ApiIntent와 Ontology | `ApiTask(agent=market, target=stock, provides=price, quote=QuoteRequest(...))` |
| 후보 검색 | Python이 만든 세부 분류 | `kis.inquire_price` 후보와 개념→API→담당 관계 경로 |
| 입력 준비 | 후보 명세·CSV 행·시간/영업일 정책 | `FID_INPUT_ISCD=005930`, 거래소에 맞는 `FID_COND_MRKT_DIV_CODE`, 요청 출력 매핑 |
| 실제 실행 | 검증된 호출 명세·인증 | API 원본 응답 → 검증·추출한 값과 조회 상태 |
| 최종 수집·답변 | 수치·단위·출처·시간대·누락 상태 | 조회된 값으로 현재가·시가·고가·저가 설명. 현재가의 전일대비·등락률도 정책으로 포함 |

종목코드 `005930`은 예시 CSV 식별 결과다. 거래소 입력값은 AUTO의 시간대 판정 및 명세에 따라 달라지므로
이 예시에서 특정 값으로 고정하지 않는다. 실제 가격은 HTTP 응답을 받아야 알 수 있다.
과거 조회라면 `data_kind=history`로 분석하고 날짜·주기를 `HistoryRequest`에 보존하여 history 경로를 탄다.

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

### 담당 선택과 API 후보 선택의 차이

```mermaid
flowchart LR
    Q["고객 query"] --> ROUTER["planner.py · route_question()<br/>LLM이 service와 depends_on 지정"]
    CATALOG["capability_catalog.py<br/>service_index() / check_capability()"] --> ROUTER
    ROUTER --> DIS["workflow.py · supervisor_dispatch()<br/>실행 가능한 작업 선택"]
    DIS --> API["api_analyzer.py · analyze_api()<br/>API 요청의 의미 분류"]
    API --> SEARCH["relations.py · search_relations()<br/>Python이 tags·출력 관계로 후보 검색"]
    ONTO["Ontology.capabilities<br/>API별 tags / outputs / agent"] --> SEARCH
```

예전 예제의 `agents_for()`가 도구 후보로 담당을 모으던 방식과 다르다.
현재는 종합 LLM이 먼저 담당을 정하고, API 담당 안에서 의미 분석 후 Python이 구체적인 API를 찾는다.
`depends_on` ID의 존재·순환은 `routing_models.py / order_tasks()`로 검사한다.
실행 시 dispatch는 선행 ID가 results에 있는 작업을 선택한다. 실제 병렬 실행은 아직 하지 않는다.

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
보고서·업무처리는 `unavailable()`이 `not_connected` 결과를 남긴다(아직 실제 담당 구현 없음).
재무는 `financial_execute()`가 필감중님 팀 재무 Agent의 `/ask` HTTP 엔드포인트를 실제로
호출한다(`llm_demo.py`가 `financial_executor`로 주입) - `financial_state` 슬롯은 향후
구조화된 상태 보존용으로 유지, `report_state`는 보고서 Agent 연결 전까지 미사용.

`result_collector.py / collect_results()`는 원래 담당 작업 목록을 순회해 성공·부분 성공·실패·미연결·
미지원·조건 확인을 모두 수집한다. 선행 작업은 결과 ID가 존재하면 완료된 것으로 취급하되 성공 여부도 최종 근거에 전달한다.
현재 보고서는 실행하지 않으므로 실패한 자료를 바탕으로 보고서를 작성하는 동작은 없다.

### 각 담당 내부 흐름

**API 담당**은 spot/history에 따라 준비 함수와 실행 함수를 나눈다.

```mermaid
flowchart TD
    TASK["내부 ApiTask"] --> PLAN["kis_planner.py · plan_kis_task()"]
    PLAN -->|task.quote| SPOT["quote_tools.py · prepare_quote()<br/>required_inputs()·출력 커버리지·시간대"]
    PLAN -->|task.history| HIST["history_tools.py · prepare_history()<br/>history_window()·history_params()"]
    PLAN -->|기존 시장·업종| LEGACY["fill_kis_params()<br/>현재는 준비만 수행"]
    SPOT --> READY{"prepared_only이고 실행기 연결됨?"}
    HIST --> READY
    READY -->|spot| QE["quote_executor.py · execute_quote()<br/>request_quote()·check_quote_outputs()"]
    READY -->|history| HE["history_executor.py · execute_history()<br/>request_history()·filter_history_rows()"]
    READY -->|아니오| SAVE["record_api_result()<br/>추가 확인·미지원·준비 상태 보존"]
    QE --> SAVE
    HE --> SAVE
    LEGACY --> SAVE
```

`quote`·`history`는 LLM이 직접 제출하는 필드가 아니라 `materialize_request()`가 만드는 내부 처리 구조다.
spot 응답에 필요한 값이 없으면 등록된 보완 호출을 검토한다. history는 API별 페이지·요청 범위·시간 필터를 적용한다.
API가 받지 않는 날짜 입력을 추가하거나 최신 값을 과거 값으로 바꾸지 않는다.

**재무 담당**은 2026-10-22부터 실제로 연결됐다(HTTP 호출). **보고서 담당**은 아직 연결 지점만 존재한다.

```mermaid
flowchart TD
    FIN["ServiceTask.service=financial"] --> ROUTE["workflow.py · route()"]
    ROUTE -->|financial| FE["financial_execute()<br/>requests.post(FINANCE_TEAM_AGENT_URL + '/ask')"]
    FE -->|성공| OK["{'status':'ok','answer':...}"]
    FE -->|requests.RequestException| FAIL["{'status':'failed','answer':'재무 Agent 호출 실패: ...'}"]
    REP["ServiceTask.service=report<br/>depends_on으로 선행 결과 지정"] --> ROUTE
    ROUTE -->|report| NA["workflow.py · unavailable()<br/>not_connected + 안내 + 선행 상태 저장"]
    OK --> DIS["supervisor_dispatch()<br/>다음 작업 선택"]
    FAIL --> DIS
    NA --> DIS
    DIS -->|모든 작업 종료| COL["result_collector.py · collect_results()"]
    COL --> FINAL["answer_writer.py · write_answer()<br/>조회 결과와 미연결 범위를 함께 안내"]
```

재무 Agent 자체의 DART 조회·지표 계산 로직은 이 프로젝트에 재구현하지 않고, 그 팀이 운영하는
`/ask` HTTP 엔드포인트를 그대로 호출해서 답변 텍스트만 받아온다(`llm_demo.py`의
`ask_financial_agent()`, 환경변수 `FINANCE_TEAM_AGENT_URL`, 기본값 `http://localhost:8010`).
보고서 Agent의 웹/DART 검색·본문 작성은 아직 호출 지점이 없다 - 연결되면 `financial_execute`와
같은 패턴(`report_executor` 주입)으로 추가하면 된다. 최종 답변 LLM은 확보한 결과를 설명하는
역할이며 미연결 보고서 Agent가 실행된 것으로 표시하지 않는다.

### 검증은 어느 단계에서 무엇을 검사하는가

| 파일·함수 | 검사 대상 | 실패 시 현재 처리 |
| --- | --- | --- |
| routing_models.py · RoutePlan / ServiceTask | 담당·action·필드 구조 | Pydantic 오류를 LLM에 반환하여 수정 요청 |
| routing_models.py · validate_route() / order_tasks() | 빈 계획·중복 ID·없는 선행 ID·순환 의존 | 종합 분류 tool_result 오류로 재제출 요청 |
| planner.py · route_question() 내부 validate() | API 작업 제출 전 지원 범위 도구 사용 여부 | 미사용이면 모델에 check_capability 호출 요청. 모든 작업별 정확한 조건 일치를 검증하는 기능은 아님 |
| api_analyzer.py · ApiIntent / preserve_time_intent() | 허용 topic·주기·상품·추가 필드, spot에 과거 조건 혼입 | 스키마 오류를 모델에 반환. 기간 조건을 조용히 버리지 않음 |
| api_analyzer.py · analyze_api() 내부 validate() | 필수 reference 읽기·빈 분석·미지원 판단 근거 조회 | API 분석 tool_result 오류로 재제출 요청 |
| api_analyzer.py · materialize_request() | CSV 이름·상품 일치·내부 요청 변환 가능 여부 | 해당 요청만 api_issues에 기록하고 다른 유효 요청 계속 처리 |
| api_validation.py · validate_plan() | 내부 분류 허용값·대상·담당·기간·의존 관계 | 잘못된 내부 요청 차단. 전체 YAML을 사전 검사하는 validator와 다름 |
| quote_tools.py · prepare_quote() / required_inputs() | 필수 입력·거래소·요청 출력 커버리지 | needs_input / unsupported 등으로 기록, 준비되지 않은 호출은 실행하지 않음 |
| history_tools.py · prepare_history() | 기간·상품·주기·필수 입력·출력 열 | 해당 조회의 준비 상태·문제 기록 |
| quote_executor.py · execute_quote() | 실행 직전 원본 명세 재구성·API/파라미터·GET 경로 | 불일치 호출 차단 |
| quote_tools.py · check_quote_outputs() | API 성공 여부·필드·숫자·요청 출력 누락 | 보완 호출 또는 누락·실패 상태 기록 |
| history_executor.py · execute_history() / filter_history_rows() | 실행 입력·응답·범위·날짜 근거·행 처리 | 실패·부분 범위·no_data·warnings 등을 보존 |
| answer_writer.py · write_answer() | 최종 답변이 비어 있는지 | 빈 답변 오류. 작성된 문장의 수치·주장 전체를 재검증하지는 않음 |

`knowledge/rules/*.yaml`이 로딩된다는 이유만으로 해당 규칙이 모두 실행되는 것은 아니다.
현재 검증의 근거는 위 Python 함수들이다. 전체 YAML 정합성을 매 실행마다 검사하던 예전 validator 단계는 없다.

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

## 코드를 읽고 디버깅하는 순서

아래 경로는 모두 `sample/invest_agent_new/` 기준이다. 브레이크포인트는 한 파일에만 제한되지 않으며
`python -m main`과 같은 진입점을 디버깅하면 호출되는 여러 파일의 함수에서 멈출 수 있다.

1. `llm_demo.py / run_question()`: Ontology·실행기·모델 설정 및 `graph.invoke()` 확인.
2. `workflow.py / supervisor_plan()` → `planner.py / route_question()`: 질문이 RoutePlan으로 바뀌는 과정 확인.
3. `workflow.py / supervisor_dispatch()` 및 `route()`: current 작업·pending·depends_on·담당 분기 확인.
4. `api_analyzer.py / analyze_api()` → `llm_client.py / run_tool_agent()`: 필요한 reference와 ApiIntent 제출값 확인.
5. `api_analyzer.py / materialize_request()` → `api_validation.py / validate_plan()`: CSV 상품과 내부 ApiTask 확인.
6. `relations.py / search_relations()` → `kis_planner.py / plan_kis_task()`: 후보·최종 호출 명세 확인.
7. `quote_tools.py / prepare_quote()` 또는 `history_tools.py / prepare_history()`: 코드·기간·필수 입력·출력 확인.
8. `quote_executor.py / execute_quote()` 또는 `history_executor.py / execute_history()`: 실제 호출·응답·가공 결과 확인.
9. `workflow.py / record_api_result()` → `result_collector.py / collect_results()`: 모든 성공·실패·미연결 결과 확인.
10. `answer_writer.py / write_answer()`: 최종 LLM에 전달되는 근거와 고객 답변 확인.

trace에서는 위 함수의 start/end/error 이벤트를 따라가고, API 수치 문제는 실제 GET 응답과
최종 LLM에 전달된 근거를 구분해서 확인한다. 최종 문장이 자연스럽다는 것만으로 조회·해석의 정확성이 검증되지는 않는다.
