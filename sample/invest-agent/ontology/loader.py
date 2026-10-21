"""knowledge/ 의 YAML 과 master/ 의 CSV 를 읽어 하나의 Ontology 객체로 묶는다.

- 파일을 읽기만 하고 판단은 하지 않는다 (판단은 index.py / engine/)
- 파일 내용으로 버전 해시를 만들어, 평가 결과가 어떤 온톨로지 버전에서 나왔는지 기록한다
"""
from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Ontology:
    root: Path
    vocabulary: dict
    aliases: dict            # 고객 용어 -> {축: 값}
    capabilities: dict       # api_id -> 명세
    contracts: dict          # 계약 이름 -> 명세
    rules: dict              # 'plan' | 'result' | 'combination' -> [규칙]
    metrics: dict            # 재무 지표 사전 (metrics.yaml)
    reports: dict            # 보고서 id -> 구성 명세 (reports/*.yaml)
    stocks: list[dict]       # master/stocks.csv 행
    version: str = ""
    files: list[str] = field(default_factory=list)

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


def _read_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load(root: str | Path = ".") -> Ontology:
    root = Path(root)
    kn = root / "knowledge"
    paths = {
        "vocabulary": kn / "vocabulary.yaml",
        "aliases": kn / "aliases.yaml",
        "capabilities": kn / "capabilities.yaml",
        "contracts": kn / "data_contracts.yaml",
        "metrics": kn / "metrics.yaml",
        "plan": kn / "rules" / "plan_rules.yaml",
        "result": kn / "rules" / "result_rules.yaml",
        "combination": kn / "rules" / "combination_rules.yaml",
    }
    raw = {k: _read_yaml(p) for k, p in paths.items()}
    report_paths = sorted((kn / "reports").glob("*.yaml"))
    reports = {}
    for rp in report_paths:
        r = _read_yaml(rp)
        reports[r["id"]] = r

    stocks_path = root / "master" / "stocks.csv"
    with stocks_path.open(encoding="utf-8") as f:
        stocks = list(csv.DictReader(f))

    # 모든 파일 내용을 합쳐 짧은 해시를 버전으로 쓴다
    h = hashlib.sha256()
    files = sorted([*paths.values(), *report_paths, stocks_path])
    for p in files:
        h.update(p.read_bytes())

    return Ontology(
        root=root,
        vocabulary=raw["vocabulary"],
        aliases=raw["aliases"].get("terms", {}),
        capabilities=raw["capabilities"].get("apis", {}),
        contracts=raw["contracts"].get("contracts", {}),
        rules={k: raw[k].get("rules", []) for k in ("plan", "result", "combination")},
        metrics=raw["metrics"],
        reports=reports,
        stocks=stocks,
        version=h.hexdigest()[:12],
        files=[str(p.relative_to(root)) for p in files],
    )
