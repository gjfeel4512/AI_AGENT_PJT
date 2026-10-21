"""별칭 · 태그 검색 인덱스.

Agent 노드들이 온톨로지를 "빠르게 찾아 쓰는" 창구다.
  - match_terms()   : 질문 속 고객 용어 -> (축: 값)          1단계 질문 분해 보조
  - find_stock()    : 종목명 · 별칭 -> 종목코드 / DART 코드    3단계 파라미터 찾기
  - agents_for()    : 분해 결과(intent) -> 실행할 Agent          Supervisor (멀티 Agent)
  - candidates()    : 분해 결과(intent) -> 태그가 맞는 API     2단계 API 찾기 (Agent 별)
  - match_metrics() : 질문 속 재무 지표명 -> metrics.yaml 지표    2단계 지표 찾기 (재무 Agent)

실제 Agent 에서는 LLM 이 vocabulary 를 보고 질문을 분해하고,
이 인덱스는 그 결과를 확인하거나 후보를 좁히는 데 쓴다.
"""
from __future__ import annotations

import re
from collections import defaultdict

from .loader import Ontology

REQUIRED_AXES = ("target", "provides")   # 이 두 축은 반드시 일치해야 후보가 된다


class OntologyIndex:
    def __init__(self, onto: Ontology):
        self.onto = onto
        # 긴 용어부터 맞춰야 "외국인" 이 "외인" 보다 먼저 잡힌다
        self._terms = sorted(onto.aliases.items(), key=lambda kv: -len(kv[0]))
        self._metric_terms = sorted(
            [(a, mid) for mid, m in onto.metrics.get("metrics", {}).items() for a in m.get("aliases", [])],
            key=lambda x: -len(x[0]))
        self._stocks: dict[str, dict] = {}
        for row in onto.stocks:
            for name in [row["name"], *filter(None, row.get("aliases", "").split("|"))]:
                self._stocks[name.lower()] = row

    # ---- 1단계 보조: 고객 용어 -> 분류값 ----
    def match_terms(self, question: str) -> tuple[dict, list[str]]:
        q = question
        slots: dict[str, list] = defaultdict(list)
        hits: list[str] = []
        for term, mapping in self._terms:
            if term in q:
                hits.append(term)
                q = q.replace(term, " ")          # 같은 글자를 두 번 쓰지 않도록 소거
                for axis, value in mapping.items():
                    if value not in slots[axis]:
                        slots[axis].append(value)
        # 질문에 없으면 vocabulary 의 기본값을 채운다
        for axis, spec in self.onto.axes.items():
            if axis not in slots and "default" in spec:
                slots[axis] = [spec["default"]]
        return dict(slots), hits

    # ---- 3단계: 종목 마스터 ----
    def find_stock(self, question: str) -> dict | None:
        ql = question.lower()
        for name in sorted(self._stocks, key=len, reverse=True):
            if name in ql:
                return self._stocks[name]
        return None

    def find_stocks(self, question: str) -> list[dict]:
        """비교 질문처럼 종목이 여러 개일 때 (예: 삼성전자와 SK하이닉스)"""
        q, found = question.lower(), []
        for name in sorted(self._stocks, key=len, reverse=True):
            if name in q:
                q = q.replace(name, " ")
                row = self._stocks[name]
                if row not in found:
                    found.append(row)
        return found

    # ---- 2단계: 태그로 API 후보 좁히기 ----
    def candidates(self, intent: dict, agent: str | None = None) -> list[tuple[str, int, list[str]]]:
        """반환: [(api_id, 일치한 축 수, 불일치 사유)] 일치가 많은 순. agent 를 주면 그 Agent 도구만"""
        result = []
        for api_id, api in self.onto.capabilities.items():
            if agent and api.get("agent") != agent:
                continue
            tags = api.get("tags", {})
            matched, misses = 0, []
            for axis, values in intent.items():
                if axis not in tags:                 # API 가 이 축을 다루지 않으면 판단 보류
                    continue
                if any(v in tags[axis] for v in values):
                    matched += 1
                else:
                    misses.append(f"{axis}={values} (API: {tags[axis]})")
            required_ok = all(any(v in tags.get(a, []) for v in intent.get(a, [])) for a in REQUIRED_AXES)
            if required_ok and not misses:
                result.append((api_id, matched, misses))
        return sorted(result, key=lambda x: -x[1])

    # ---- Supervisor: 실행할 Agent 고르기 ----
    def agents_for(self, intent: dict) -> dict:
        """반환: {"parallel": [먼저 동시에 실행할 Agent], "then": [그 결과를 받아 실행할 Agent]}"""
        chosen = {self.onto.capabilities[a].get("agent") for a, _, _ in self.candidates(intent)}
        # needs 가 있는 Agent(보고서)는 뒤로 미루고, 필요한 Agent 를 앞에 추가
        then = [a for a in chosen if self.onto.agents[a].get("needs")]
        first = {a for a in chosen if a not in then}
        for a in then:
            first.update(self.onto.agents[a]["needs"])
        order = list(self.onto.agents)
        return {"parallel": sorted(first, key=order.index), "then": sorted(then, key=order.index)}

    # ---- 재무 Agent: 지표 찾기 ----
    def match_metrics(self, question: str) -> list[str]:
        q, found = question, []
        for alias, mid in self._metric_terms:
            if alias in q:
                q = q.replace(alias, " ")
                if mid not in found:
                    found.append(mid)
        return found

    def expand_metrics(self, metric_ids: list[str]) -> list[str]:
        """파생 지표(formula)를 계정 ID 가 있는 기본 지표로 풀어 SQL 에 넣을 목록을 만든다"""
        mets, base = self.onto.metrics["metrics"], []
        for mid in metric_ids:
            if mets[mid].get("formula"):
                base += [t for t in re.findall(r"[a-z_]+", mets[mid]["formula"])]
            else:
                base.append(mid)
        return list(dict.fromkeys(base))
