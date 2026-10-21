import json
import logging
from types import SimpleNamespace
from unittest.mock import patch

from agent.finance_agent import FinancialAgent
from agent.financial.dart_financials import CorpInfo
from agent.financial.tools import get_financial_statements_range, run_tool
from tests.conftest import FakeFinancialClient


def test_find_company_name_variants(fake_client):
    assert fake_client.find_company("테스트전자")[0].stock_code == "111111"
    assert fake_client.find_company("SK테스트")[0].corp_name == "에스케이테스트"  # SK -> 에스케이
    assert fake_client.find_company("333333")[0].corp_name == "테스트화학"
    assert fake_client.find_company("없는회사") == []


class HyundaiDecoyClient(FakeFinancialClient):
    """'현대차'로 검색했을 때 이름이 겹치는 무관한 회사로 새지 않는지 확인하기 위한 가짜 클라이언트."""

    def corp_index(self):
        return [
            CorpInfo("00005380", "현대자동차", "005380", "20250101"),
            CorpInfo("00001500", "현대차증권", "001500", "20250101"),  # 이름만 겹치는 무관한 회사
        ]


def test_find_company_nickname_does_not_leak_to_unrelated_company():
    candidates = HyundaiDecoyClient().find_company("현대차")
    assert [c.corp_name for c in candidates] == ["현대자동차"]


class DuplicateNameClient(FakeFinancialClient):
    """이름이 완전히 같은 상장사/비상장사가 둘 다 등록된 경우 (2026-10-20 실제 확인: "카카오"가
    상장사 035720과 비상장 회사 둘 다로 DART에 존재)."""

    def corp_index(self):
        return [
            CorpInfo("00258801", "카카오", "035720", "20240329"),
            CorpInfo("00918444", "카카오", None, "20170630"),
        ]


def test_find_company_prefers_listed_company_when_name_exactly_duplicated():
    candidates = DuplicateNameClient().find_company("카카오")
    assert [c.stock_code for c in candidates] == ["035720"]


class UnlistedOnlyDuplicateClient(FakeFinancialClient):
    """이름이 같은 후보가 전부 비상장이면(상장사가 아예 없으면) 기존처럼 전체를 돌려줘야 한다."""

    def corp_index(self):
        return [
            CorpInfo("00000010", "테스트그룹", None, "20250101"),
            CorpInfo("00000011", "테스트그룹", None, "20250102"),
        ]


def test_find_company_keeps_all_candidates_when_none_are_listed():
    candidates = UnlistedOnlyDuplicateClient().find_company("테스트그룹")
    assert len(candidates) == 2


def test_group_name_query_asks_for_exact_company_instead_of_guessing(fake_client):
    # "삼성"은 DART에 그 자체로 등록된 무관한 회사로 조용히 "확정"되기 쉽다(2026-10-20 확인) -
    # find_company를 부르기도 전에 대표 계열사 예시로 되물어야 한다. company_aliases.csv의
    # group 행으로 들어오므로 fake_client의 corp_index에 "삼성"이 없어도 이 단계에서 걸린다.
    out = run_tool(fake_client, "get_financial_statements", {"company": "삼성", "bsns_year": 2024})
    assert "그룹명" in out["error"]
    assert "삼성전자" in out["hint"]


def test_group_name_particle_matches_final_consonant(fake_client):
    # 받침 있는 그룹명("현대중공업") vs 없는 그룹명("포스코")에서 조사(은/는)가 갈려야 한다
    # (2026-10-21 확장: SK/롯데/금호/현대중공업/포스코/대림 추가하면서 같이 검증).
    with_batchim = run_tool(fake_client, "get_financial_statements", {"company": "현대중공업", "bsns_year": 2024})
    assert "'현대중공업'은" in with_batchim["error"]
    without_batchim = run_tool(fake_client, "get_financial_statements", {"company": "포스코", "bsns_year": 2024})
    assert "'포스코'는" in without_batchim["error"]


