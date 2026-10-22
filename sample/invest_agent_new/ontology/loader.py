"""knowledge/ 의 YAML 과 master/ 의 CSV 를 읽어 하나의 Ontology 객체로 묶는다.

- 파일을 읽기만 하고 판단은 하지 않는다 (계획 생성·검사는 planner.py)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# VS Code에서 이 파일만 직접 디버깅해도 상위 폴더의 공통 모듈을 찾도록 한다.
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml
from execution_trace import traced
from master.lookup import read_master_files


@dataclass
class Ontology:
    root: Path
    vocabulary: dict
    aliases: dict            # 고객 용어 -> {축: 값}
    capabilities: dict       # api_id -> 명세
    contracts: dict          # 계약 이름 -> 명세
    rules: dict              # 'plan' | 'result' | 'combination' -> [규칙]
    stocks: list[dict]       # master/stocks.csv에서 읽은 이름·코드
    sectors: list[dict] = field(default_factory=list)
    calendar: dict = field(default_factory=dict)
    quote_policy: dict = field(default_factory=dict)
    quote_inventory: list[dict] = field(default_factory=list)
    api_sources: dict = field(default_factory=dict)
    history_policy: dict = field(default_factory=dict)

    # 자주 쓰는 조회 도우미
    @property
    def axes(self) -> dict:
        return self.vocabulary["axes"]

    @property
    def markets(self) -> dict:
        return self.vocabulary.get("markets", {})

    @property
    def agents(self) -> dict:
        return self.vocabulary.get("agents", {})


@traced("ontology/loader.py · _read_yaml")
def _read_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@traced("ontology/loader.py · load")
def load(root: str | Path = ".") -> Ontology:
    root = Path(root)
    kn = root / "knowledge"
    paths = {
        "vocabulary": kn / "vocabulary.yaml",
        "aliases": kn / "aliases.yaml",
        "capabilities": kn / "capabilities.yaml",
        "contracts": kn / "data_contracts.yaml",
        "plan": kn / "rules" / "plan_rules.yaml",
        "result": kn / "rules" / "result_rules.yaml",
        "combination": kn / "rules" / "combination_rules.yaml",
    }
    raw = {k: _read_yaml(p) for k, p in paths.items()}
    quote_policy = _read_yaml(kn / 'quote_policy.yaml')
    quote_apis = _read_yaml(kn / 'quote_apis.yaml').get('apis', {})
    history_apis = _read_yaml(kn / 'history_apis.yaml').get('apis', {})
    history_policy = _read_yaml(kn / 'history_policy.yaml')
    raw['capabilities'].setdefault('apis', {}).update(quote_apis)
    raw['capabilities']['apis'].update(history_apis)
    # [ontology] 첨부 표의 세부 분류도 기존 관계 검색 태그에 연결한다.
    for axis, values in quote_policy['axes'].items():
        raw['vocabulary']['axes'][axis] = {'desc': axis, 'values': {key: {'label': label} for key,label in values.items()}}
    raw['vocabulary']['axes']['provides']['values'].update({
        'orderbook': {'label':'호가'}, 'expected_price': {'label':'예상체결가'}, 'member_flow': {'label':'회원사 매매동향'},
        'nav': {'label':'NAV'}, 'components': {'label':'구성종목'}})
    raw['vocabulary']['axes']['provides']['values'].update({
        'program_flow': {'label':'프로그램매매'}, 'foreign_broker_flow': {'label':'외국계 회원사'},
        'credit_balance': {'label':'신용잔고'}})
    for axis,values in {'price_kind': {'program':'프로그램매매','foreign_broker':'외국계 회원사','credit':'신용잔고'},
                        'series': {'hour':'시간봉'}}.items():
        raw['vocabulary']['axes'][axis]['values'].update({key:{'label':value} for key,value in values.items()})
    raw['contracts']['contracts']['history_rows'] = {'fields': {'date':{'type':'string'},'time':{'type':'string'},'values':{'type':'object'}}}
    stocks, sectors, calendar = read_master_files(root)

    return Ontology(
        root=root,
        vocabulary=raw["vocabulary"],
        aliases=raw["aliases"].get("terms", {}),
        capabilities=raw["capabilities"].get("apis", {}),
        contracts=raw["contracts"].get("contracts", {}),
        rules={k: raw[k].get("rules", []) for k in ("plan", "result", "combination")},
        stocks=stocks, sectors=sectors, calendar=calendar, quote_policy=quote_policy,
        quote_inventory=_read_yaml(kn / "quote_inventory.yaml").get("entries", []),
        history_policy=history_policy,
        api_sources={key: "knowledge/history_apis.yaml" if key in history_apis else "knowledge/quote_apis.yaml" if key in quote_apis else "knowledge/capabilities.yaml"
                     for key in raw["capabilities"]["apis"]},
    )
if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    load(Path(root))
