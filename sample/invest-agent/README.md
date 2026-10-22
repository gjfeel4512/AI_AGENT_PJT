# LangGraph KIS Agent — 파일·함수별 실행 흐름

현재 코드 기준으로 고객 질문이 지나가는 경로를 1~7번 순서로 설명한다.
현재 활성 담당은 KIS뿐이다. 재무·보고서는 향후 연결할 `WorkflowState.financial_state`,
`report_state`만 남겨 두었으며 실행 노드·구현은 없다. 저장소 루트의 `agent/`는 별도 코드다.

Diagram에서 **함수 이름은 실제 호출**, **대괄호의 단계 설명은 함수 내부 작업**이다.
`submit_plan`, `submit_kis_plan`은 Python 함수가 아니라 모델에 제공하는 제출 도구 이름이다.

## 1. 전체 workflow — 시작부터 최종 출력까지

`llm_demo.py`를 실행하면 `main()`이 환경설정과 질문 입력을 처리하고 `run_question()`을 한 번 호출한다.
`run_question()` 안에서 ontology를 읽고 그래프를 구성한 뒤 `invoke()`로 실행한다.
`build_graph()`는 그래프를 **구성·컴파일**하고, `invoke()`는 그 그래프의 노드를 **실행**한다.
아래에서 `run_question()`으로 되돌아오는 부분은 새로운 호출이 아니라 처음 호출의 계속 실행이다.

```mermaid
sequenceDiagram
    participant U as 고객 / 터미널
    participant M as llm_demo.py · main()
    participant R as llm_demo.py · run_question()
    participant O as ontology/loader.py · load()
    participant B as workflow.py · build_graph()
    participant G as 컴파일된 LangGraph
    U->>M: 프로그램 실행 / 질문 입력
    Note over M: sample/.env 읽기 · 인자 처리 · ExecutionTrace 시작
    M->>R: root, question, model
    R->>O: load(root)
    O-->>R: Ontology 객체
    Note over R: 서울 기준 날짜 · Anthropic 클라이언트 생성
    R->>B: onto, llm, model, today
    Note over B: 노드·엣지 등록 → builder.compile()
    B-->>R: 실행 가능한 그래프
    R->>G: graph.invoke(question을 담은 State)
    Note over G: supervisor_plan → supervisor_dispatch → kis_agent<br/>담당 결과 수집 후 반복 → finalize
    G-->>R: 최종 State
    Note over R: 계획 · 관계 경로 · 담당 결과 · answer 출력
    R-->>M: 실행 완료
    M-->>U: 콘솔 결과와 추적 파일
```

이후 2번은 그래프 구성, 3~7번은 `invoke()`가 시작된 뒤의 실행 흐름을 확대한다.

## 2. 그래프 구성과 State — workflow.py / build_graph()

`build_graph()` 안의 중첩 함수는 LangGraph 노드 및 보조 함수로 등록된다.
함수를 정의하는 시점에는 고객 질문을 분석하지 않는다. 실제 노드 실행은 `invoke()`에서 시작한다.

```mermaid
flowchart TD
    A["workflow.py · build_graph() 호출"] --> B["내부 단계: supervisor_plan / supervisor_dispatch / kis_agent / finalize 정의"]
    B --> C["StateGraph(WorkflowState) 생성"]
    C --> D["add_node() · add_edge() · add_conditional_edges()"]
    D --> E["builder.compile(): 컴파일된 그래프 반환"]
    E --> F["llm_demo.py · run_question()으로 복귀"]
    F --> G["graph.invoke(): 여기서 노드 실행 시작"]
```

컴파일된 그래프의 실행 경로는 다음과 같다.

```mermaid
flowchart TD
    S["START"] --> P["workflow.py · supervisor_plan(state)"]
    P --> D["workflow.py · supervisor_dispatch(state)"]
    D --> R{"workflow.py · route(state)"}
    R -->|current.agent = market| K["workflow.py · kis_agent(state)"]
    K --> D
    R -->|current 없음| F["workflow.py · finalize(state)"]
    F --> E["END"]
```

