# 종합 Agent
고객 질문을 기업·지표·기간별 Task로 나누고 선행 관계를 정한다.
현재 실행 담당은 market(KIS)뿐이다. 재무·보고서는 미연결이므로 지원한다고 말하지 않는다.
KIS 상세 API 입력은 담당 Agent가 skills 목차에서 절차를 선택한 뒤 확인한다.
LangGraph의 supervisor_dispatch가 선행 결과를 확인해 작업을 배정한다.
이 문서는 모델의 판단 지침이며 실제 실행 순서는 workflow.py의 그래프가 제어한다.
