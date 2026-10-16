"""멀티 Agent 구조에서 온톨로지가 질문을 Agent · API · SQL 로 이어 주는 과정을 보여 주는 데모.

LLM 없이 index 의 규칙 매칭만 사용한다. 실제 Agent 에서는
  질문 분해 = LLM + vocabulary/aliases,  Agent 선택 = Supervisor 노드,
  각 Agent 안의 API · 지표 찾기 = 서브그래프 노드 가 같은 파일을 읽는다.

실행:  python demo.py
"""
from datetime import date

from ontology import OntologyIndex, load, validate

QUESTIONS = [
    "삼성전자의 주가를 알려줘",                          # 시세 Agent 단독
    "삼성전자와 SK하이닉스 작년 영업이익률 비교해줘",      # 재무 Agent 단독
    "최근 삼성전자 외국인 순매수와 부채비율 알려줘",        # 시세 + 재무 병렬
    "삼성전자 주가 전망 리포트 만들어줘",                 # 시세 + 재무 병렬 후 보고서
    "SK하이닉스 사줘",                                   # 주문 차단
]


def check_plan(onto, intent):
    """plan_rules.yaml 중 단순 판정 (실제는 engine/rule_engine.py)"""
    for r in onto.rules["plan"]:
        when = r.get("when") or {}
        if not all(v in intent.get(k, []) for k, v in when.items()):
            continue
        req = r["require"][0]
        if req == "never":
            return r
        if isinstance(req, dict) and "has_slot" in req and not intent.get(req["has_slot"]):
            return r
    return None


def fill_kis_params(onto, api, intent):
    params = {}
    market = (intent.get("market") or [None])[0]
    for p, spec in api["inputs"].items():
        if "const" in spec:
            params[p] = spec["const"]
        elif "same_as" in spec:
            params[p] = params.get(spec["same_as"])
        elif spec.get("from", "").startswith("markets."):
            params[p] = onto.markets[market]["codes"][spec["from"].split(".")[-1]] if market else None
        elif spec.get("from", "").startswith("master."):
            params[p] = (intent.get(spec["from"].split(".")[1]) or [None])[0]
        elif spec.get("from") == "date":
            params[p] = date.today().strftime("%Y%m%d")
    return params


# ---------------- 각 Agent (실제로는 서브그래프) ----------------
def run_market(onto, idx, intent, report=None):
    apis = report["needs"]["market"]["apis"] if report else [c[0] for c in idx.candidates(intent, agent="market")[:1]]
    for api_id in apis:
        api = onto.capabilities[api_id]
        print(f"     - {api['name']}  tr_id={api['tr_id']}  {fill_kis_params(onto, api, intent)}")


def run_financial(onto, idx, q, stocks, report=None):
    m = onto.metrics
    metric_ids = report["needs"]["financial"]["metrics"] if report else idx.match_metrics(q)
    base = idx.expand_metrics(metric_ids)
    account_ids = [a for b in base for a in m["metrics"][b]["account_ids"]]
    values = {
        "corp_codes": tuple(s["corp_code"] for s in stocks),
        "bsns_year": str(date.today().year - 1),
        "reprt_code": "11011",
        "fs_div": m["defaults"]["fs_div"],
        "account_ids": tuple(account_ids),
    }
    print(f"     - 지표: {[m['metrics'][x]['label'] for x in metric_ids]}  -> 기본 지표 {base}")
    sql = m["sql_template"]
    for k, v in values.items():
        sql = sql.replace(f":{k}", "(" + ", ".join(f"'{x}'" for x in v) + ")" if isinstance(v, tuple) else f"'{v}'")
    print("     - SQL:", " ".join(sql.split()))
    for x in metric_ids:
        if m["metrics"][x].get("formula"):
            print(f"     - 계산(Python): {m['metrics'][x]['label']} = {m['metrics'][x]['formula']}")


def run_report(onto, report, stocks):
    q = report["web_query"].format(stock_name=stocks[0]["name"] if stocks else "")
    print(f"     - 보고서 '{report['label']}'  섹션: {[s['title'] for s in report['sections']]}")
    print(f"     - 웹 검색: \"{q}\"  (시세 · 재무 결과를 State 에서 받아 작성)")


def main():
    onto = load(".")
    print(f"온톨로지 버전 {onto.version}  ({len(onto.files)}개 파일)\n")
    print("== 참조 무결성 검사 (validator) ==")
    issues = validate(onto)
    errors = [i for i in issues if i.level == "ERROR"]
    for i in errors:
        print(" ", i)
    print(f"  -> ERROR {len(errors)}건, WARN {len(issues) - len(errors)}건 (TODO 코드값)\n")

    idx = OntologyIndex(onto)
    for q in QUESTIONS:
        print("=" * 76)
        print("질문:", q)
        intent, hits = idx.match_terms(q)
        stocks = idx.find_stocks(q)
        if stocks:
            intent.setdefault("target", [])
            if "stock" not in intent["target"]:
                intent["target"].append("stock")
            intent["stock_code"] = [s["stock_code"] for s in stocks]
        print("  1 질문 분해 :", hits, "| 종목:", [s["name"] for s in stocks] or "-")

        bad = check_plan(onto, intent)
        if bad:
            print(f"  ! 계획 규칙 '{bad['id']}' -> {bad['on_failure']}: {bad.get('message', '')}")
            continue

        plan = idx.agents_for(intent)
        label = lambda xs: " + ".join(onto.agents[a]["label"] for a in xs)
        mode = "단독" if len(plan["parallel"]) == 1 and not plan["then"] else "병렬"
        print(f"  2 Supervisor: [{mode}] {label(plan['parallel'])}" + (f"  ->  {label(plan['then'])}" if plan["then"] else ""))

        report = None
        if "report" in plan["then"]:
            report = next(r for r in onto.reports.values() if r["trigger"]["provides"] in intent.get("provides", []))
        for ag in plan["parallel"]:
            print(f"  3 [{onto.agents[ag]['label']}]")
            if ag == "market":
                run_market(onto, idx, intent, report)
            elif ag == "financial":
                run_financial(onto, idx, q, stocks, report)
        if plan["parallel"] and len(plan["parallel"]) > 1:
            print("  4 combine   : combination_rules 로 같은 기간 · 기준 확인 후 결합")
        for ag in plan["then"]:
            print(f"  5 [{onto.agents[ag]['label']}]")
            run_report(onto, report, stocks)


if __name__ == "__main__":
    main()