def test_ratio_tool_returns_three_years_with_source(fake_client):
    out = run_tool(fake_client, "calc_financial_ratio",
                   {"company": "테스트전자", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert [r["year"] for r in out["results"]] == ["2022", "2023", "2024"]
    assert [r["value_pct"] for r in out["results"]] == [5.0, 8.0, 10.0]
    assert out["source"]["rcept_no"] == "20250311000001"
    assert out["fs_type"] == "연결"


def test_tool_errors_are_returned_not_raised(fake_client):
    no_data = run_tool(fake_client, "get_financial_statements", {"company": "테스트전자", "bsns_year": 2025})
    assert "error" in no_data and "2024" in no_data["hint"]
    not_found = run_tool(fake_client, "get_financial_statements", {"company": "없는회사", "bsns_year": 2024})
    assert "error" in not_found
    ambiguous = run_tool(fake_client, "search_company", {"query": "테스트"})
    assert len(ambiguous["candidates"]) == 3
    bad = run_tool(fake_client, "calc_financial_ratio", {"company": "테스트전자", "ratio_type": "per", "bsns_year": 2024})
    assert "error" in bad
    assert "error" in run_tool(fake_client, "no_such_tool", {})
    assert "error" in run_tool(fake_client, "get_financial_statements", {"company": "테스트전자"})


class AuditReportOnlyClient(FakeFinancialClient):
    """감사보고서만 내고 사업/반기/분기보고서는 한 번도 안 낸 비상장사 (2026-10-20 실제 사례:
    펜타시스템테크놀러지). fetch_key_accounts는 평범하게 NoDataError만 내지만, search_filings가
    카테고리 'A'(정기공시)에서 항상 빈 리스트를 돌려준다는 점이 다르다."""

    def search_filings(self, corp_code, bgn_de, end_de, pblntf_ty=None, pblntf_detail_ty=None, page_count=100):
        self.calls.append(("search_filings", corp_code, pblntf_ty))
        return []


def test_get_financial_statements_tells_audit_report_only_companies_not_to_retry():
    client = AuditReportOnlyClient()
    out = run_tool(client, "get_financial_statements", {"company": "테스트전자", "bsns_year": 2025})
    assert "제출한 적이 없어" in out["error"]
    assert "재시도하지 마세요" in out["hint"]


def test_get_financial_statements_range_returns_only_requested_metrics(fake_client):
    out = get_financial_statements_range(fake_client, "테스트전자", years=5)
    assert out["company"] == "테스트전자" and out["stock_code"] == "111111"
    assert out["years"]
    for accounts in out["years"].values():
        assert set(accounts) <= {"revenue", "operating_income", "net_income"}


def test_get_financial_statements_range_rejects_unknown_company(fake_client):
    out = get_financial_statements_range(fake_client, "없는회사", years=5)
    assert "error" in out


class SectorFakeClient(FakeFinancialClient):
    """파일럿 종목(005930, 000660 모두 IT) 두 개로 업종 평균 계산을 검증하기 위한 가짜 클라이언트."""

    def corp_index(self):
        return [
            CorpInfo("00593000", "삼성전자", "005930", "20250101"),
            CorpInfo("00066000", "SK하이닉스", "000660", "20250101"),
        ]

    def fetch_key_accounts(self, corp_code, bsns_year, fs_div="CFS"):
        accounts = {"operating_income": 100, "revenue": 1000} if corp_code == "00593000" else {"operating_income": 50, "revenue": 1000}
        return {"fs_div": fs_div, "rcept_no": "X", "years": {str(bsns_year): accounts}}


def test_calc_ratio_adds_sector_average_for_pilot_companies():
    out = run_tool(SectorFakeClient(), "calc_financial_ratio",
                    {"company": "005930", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert out["sector"] == "IT"
    assert out["sector_avg_pct"] == 5.0  # SK하이닉스 50/1000*100, 삼성전자 자신은 제외
    assert out["sector_sample_size"] == 1


def test_calc_ratio_has_no_sector_fields_for_non_pilot_company(fake_client):
    out = run_tool(fake_client, "calc_financial_ratio",
                    {"company": "테스트전자", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert "sector" not in out and "sector_avg_pct" not in out


class AnomalySectorFakeClient(FakeFinancialClient):
    """IT 업종에 4개사(005930=대상, 나머지 3개=피어 9/10/11% 클러스터)를 둬서 z-score 이상치
    탐지를 검증한다. 005930의 영업이익(target_operating_income)만 테스트마다 바꿔서 쓴다."""

    def __init__(self, target_operating_income: int):
        super().__init__()
        self._target_operating_income = target_operating_income

    def corp_index(self):
        return [
            CorpInfo("00593000", "삼성전자", "005930", "20250101"),
            CorpInfo("00066000", "SK하이닉스", "000660", "20250101"),
            CorpInfo("00354200", "NAVER", "035420", "20250101"),
            CorpInfo("00357200", "카카오", "035720", "20250101"),
        ]

    def fetch_key_accounts(self, corp_code, bsns_year, fs_div="CFS"):
        peer_income = {"00066000": 100, "00354200": 110, "00357200": 90}
        op_income = self._target_operating_income if corp_code == "00593000" else peer_income[corp_code]
        return {"fs_div": fs_div, "rcept_no": "X", "years": {str(bsns_year): {"operating_income": op_income, "revenue": 1000}}}


def test_calc_ratio_flags_anomaly_when_far_from_sector_peers():
    out = run_tool(AnomalySectorFakeClient(target_operating_income=500), "calc_financial_ratio",
                    {"company": "005930", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert out["sector_avg_pct"] == 10.0  # (10+11+9)/3
    assert out["anomaly"]["is_anomaly"] is True
    assert out["anomaly"]["z_score"] == 40.0  # (50-10)/stdev([9,10,11])=1
    assert "note" in out["anomaly"]


def test_calc_ratio_does_not_flag_anomaly_when_close_to_sector_peers():
    out = run_tool(AnomalySectorFakeClient(target_operating_income=100), "calc_financial_ratio",
                    {"company": "005930", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert out["anomaly"]["is_anomaly"] is False
    assert out["anomaly"]["z_score"] == 0.0
    assert "note" not in out["anomaly"]


def test_calc_ratio_has_no_anomaly_field_when_too_few_peers_for_stdev():
    # SectorFakeClient는 IT에 2개사뿐이라 자기 자신 빼면 peer가 1개 - stdev 정의 안 됨
    out = run_tool(SectorFakeClient(), "calc_financial_ratio",
                    {"company": "005930", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert "anomaly" not in out


def test_calc_ratio_includes_sector_rank_for_pilot_companies():
    # 피어(9/10/11%) 대비 target_operating_income=500 -> 50%로 4개사 중 1위
    out = run_tool(AnomalySectorFakeClient(target_operating_income=500), "calc_financial_ratio",
                    {"company": "005930", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert out["sector_rank"] == {"rank": 1, "of": 4, "percentile_top_pct": 25.0}

    # target_operating_income=100 -> 10%로 피어(9/10/11%) 사이, 4개사 중 2위
    out2 = run_tool(AnomalySectorFakeClient(target_operating_income=100), "calc_financial_ratio",
                    {"company": "005930", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert out2["sector_rank"] == {"rank": 2, "of": 4, "percentile_top_pct": 50.0}


def test_get_financial_statements_includes_growth(fake_client):
    out = run_tool(fake_client, "get_financial_statements", {"company": "테스트전자", "bsns_year": 2024})
    growth = out["growth"]
    assert growth["revenue"]["yoy_pct"] == {"2023": 25.0, "2024": 20.0}
    assert growth["revenue"]["cagr_pct"] == 22.47  # (3,000,000/2,000,000)^(1/2)-1
    assert growth["operating_income"]["yoy_pct"] == {"2023": 100.0, "2024": 50.0}
    assert growth["operating_income"]["cagr_pct"] == 73.21  # (300,000/100,000)^(1/2)-1


def test_calc_ratio_roe_includes_dupont_breakdown(fake_client):
    out = run_tool(fake_client, "calc_financial_ratio",
                    {"company": "테스트전자", "ratio_type": "roe", "bsns_year": 2024})
    year_2024 = next(r for r in out["results"] if r["year"] == "2024")
    assert year_2024["value_pct"] == 12.0  # 당기순이익 240,000 / 자본총계 2,000,000 * 100
    assert year_2024["dupont"] == {"net_margin_pct": 8.0, "asset_turnover_x": 1.0, "leverage_x": 1.5}


def test_calc_ratio_non_roe_has_no_dupont_field(fake_client):
    out = run_tool(fake_client, "calc_financial_ratio",
                    {"company": "테스트전자", "ratio_type": "operating_margin", "bsns_year": 2024})
    assert all("dupont" not in r for r in out["results"])


def test_detect_financial_anomaly_rejects_non_pilot_company(fake_client):
    out = run_tool(fake_client, "detect_financial_anomaly", {"company": "테스트전자", "bsns_year": 2024})
    assert "파일럿 종목이 아닙니다" in out["note"]


@patch("agent.financial.tools.detect_multivariate_anomaly")
def test_detect_financial_anomaly_returns_isolation_forest_result_for_supported_sector(mock_detect):
    mock_detect.return_value = {
        "method": "isolation_forest", "features": ["operating_margin"], "sample_size": 40,
        "score": -0.12, "is_anomaly": True, "note": "이례적인 프로필입니다.",
    }
    out = run_tool(AnomalySectorFakeClient(target_operating_income=100), "detect_financial_anomaly",
                    {"company": "005930", "bsns_year": 2024})
    assert out["sector"] == "IT"
    assert out["is_anomaly"] is True
    assert mock_detect.call_args[0][1:] == ("IT", "005930", 2024)


@patch("agent.financial.tools.detect_multivariate_anomaly", return_value=None)
def test_detect_financial_anomaly_explains_when_sample_insufficient(mock_detect):
    out = run_tool(AnomalySectorFakeClient(target_operating_income=100), "detect_financial_anomaly",
                    {"company": "005930", "bsns_year": 2024})
    assert "샘플이 부족" in out["note"]


class IndicatorFakeClient(FakeFinancialClient):
    """DART 자체 재무지표 조회(get_financial_indicators) 테스트용 - fetch_financial_indicators만
    흉내낸다(실제 HTTP 호출 없음)."""

    def __init__(self, indicators: dict):
        super().__init__()
        self._indicators = indicators

    def fetch_financial_indicators(self, corp_code, bsns_year):
        return self._indicators


def test_get_financial_indicators_returns_data_with_source_from_accounts():
    out = run_tool(
        IndicatorFakeClient({"수익성": {"순이익률": 13.55}, "안정성": {"부채비율": 29.94}}),
        "get_financial_indicators", {"company": "테스트전자", "bsns_year": 2024},
    )
    assert out["indicators"] == {"수익성": {"순이익률": 13.55}, "안정성": {"부채비율": 29.94}}
    assert out["source"]["rcept_no"] == "20250311000001"  # fetch_key_accounts에서 가져온 출처


def test_get_financial_indicators_has_note_when_nothing_available():
    out = run_tool(IndicatorFakeClient({}), "get_financial_indicators",
                    {"company": "테스트전자", "bsns_year": 2024})
    assert "데이터가 없습니다" in out["note"]


# --- 가짜 LLM: 스크립트대로 응답한다 -------------------------------------------
def _tool_use(call_id, name, args):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=args)


def _text(text):
    return SimpleNamespace(type="text", text=text)


class ScriptedLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        # 에이전트가 같은 messages 리스트를 계속 늘리므로, 호출 시점의 복사본을 기록한다
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self._responses.pop(0)


def test_agent_recovers_from_no_data_by_retrying_previous_year(fake_client):
    llm = ScriptedLLM([
        SimpleNamespace(stop_reason="tool_use", content=[_tool_use("t1", "calc_financial_ratio",
            {"company": "테스트전자", "ratio_type": "operating_margin", "bsns_year": 2025})]),
        SimpleNamespace(stop_reason="tool_use", content=[_tool_use("t2", "calc_financial_ratio",
            {"company": "테스트전자", "ratio_type": "operating_margin", "bsns_year": 2024})]),
        SimpleNamespace(stop_reason="end_turn", content=[_text("영업이익률은 10.0%입니다.")]),
    ])
    result = FinancialAgent(llm=llm, dart=fake_client).ask("테스트전자 영업이익률 알려줘")

    assert result.finished and result.turns == 3
    assert [c["ok"] for c in result.tool_calls] == [False, True]
    assert result.sources[0]["rcept_no"] == "20250311000001"
    assert "10.0%" in result.answer
    # 두 번째 요청에는 첫 도구 오류(hint 포함)가 tool_result로 전달되어야 한다
    second_user = llm.requests[1]["messages"][-1]["content"][0]
    assert second_user["is_error"] is True
    assert "2024" in json.loads(second_user["content"])["hint"]


def test_agent_stops_after_max_turns(fake_client):
    looping = SimpleNamespace(stop_reason="tool_use", content=[_tool_use("t", "search_company", {"query": "테스트전자"})])
    llm = ScriptedLLM([looping] * 5)
    result = FinancialAgent(llm=llm, dart=fake_client, max_turns=3).ask("무한 루프")
    assert result.finished is False and result.turns == 3


def test_agent_stops_when_time_budget_exceeded(fake_client):
    llm = ScriptedLLM([SimpleNamespace(stop_reason="end_turn", content=[_text("안 나와야 함")])])
    result = FinancialAgent(llm=llm, dart=fake_client, max_seconds=0).ask("시간 초과 테스트")
    assert result.finished is False and "실행 시간" in result.answer
    assert llm.requests == []  # 시간 예산을 턴 시작 전에 체크하므로 LLM 호출 자체가 없어야 한다
    assert result.messages == []  # 실패한 시도는 history에 남으면 안 된다(CLI 대화형 모드용)


def test_ask_with_history_continues_previous_conversation(fake_client):
    # CLI 대화형 모드가 쓰는 경로: 1번째 ask()의 result.messages를 2번째 ask()의 history로 넘기면
    # LLM 호출에 실제로 이전 질문/답변이 그대로 포함돼야 한다.
    llm = ScriptedLLM([
        SimpleNamespace(stop_reason="end_turn", content=[_text("삼성전자 영업이익은 1조원입니다.")]),
        SimpleNamespace(stop_reason="end_turn", content=[_text("작년보다 늘었습니다.")]),
    ])
    agent = FinancialAgent(llm=llm, dart=fake_client)
    first = agent.ask("삼성전자 영업이익 알려줘")
    assert first.messages[-1] == {"role": "assistant", "content": [_text("삼성전자 영업이익은 1조원입니다.")]}

    second = agent.ask("작년이랑 비교해줘", history=first.messages)
    sent = llm.requests[1]["messages"]
    assert sent[0] == {"role": "user", "content": "삼성전자 영업이익 알려줘"}
    assert sent[-1] == {"role": "user", "content": "작년이랑 비교해줘"}
    assert "작년보다" in second.answer


def test_agent_caps_tool_calls_within_a_single_turn(fake_client):
    # 같은 도구를 한 턴에 5번 중복 호출 (한도 2) - 로컬 모델이 보였던 중복 호출 패턴 재현
    flood = SimpleNamespace(stop_reason="tool_use", content=[
        _tool_use(f"t{i}", "search_company", {"query": "테스트전자"}) for i in range(5)
    ])
    llm = ScriptedLLM([flood, SimpleNamespace(stop_reason="end_turn", content=[_text("완료")])])
    result = FinancialAgent(llm=llm, dart=fake_client, max_tool_calls_per_turn=2).ask("중복 호출 테스트")

    assert [c["ok"] for c in result.tool_calls] == [True, True, False, False, False]
    second_request_tool_results = llm.requests[1]["messages"][-1]["content"]
    assert sum(r["is_error"] for r in second_request_tool_results) == 3
    assert "한도" in json.loads(second_request_tool_results[-1]["content"])["error"]


def test_ask_logs_one_structured_summary_line(fake_client, caplog):
    llm = ScriptedLLM([SimpleNamespace(stop_reason="end_turn", content=[_text("답변")])])
    with caplog.at_level(logging.INFO, logger="agent.finance_agent"):
        FinancialAgent(llm=llm, dart=fake_client).ask("로그 테스트 질문")

    records = [r for r in caplog.records if r.name == "agent.finance_agent"]
    assert len(records) == 1
    payload = json.loads(records[0].message)
    assert payload["event"] == "agent_ask"
    assert payload["question"] == "로그 테스트 질문"
    assert payload["finished"] is True
    assert payload["turns"] == 1
    assert "elapsed_s" in payload


def test_ask_strips_leaked_thinking_tag_from_answer(fake_client):
    # Nova가 answer 텍스트 안에 <thinking>...</thinking>를 그대로 섞어 내놓는 경우가 있다 -
    # 사용자에게 디버그성 텍스트가 노출되지 않도록 걸러내야 한다
    llm = ScriptedLLM([SimpleNamespace(stop_reason="end_turn", content=[
        _text("<thinking>내부 추론 내용</thinking>\n\n실제 답변입니다.")
    ])])
    result = FinancialAgent(llm=llm, dart=fake_client).ask("질문")
    assert result.answer == "실제 답변입니다."