| State 항목 | 의미 |
| --- | --- |
| `question` | 고객 원문 |
| `plan` | LLM이 제출하고 검사한 `Plan` |
| `pending` | 아직 배정하지 않은 `Task` 목록 |
| `current` | 이번에 처리할 작업 |
| `results` | 작업 ID별 담당 결과 |
| `relation_routes` | 작업별 관계 검색 조건·API 후보·담당 경로 |
| `blocked` | 종합 계획에 거절 또는 추가 확인이 있어 실행을 보류하는지 |
| `answer` | 최종 표시 문구 |
| `financial_state`, `report_state` | 향후 통합용 슬롯. 현재 생성·소비하지 않음 |

각 노드는 State 전체를 새로 만드는 대신 **변경할 항목의 딕셔너리**를 반환한다.
LangGraph가 반환된 항목을 State에 반영한다.

## 3. 종합 Agent — 질문을 작업으로 분해

예시 질문은 **“삼성전자 현재가와 SK하이닉스 최근 한 달 외국인 순매수를 알려줘”**다.
상위 진입 경로부터 포함하면 다음과 같다.

```mermaid
flowchart TD
    A["llm_demo.py · main(): 설정과 질문 입력"] --> B["llm_demo.py · run_question()"]
    B --> C["ontology/loader.py · load(root): Ontology 반환"]
    C --> D["workflow.py · build_graph(): 구성 / compile"]
    D --> E["run_question() 내부: graph.invoke()"]
    E --> F["workflow.py · supervisor_plan(state)"]
    F --> G["harness.py · read_agent('supervisor'): agents/supervisor.md"]
    G --> H["planner.py · split_question(): 기본 plan_fn"]
    H --> I["relations.py · question_relations(): 용어별 관계 힌트"]
    I --> J["llm_client.py · call_llm(): messages.create()"]
    J --> K["LLM: submit_plan 도구로 작업 목록 제출"]
    K --> L["planner.py: Plan.model_validate() → validate_plan()"]
    L --> M["relations.py · search_relations(): 작업별 지원 검사"]
    M --> N["planner.py · ordered_tasks(): 선행 관계 검사 / 정렬"]
    N --> O["supervisor_plan() 계속 실행: pending / results / blocked / relation_routes 반환"]
```

`split_question()`은 공통 vocabulary·aliases·API 이름/태그 요약·종목 마스터와 관계 힌트를
모델에 전달한다. API의 상세 입력은 이때 모두 보내지 않고 KIS 담당이 나중에 읽는다.

`question_relations()`는 예를 들어 `현재가 → provides:price ← 지원 API → 담당` 경로를 찾는다.
이는 **부분 용어의 힌트**다. 기업·지표·기간을 묶어 작업으로 나누는 것은 LLM이 수행한다.
등록되지 않은 표현도 LLM이 공통 개념으로 해석하면 작업별 관계 검색이 가능하다.

예시 질문에서 기대하는 작업 구분은 다음과 같다. ID는 LLM이 정하므로 아래 ID는 설명용이다.

| 항목 | 작업 A | 작업 B |
| --- | --- | --- |
| `entity` | 삼성전자 | SK하이닉스 |
| `agent` | market | market |
| `target` | stock | stock |
| `provides` | price | investor_flow |
| `period.kind` | realtime | range |
| `investor_type` | 없음 | foreign |
| `measure` | 없음 | net_buy |
| `depends_on` | 일반적으로 비어 있음 | 일반적으로 비어 있음 |

“최근 한 달”의 구체적인 날짜는 실행일을 기준으로 모델이 구성하고 코드가 날짜 형식을 검사한다.
기간이 다르면 각 Task에 따로 보존하며 두 기업의 조건을 하나로 합치지 않는다.
현재 재무·보고서 요청은 지원하지 않는다. 미지원 요청을 KIS로 바꾸거나 조용히 누락하지 않도록
지침을 전달하며, `Task.agent`도 `market`만 허용한다.

## 4. 종합 Agent — 다음 작업 선택과 담당 배정

`workflow.py`의 `supervisor_dispatch()`는 질문을 다시 해석하지 않는다.
이미 생성된 `pending`, `depends_on`, `results`를 보고 배정할 작업을 선택한다.

