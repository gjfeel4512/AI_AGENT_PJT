"""knowledge/ 의 YAML 과 master/ 의 CSV 를 읽어 하나의 Ontology 객체로 묶는다.

- 파일을 읽기만 하고 판단은 하지 않는다 (계획 생성·검사는 planner.py)
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

# VS Code에서 이 파일만 직접 디버깅해도 상위 폴더의 공통 모듈을 찾도록 한다.
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml
from execution_trace import traced


@dataclass
class Ontology:
    root: Path
    vocabulary: dict
    aliases: dict            # 고객 용어 -> {축: 값}
    capabilities: dict       # api_id -> 명세
    contracts: dict          # 계약 이름 -> 명세
    rules: dict              # 'plan' | 'result' | 'combination' -> [규칙]
    stocks: list[dict]       # master/stocks.csv 행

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
    stocks_path = root / "master" / "stocks.csv"
    with stocks_path.open(encoding="utf-8") as f:
        stocks = list(csv.DictReader(f))

    return Ontology(
        root=root,
        vocabulary=raw["vocabulary"],
        aliases=raw["aliases"].get("terms", {}),
        capabilities=raw["capabilities"].get("apis", {}),
        contracts=raw["contracts"].get("contracts", {}),
        rules={k: raw[k].get("rules", []) for k in ("plan", "result", "combination")},
        stocks=stocks,
    )
if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    load(Path(root))
