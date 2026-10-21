# 온톨로지 샘플 (knowledge/ + ontology/)

```
knowledge/              # 도메인 지식 (사람이 고치는 YAML)
  vocabulary.yaml       # 분류 축과 허용 값, 시장 코드 매핑, Agent 목록(needs)
  aliases.yaml          # 고객 용어 -> (축: 값)
  capabilities.yaml     # API마다 분류 태그 · 담당 Agent · 입력 출처 · 출력 계약 · 화면
  metrics.yaml          # (멀티 Agent) 재무 지표 사전 · 계정 ID · 계산식 · SQL 템플릿
  reports/              # (멀티 Agent) 보고서 구성 · 먼저 실행할 Agent · 섹션
  data_contracts.yaml   # 조회 결과의 표준 형태와 API별 필드 매핑
  rules/                # plan / result / combination 규칙 (on_failure = LangGraph 분기)
master/stocks.csv       # 종목코드 · DART 고유번호 마스터
ontology/               # 위 파일을 읽고 쓰는 Python
  loader.py             # 읽기 + 버전 해시
  validator.py          # 파일 간 참조 무결성 검사 (ERROR면 배포 차단)
  index.py              # 용어 매칭 · 종목 찾기 · Agent 선택 · API 후보 · 재무 지표 찾기
demo.py                 # 질문 5개를 Supervisor → Agent(단독/병렬) → 보고서 순서로 흘려 보는 데모
```

실행
```
conda env create -f environment.yml
conda activate invest-agent-onto
python demo.py
```

TODO로 표시된 값(시장별 투자자매매동향(시세)의 시장 코드, 일별 API 응답 필드명)은
실제 KIS 응답을 확인한 뒤 채운다. validator가 WARN으로 알려 준다.