```mermaid
flowchart TD
    A["workflow.py · supervisor_dispatch(state)"] --> B{"blocked이거나 pending이 비었는가?"}
    B -->|예| C["current = None 반환"]
    B -->|아니오| D["내부 단계: depends_on의 모든 ID가 results에 있는 작업 검색"]
    D --> E{"배정 가능한 작업이 있는가?"}
    E -->|없음| X["ValueError: 실행 가능한 선행 작업 없음"]
    E -->|있음| F["current에 선택 작업 / pending에서 해당 작업 제거"]
    C --> G["workflow.py · route(state)"]
    F --> G
    G -->|current 없음| H["workflow.py · finalize(state)"]
    G -->|market| I["workflow.py · kis_agent(state)"]
```

예시의 두 작업은 같은 `kis_agent` 노드를 순차적으로 사용한다.
`ordered_tasks()`가 선행 관계에 맞춰 정리하고, `supervisor_dispatch()`가 결과가 모인 작업을 고른다.
현재는 결과의 **성공 여부가 아니라 작업 ID의 존재**를 확인한다. 실패한 선행 작업에 대한
자동 재계획·재시도·성공 조건별 분기는 구현되어 있지 않다.

## 5. KIS Agent — 관계 검색과 skill/reference로 API·입력 선택

`workflow.py / kis_agent()`가 역할 문서를 읽고 `kis_planner.py / plan_kis_task()`를 호출한다.
그 안의 `choose_plan()`이 LLM 도구 루프를 실행한다.

```mermaid
flowchart TD
    A["workflow.py · kis_agent(state)"] --> B["harness.py · read_agent('kis'): agents/kis.md"]
    B --> C["kis_planner.py · plan_kis_task() → choose_plan()"]
    C --> D["harness.py · skill_index(): skill 이름 / 설명 목차"]
    D --> E["llm_client.py · call_llm(): 모델 응답"]
    E --> T{"응답의 tool_use 이름"}
    T -->|search_relations| R["relations.py · search_relations(): 조건 → API → 담당"]
    T -->|read_skill| S["harness.py · read_skill(): 선택한 SKILL.md"]
    T -->|read_reference| V["harness.py · read_reference(): 등록된 상세 문서"]
    T -->|read_api_spec| P["harness.py · read_api_spec(): YAML 명세 / 출력 계약 / 코드"]
    R --> U["choose_plan() 내부: tool_result를 다음 메시지에 추가"]
    S --> U
    V --> U
    P --> U
    U --> E
    T -->|submit_kis_plan| Q["KisPlan.model_validate(): 최종 계획 파싱"]
    Q --> K["kis_planner.py · validate_kis_plan()"]
```

이 diagram은 도구별 분기다. 역할 지침은 **관계 검색 → skill → reference → API 명세 → 제출**을 권한다.
코드는 최종 제출 전 관계 검색·skill/reference 읽기·사용 API 명세 확인을 요구하지만,
모든 읽기 도구 사이의 순서를 위 순서 그대로 강제하는 것은 아니다. reference는 해당 skill을 먼저 읽어야 한다.

| 구분 | 파일 | 내용 |
| --- | --- | --- |
| 종합 역할 | `agents/supervisor.md` | 질문 분해·담당 범위·위임 원칙 |
| KIS 역할 | `agents/kis.md` | 관계 검색과 skill 탐색·제출 원칙 |
| 현재가 skill | `skills/kis-price/SKILL.md` | 현재가 처리 절차와 reference 링크 |
| 현재가 상세 | `skills/kis-price/references/price.md` | 현재가 API 후보·입력 구성 |
| 수급 skill | `skills/kis-investor-flow/SKILL.md` | 수급/순위 절차와 reference 링크 |
| 수급 상세 | `skills/kis-investor-flow/references/flow.md` | 대상·기간별 API 후보와 필터 |
| 순위 상세 | `skills/kis-investor-flow/references/ranking.md` | 순매수금액 순위 해석과 지원 한계 |

Markdown은 역할과 절차를 설명한다. Python의 `harness.py`, `choose_plan()`이 도구를 실행한다.
VS Code나 Claude가 이 파일들을 자동 실행하는 구조는 아니다.
API 파라미터 상세는 Markdown에 복제하지 않고 기존 YAML을 원본으로 사용한다.

