"""Agent 역할, skill 목차, 상세 reference를 단계적으로 읽는 프로젝트 전용 harness.

Markdown은 모델 지침, 도구 허용 범위와 실행 제한은 Python이 담당한다.
API 입력의 원본은 knowledge YAML이며 Markdown에 복제하지 않는다.
"""
from pathlib import Path
import re
import yaml

from execution_trace import traced

ROOT = Path(__file__).resolve().parent


def read_agent(name):
    if name not in {'supervisor', 'kis'}:
        raise ValueError('등록되지 않은 Agent')
    return (ROOT / 'agents' / f'{name}.md').read_text(encoding='utf-8')


def skill_index():
    """최초 프롬프트에는 상세 본문 대신 name/description 목차만 넣는다."""
    entries = []
    for path in sorted((ROOT / 'skills').glob('*/SKILL.md')):
        metadata = yaml.safe_load(path.read_text(encoding='utf-8').split('---', 2)[1])
        entries.append({'name': path.parent.name, 'description': metadata['description']})
    return entries


def skill_path(name):
    if name not in {s['name'] for s in skill_index()}:
        raise ValueError('등록되지 않은 skill')
    return ROOT / 'skills' / name / 'SKILL.md'


@traced('harness.py · read_skill')
def read_skill(name):
    return skill_path(name).read_text(encoding='utf-8')


@traced('harness.py · read_reference')
def read_reference(skill, path):
    entry = skill_path(skill)
    # SKILL.md에 직접 연결된 reference만 허용한다. 임의 로컬 파일은 읽지 않는다.
    links = re.findall(r'\]\((references/[^)]+\.md)\)', entry.read_text(encoding='utf-8'))
    root = entry.parent.resolve()
    target = (root / path).resolve()
    if path not in links or not target.is_relative_to(root):
        raise ValueError('이 skill에 등록되지 않은 reference')
    return target.read_text(encoding='utf-8')


@traced('harness.py · read_api_spec')
def read_api_spec(onto, api_id):
    # [ontology] 상세 입력과 표준 출력은 기존 YAML이 단일 원본이다.
    api = onto.capabilities.get(api_id)
    if not api or api.get('agent') != 'market':
        raise ValueError('등록되지 않은 KIS API')
    return {'api_id': api_id, 'api': api, 'contract': onto.contracts[api['output']],
            'markets': onto.markets, 'stocks': onto.stocks}
