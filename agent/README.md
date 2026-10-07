# 재무 Agent

DART 사업보고서의 재무 데이터를 근거로 재무 수치를 조회·계산·비교하는 Claude 툴콜링 Agent.

## 구조

```
agent/
  finance_agent.py        # Claude 툴콜링 루프 + 시스템 프롬프트 (Agent 본체)
  cli.py                  # 터미널에서 질문하는 진입점
  env.py                  # .env 로더
  financial/
    dart_financials.py    # 기업명 검색, DART 주요계정 조회 (fnlttSinglAcnt.json)
    ratios.py             # 재무비율 계산 (순수 함수)
    tools.py              # Agent가 호출하는 도구 3개 + 스키마
tests/                    # 네트워크 없이 도는 단위 테스트 (가짜 DART/가짜 LLM)
evals/financial_questions.json   # 평가 질문 세트 뼈대 (expected는 실제 값으로 채울 것)
```

도구: `search_company`, `get_financial_statements`, `calc_financial_ratio`.
도구는 실패해도 예외 대신 `{"error", "hint"}`를 돌려주고, Agent가 이를 읽고 스스로 재시도한다(예: 아직 공시 전인 연도면 전년도로 다시 조회).

## 실행

저장소 루트에서:

```
pip install -r requirements-agent.txt
# .env에 DART_API_KEY 입력
# LLM_PROVIDER=ollama(무료, 기본값)면 OLLAMA_MODEL만, =anthropic이면 ANTHROPIC_API_KEY도 입력
python -m pytest -q
python -m agent.cli "삼성전자와 SK하이닉스의 최근 3개년 영업이익률을 비교해줘" -v
```

## 설계 결정

- 재무 데이터는 별도 DB에 적재하지 않고 질문마다 DART에서 실시간으로 가져온다. 미리 쌓아 둬도 "최신성"에 득이 없고, 조회 자체가 가벼워서 캐시(기업 코드만 로컬 캐시) 외엔 저장할 이유가 없다.
- 두 회사 이상 비교는 회사별로 각각 도구를 호출한 뒤 Agent가 표로 정리한다(별도의 "비교 도구"를 만들지 않음).
- `calc_financial_ratio`는 회사가 파일럿 종목(`pipeline/config/pilot_companies.py`, IT·제조·금융 10개)에 속하면 같은 업종 다른 회사들의 평균을 `sector_avg_pct`로 같이 돌려준다. 파일럿 밖 회사는 업종 비교 없이 수치만 나온다 — 업종 목록을 늘리려면 그 파일만 수정.
- 턴 횟수(`max_turns`) 말고 전체 실행시간도 예산으로 둔다(`max_seconds`, 기본 600초, `AGENT_MAX_SECONDS`로 조정). 로컬 CPU 모델은 질문이 복잡하면 턴당 수십초~분이 걸려서, 턴 수만으론 "너무 오래 걸리고 있다"를 못 잡기 때문.

## 한계 (알고 쓰기)

- 사업보고서 기준 3개년만 다룬다 (분기·반기 미지원).
- DART는 과거 실적만 제공하고 향후 실적 추정치(컨센서스)는 없다. 추정치가 필요한 질문에는 답하지 않는다.
- ROE/ROA는 평균이 아닌 기말 기준 단순 계산이다.
- 회사명은 DART 등록명 기준이다 (SK→에스케이, LG→엘지는 자동 변환, 그 외 영문 약칭은 종목코드로).
- 테스트는 합성 데이터로 계산·루프 로직만 검증한다. 실제 DART 응답 형식과 계정명 매칭은 키로 직접 확인해야 한다.