예시에서 삼성전자 현재가는 `kis.inquire_price`, SK하이닉스 기간 수급은
`kis.investor_by_stock_daily`가 관계 검색 후보가 된다. 모델은 명세를 읽고 입력과 후처리를 제출한다.
수급에는 기간·외국인 필터가 필요하고, 요청하지 않은 정렬·상위 N개를 임의로 추가하지 않는다.
“가장 많이 샀다”는 순매수금액 기준으로 해석하도록 reference에 적혀 있지만,
전체 시장 수집·집계 실행기가 없으므로 전체 시장 순위를 완료할 수는 없다.

## 6. 계획 검증과 담당 결과 저장

현재 검사는 YAML 전체를 실행 전에 검사하는 방식이 아니라 **고객 질문으로 만든 계획**을 대상으로 한다.
관계 검색에서 후보가 나와도 TODO 입력이나 잘못된 날짜·종목코드 때문에 실행 준비는 실패할 수 있다.

```mermaid
flowchart TD
    A["planner.py · validate_plan(): 종합 계획 검사"] --> B["기업 / 시장 / 분류값 / 기간 / 의존 관계 검사"]
    B --> C["relations.py · search_relations(): 조건에 맞는 담당/API 지원 경로 검사"]
    C --> D["KIS 담당의 choose_plan(): 문서 읽기와 최종 제출"]
    D --> E["KisPlan.model_validate(): 필드와 후처리 형태 검사"]
    E --> F["kis_planner.py · validate_kis_plan()"]
    F --> G["candidates(): 관계 검색으로 API 적합성 확인"]
    G --> H["task_intent() / stock_for() / fill_kis_params(): 입력 기대값 확인"]
    H --> I{"API / 기업 / 기간 / TODO / 필터 / 필드 / 순서 적합?"}
    I -->|예| J["plan_kis_task(): prepared_only 또는 unsupported / needs_input 반환"]
    I -->|ValueError| K["workflow.py · kis_agent(): failed 결과 구성"]
    J --> L["workflow.py · save(): results의 task ID에 저장"]
    K --> L
    L --> M["supervisor_dispatch()로 돌아가 다음 작업 선택"]
```

| 검사 위치 | 확인 내용 |
| --- | --- |
| `planner.py / validate_plan()` | 빈 계획·중복 ID·등록 기업/시장·분류값·기간 종류·지원 API·선행 ID |
| `planner.py / ordered_tasks()` | 의존 관계 순환 여부 |
| `kis_planner.py / choose_plan()` | Task와 같은 관계 검색 조건, 문서 읽기, 확인한 API만 제출, 응답 횟수 제한 |
| `harness.py / read_reference()` | 등록된 skill의 링크·경로 범위 |
| `kis_planner.py / validate_kis_plan()` | API 태그 적합성·입력 명세·종목코드·기간·TODO·출력 필드·필수 필터·연산 순서 |

`choose_plan()`은 최대 8회 모델 응답, 한 응답의 도구 호출은 최대 8개로 제한한다.
지원 범위 부족은 `unsupported`, 고객 조건 확인은 `clarifications`로 구분한다.
종합 계획에서 거절/추가 확인이 있으면 전체 담당 배정을 보류한다.
KIS 담당에서 발생한 상태는 작업별 결과로 보관하며 나머지 배정 흐름은 계속 진행된다.
KIS 계획의 `ValueError`는 작업 실패로 표시하지만 인증·네트워크 등 SDK 오류를 모두 변환하는 처리는 없다.

## 7. 최종 응답과 실제 관계 경로 확인

`workflow.py / finalize()`는 담당 결과를 모아 표시 문구를 만든다.
별도 LLM 보고서 작성 단계는 없으며, 최종 State를 받은 `run_question()`이 결과를 출력한다.

```mermaid
flowchart TD
    A["workflow.py · supervisor_dispatch(): current 없음"] --> B["workflow.py · finalize(state)"]
    B --> C{"state.blocked?"}
    C -->|예| D["거절 사유 / clarifications를 answer에 결합"]
    C -->|아니오| E["작업 순서대로 results에서 상태와 표시 문구 수집"]
    D --> F["answer 반환 → END"]
    E --> F
    F --> G["graph.invoke()가 llm_demo.py · run_question()에 최종 State 반환"]
    G --> H["plan 출력"]
    H --> I["relations.py · format_routes(): relation_routes 출력"]
    I --> J["담당별 results 및 종합 answer 출력"]
    J --> K["execution_trace.py · trace_event(): 완료 기록"]
```

