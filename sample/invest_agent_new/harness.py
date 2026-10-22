"""Agent 역할, skill 목차, 상세 reference를 단계적으로 읽는 프로젝트 전용 harness.

Markdown은 모델 지침, 도구 허용 범위와 실행 제한은 Python이 담당한다.
API 입력의 원본은 knowledge YAML이며 Markdown에 복제하지 않는다.
"""
from pathlib import Path
import re
import yaml

from execution_trace import traced
from master.lookup import MasterIndex

ROOT = Path(__file__).resolve().parent


@traced('harness.py · read_agent')
def read_agent(name):
    if name not in {'supervisor', 'api', 'answer'}:
        raise ValueError('등록되지 않은 Agent')
    return (ROOT / 'agents' / f'{name}.md').read_text(encoding='utf-8')


@traced('harness.py · skill_index')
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


@traced('harness.py · lookup_master')
def lookup_master(onto, name, kind):
    """CSV에서 읽은 이름·코드 후보만 반환한다. 애매한 후보를 자동 확정하지 않는다."""
    return MasterIndex(onto.stocks, onto.sectors).search(name, kind)


@traced('harness.py · reference_index')
def reference_index():
    """상세 본문 없이 업무 목차와 허용 reference 링크만 공개한다."""
    result=[]
    for entry in skill_index():
        path=skill_path(entry['name'])
        links=re.findall(r'\[([^\]]+)\]\((references/[^)]+\.md)\)',path.read_text(encoding='utf-8'))
        result.append({**entry,'references':[{'title':title,'path':target} for title,target in links]})
    return result
