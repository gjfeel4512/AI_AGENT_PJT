"""온톨로지 파일 간 참조 무결성 검사.

YAML 은 사람이 손으로 고치므로 오타 하나로 Agent 판단이 조용히 틀어질 수 있다.
배포 전(CI)과 서버 기동 시에 이 검사를 돌려, 틀린 참조가 있으면 막는다.

  ERROR : 실행하면 틀린 결과가 나오는 문제 (배포 차단)
  WARN  : 아직 채우지 않은 값(TODO) 등 확인이 필요한 항목
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .loader import Ontology

# on_failure 에 쓸 수 있는 값 = LangGraph 조건부 분기 이름
ALLOWED_ACTIONS = {
    "refuse", "ask_user", "replan", "requery", "requery_prev_business_day",
    "requery_or_mark_not_comparable", "warn_user",
}


@dataclass
class Issue:
    level: str   # ERROR | WARN
    where: str
    msg: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.where}: {self.msg}"


def _check_axis_value(onto: Ontology, axis: str, value, where: str, out: list[Issue]):
    if axis == "market":                       # 시장은 vocabulary.markets 의 키
        if value not in onto.markets:
            out.append(Issue("ERROR", where, f"market '{value}' 가 vocabulary.markets 에 없음"))
        return
    if axis not in onto.axes:
        out.append(Issue("ERROR", where, f"축 '{axis}' 가 vocabulary.axes 에 없음"))
        return
    for v in value if isinstance(value, list) else [value]:
        if v not in onto.axes[axis]["values"]:
            out.append(Issue("ERROR", where, f"'{axis}: {v}' 는 허용 값이 아님"))


def validate(onto: Ontology) -> list[Issue]:
    out: list[Issue] = []

    # 1) aliases -> vocabulary
    for term, slots in onto.aliases.items():
        for axis, value in slots.items():
            _check_axis_value(onto, axis, value, f"aliases.{term}", out)

    # 2) capabilities -> vocabulary / markets / master / contracts
    stock_cols = set(onto.stocks[0].keys()) if onto.stocks else set()
    for api_id, api in onto.capabilities.items():
        where = f"capabilities.{api_id}"
        if api.get("agent") not in onto.agents:      # 멀티 Agent: 담당 Agent 가 정의돼 있어야 함
            out.append(Issue("ERROR", where, f"agent '{api.get('agent')}' 가 vocabulary.agents 에 없음"))
        for axis, values in api.get("tags", {}).items():
            _check_axis_value(onto, axis, values, f"{where}.tags", out)
        for p, spec in api.get("inputs", {}).items():
            src = spec.get("from", "")
            m = re.fullmatch(r"markets\.\{market\}\.codes\.(\w+)", src)
            if m:
                key = m.group(1)
                for mk, mv in onto.markets.items():
                    code = mv.get("codes", {}).get(key)
                    if code is None:
                        out.append(Issue("ERROR", f"{where}.inputs.{p}", f"markets.{mk}.codes.{key} 없음"))
                    elif str(code).upper() == "TODO":
                        out.append(Issue("WARN", f"{where}.inputs.{p}", f"markets.{mk}.codes.{key} 가 TODO"))
            elif src.startswith("master."):
                col = src.split(".", 1)[1]
                if col not in stock_cols:
                    out.append(Issue("ERROR", f"{where}.inputs.{p}", f"master 에 '{col}' 컬럼 없음"))
            elif "same_as" in spec and spec["same_as"] not in api["inputs"]:
                out.append(Issue("ERROR", f"{where}.inputs.{p}", f"same_as '{spec['same_as']}' 없음"))
        if api.get("output") not in onto.contracts:
            out.append(Issue("ERROR", where, f"output '{api.get('output')}' 가 data_contracts 에 없음"))

    # 2-1) Agent 의존 관계 (needs)
    for ag, spec in onto.agents.items():
        for need in spec.get("needs", []):
            if need not in onto.agents:
                out.append(Issue("ERROR", f"vocabulary.agents.{ag}", f"needs '{need}' 가 없는 Agent"))

    # 2-2) metrics: 계정 ID 또는 계산식 중 하나는 있어야 하고, 계산식의 지표는 존재해야 함
    mets = onto.metrics.get("metrics", {})
    for mid, m in mets.items():
        if not m.get("account_ids") and not m.get("formula"):
            out.append(Issue("ERROR", f"metrics.{mid}", "account_ids 와 formula 가 모두 없음"))
        for tok in re.findall(r"[a-z_]+", m.get("formula", "")):
            if tok not in mets:
                out.append(Issue("ERROR", f"metrics.{mid}.formula", f"'{tok}' 지표가 없음"))

    # 2-3) reports: 필요한 API · 지표가 실제로 있어야 함
    for rid, r in onto.reports.items():
        for ag, need in r.get("needs", {}).items():
            if ag not in onto.agents:
                out.append(Issue("ERROR", f"reports.{rid}", f"needs 의 Agent '{ag}' 없음"))
            for a in need.get("apis", []):
                if a not in onto.capabilities:
                    out.append(Issue("ERROR", f"reports.{rid}", f"API '{a}' 가 capabilities 에 없음"))
            for mid in need.get("metrics", []):
                if mid not in mets:
                    out.append(Issue("ERROR", f"reports.{rid}", f"지표 '{mid}' 가 metrics 에 없음"))

    # 3) data_contracts.mapping -> capabilities, TODO 표시
    for cname, c in onto.contracts.items():
        for api_id, mapping in c.get("mapping", {}).items():
            if api_id not in onto.capabilities:
                out.append(Issue("ERROR", f"data_contracts.{cname}", f"mapping 의 '{api_id}' 가 capabilities 에 없음"))
            for k, v in mapping.items():
                if k not in c["fields"]:
                    out.append(Issue("ERROR", f"data_contracts.{cname}.mapping.{api_id}", f"표준 필드 '{k}' 없음"))
                if "TODO" in str(v):
                    out.append(Issue("WARN", f"data_contracts.{cname}.mapping.{api_id}.{k}", "응답 필드명 미확정 (TODO)"))

    # 4) rules -> 허용된 실패 행동 / 계약
    for kind, rules in onto.rules.items():
        for r in rules:
            where = f"rules.{kind}.{r.get('id')}"
            if r.get("on_failure") not in ALLOWED_ACTIONS:
                out.append(Issue("ERROR", where, f"on_failure '{r.get('on_failure')}' 는 정의되지 않은 분기"))
            for axis, value in (r.get("when") or {}).items():
                _check_axis_value(onto, axis, value, where, out)
            if "applies_to" in r:
                c = onto.contracts.get(r["applies_to"])
                if c is None:
                    out.append(Issue("ERROR", where, f"applies_to '{r['applies_to']}' 계약 없음"))
                else:
                    for f in r.get("require_same", []):
                        if f not in c["fields"]:
                            out.append(Issue("ERROR", where, f"require_same '{f}' 가 {r['applies_to']} 필드에 없음"))
    return out