**“삼성전자 현재가를 알려줘”**가 거치는 관계는 다음과 같다.

```mermaid
flowchart LR
    T["용어: 현재가"] -->|means| C["개념: provides = price"]
    A["API: kis.inquire_price"] -->|supports| C
    A -->|handled_by| G["Agent: market"]
    A -->|has_input| P["입력: FID_INPUT_ISCD"]
    P -->|reads_from| S["출처: master.stock_code"]
    A -->|returns| O["출력 계약: price_quote"]
    N["이름: 삼성전자"] -->|identifies| E["종목: 005930"]
    E -->|has_code| V["코드: 005930"]
    E -->|listed_in| M["시장: KOSPI"]
```

개념에서 API를 찾을 때는 원본 `API → supports → 개념` 관계를 역방향으로 탐색한다.
기업명·입력 출처의 관계도 그래프에 보관하지만, 실제 파라미터 기대값은 기존
`stock_for()`·`fill_kis_params()`가 마스터와 API 명세를 사용해 검사한다.

터미널 출력은 다음처럼 나타난다. 작업 ID와 조건 순서는 모델·실행에 따라 달라질 수 있다.

```text
== 요청별 ontology 관계 검색: Agent/API 후보 경로 ==
[작업 ID] 조건: {'target': ['stock'], 'provides': ['price'], ...}
  API kis.inquire_price → handled_by → Agent market
    concept:target:stock ← supports ← api:kis.inquire_price
    concept:provides:price ← supports ← api:kis.inquire_price
```

`relation_routes`는 종합 Agent가 기록한 작업별 후보 경로,
`results[작업 ID].consulted.relations`는 KIS 모델이 도구로 검색한 경로다.
`consulted.skills`, `references`, `apis`에는 실제 읽은 문서와 명세 목록이 담긴다.
경로에는 원본 파일을 가리키는 `source`도 기록된다. 그래프는 매번 원본에서 구성하며 DB에 저장하지 않는다.

현재 `prepared_only`는 **API·파라미터·후처리 계획 생성 및 검증 완료**를 뜻한다.
실제 시세나 순매수 수치를 조회했다는 뜻이 아니다.

## 부록 A. 파일 구성과 ontology 원본

```text
llm_demo.py                       설정·질문 입력·그래프 실행·출력
workflow.py                       State·그래프 구성·작업 배정·결과 수집
planner.py                        Plan / Task / Period·질문 분해·계획 검증
kis_planner.py                    KIS LLM 도구 루프·API/입력/후처리 선택과 검사
relations.py                      메모리 관계 그래프·경로 검색·표시·단독 실행
harness.py                        Agent 문서·skill·reference·API 명세 읽기
llm_client.py                     공통 Anthropic 호출·추적
execution_trace.py                함수 입출력·오류·소요 시간 JSONL 기록
ontology/loader.py                YAML·CSV → Ontology 객체
knowledge/                        공통 분류·별칭·API·표준 출력 계약·규칙
agents/                           supervisor.md / kis.md
skills/*/SKILL.md                  작업별 절차와 상세 문서 목차
skills/*/references/              상세 지식
master/stocks.csv                 두 기업의 샘플 종목 마스터
tests/                            그래프·계획·harness·관계 검색·추적 테스트
```

| 원본 | 현재 사용처 |
| --- | --- |
| `knowledge/vocabulary.yaml` | 공통 개념·허용 값·Agent·시장 코드. planner와 입력 검사에 사용 |
| `knowledge/aliases.yaml` | 고객 표현과 개념 연결. LLM 참고 및 용어별 관계 힌트 |
| `knowledge/capabilities.yaml` | API의 tags·agent·inputs·output. 관계 생성 및 입력 검사 |
| `knowledge/data_contracts.yaml` | 출력의 표준 필드. API 명세 읽기 및 후처리 필드 검사 |
| `knowledge/rules/*.yaml` | load()에서 읽어 보관하지만 별도 규칙 실행 엔진은 없음 |
| `master/stocks.csv` | 기업 식별·종목코드·소속 시장 |

ontology는 공통 의미와 명세, 관계 검색은 그 연결을 탐색하는 수단,
skill/reference는 처리 지침, LangGraph는 실행 순서와 상태를 담당한다.
이 그래프에는 공시 원문·기업 사업관계·보고서 근거 사실을 아직 적재하지 않았다.

## 부록 B. 실행 방법과 VS Code

저장소 루트에서 필요한 패키지를 현재 Python 환경에 설치한 뒤 실행한다.

```bash
uv pip install PyYAML 'pydantic>=2' 'anthropic>=0.40' 'python-dotenv>=1.0' 'langgraph>=1.0,<2'
python sample/invest-agent/llm_demo.py
```

설정 파일은 **`sample/.env`**다.

```dotenv
ANTHROPIC_API_KEY=발급받은_API_키
ANTHROPIC_MODEL=claude-haiku-5-5
```

실행 위치와 무관하게 `llm_demo.py` 위치를 기준으로 .env를 읽으며 기존 환경변수는 덮어쓰지 않는다.
인자가 없으면 터미널에서 질문을 입력받는다. 질문을 실행 인자로 줄 수도 있다.
실제 LLM 호출에는 인증·인터넷·사용 비용이 필요하며, 모델 ID는 계정에서 사용 가능한 값으로 설정한다.
VS Code에서는 `llm_demo.py`를 진입점으로 열고 `console`을 `integratedTerminal`로 설정한다.
`load()`·`supervisor_plan()`·`split_question()`·`choose_plan()` 등에 breakpoint를 두면 파일을 넘나들며 확인할 수 있다.

### API 키 없이 관계 검색만 실행

```bash
python sample/invest-agent/relations.py '삼성전자 현재가를 알려줘' --target stock --provides price --time realtime
```

질문에서 용어별 관계 힌트를 찾고 **직접 지정한 조건**으로 Agent/API 후보를 검색한다.
이 명령은 LLM으로 질문을 자동 분해하지 않는다. 자동 분해까지 확인하려면 `llm_demo.py`를 실행한다.

## 부록 C. 실행 추적

실행마다 `traces/날짜-실행ID.jsonl`이 생성되고 터미널에 경로가 표시된다.
터미널에는 단계 요약, JSONL에는 start 입력 / end 출력 / error와 상위 호출을 기록한다.

| 항목 | 의미 |
| --- | --- |
| `run_id` | 질문 실행 단위 |
| `span_id` | 개별 함수 호출 |
| `parent_span_id` | 상위 함수 호출 |
| `duration_ms` | 하위 호출 시간을 포함한 소요 시간 |
| `relations.py · question_relations` | 원문에서 찾은 용어별 경로 |
| `relations.py · search_relations` | 작업별 조건과 담당/API 경로 |
| `harness.py · read_skill / read_reference / read_api_spec` | 실제 읽은 문서·명세 |

`--trace-dir`로 저장 폴더를 바꿀 수 있다. 기본 traces 폴더는 Git에서 제외한다.
키·SDK 객체는 제외하고 알려진 비밀 값을 마스킹하지만 질문·프롬프트·응답은 로컬에 저장한다.
기존 추적 파일은 과거 실행 기록이며 새 코드 기준으로 수정하지 않는다.

## 부록 D. 테스트와 미구현 범위

```bash
python -m pytest sample/invest-agent/tests -q
```

외부 호출 대역으로 실제 StateGraph 실행·다중 Task 배정·모델 계획 검사·문서 읽기·관계 검색·추적·
향후 연결 State 보존을 검사한다. 테스트 통과가 실제 API 응답이나 모델 판단의 정확성을 증명하지는 않는다.

현재 미구현 범위는 다음과 같다.

- KIS HTTP 호출·인증 토큰·실제 응답 변환과 데이터 수집.
- 전체 기간 수집·후처리 실행·전체 시장 종목 수집·집계·순위 계산.
- 재무·보고서 Agent 연결, DART·웹 검색, 근거 기반 보고서 본문 작성.
- 대화 재개·자동 재계획·실패한 선행 작업에 대한 정책.
- YAML rules를 실행하는 별도 엔진, 그래프DB 저장, 문서 GraphRAG.

후처리는 현재 `filter / sort / limit / select` 계획을 받아 필드·기간·투자자 조건과 순서를 검사한다.
TODO가 있는 입력은 선택된 API의 계획 검사에서 거부한다. 샘플 종목을 시장 전체로 간주하지 않는다.
