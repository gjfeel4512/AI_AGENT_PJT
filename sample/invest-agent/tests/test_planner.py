"""KIS 종합 계획 생성·검증. 다른 담당은 현재 실행 스키마에서 제외한다."""
import sys
from pathlib import Path
from types import SimpleNamespace
from datetime import date

import pytest
from pydantic import ValidationError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ontology import load
from planner import Plan, split_question, validate_plan

ROOT=Path(__file__).resolve().parents[1]


def market(id='a', **overrides):
    item=dict(id=id,question='삼성전자 최근 한 달 외국인 순매수',agent='market',entity='삼성전자',
        target='stock',provides='investor_flow',investor_type='foreign',measure='net_buy',
        period=dict(text='최근 한 달',kind='range',start='2026-09-19',end='2026-10-19'))
    item.update(overrides)
    return item


def test_split_preserves_distinct_kis_tasks():
    captured={}
    def create(**kw):
        captured.update(kw)
        return SimpleNamespace(content=[SimpleNamespace(type='tool_use',name='submit_plan',
            input={'tasks':[market(),market('b',entity='SK하이닉스')]})])
    plan=split_question('두 종목 수급',load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=create)),
                        'fake',date(2026,10,19))
    assert '2026-10-19' in captured['system']
    assert [t.entity for t in plan.tasks]==['삼성전자','SK하이닉스']
    assert all(t.period.start.isoformat()=='2026-09-19' for t in plan.tasks)


@pytest.mark.parametrize('item',[market(entity='미등록기업'),market(provides='없는정보'),
    market(provides='price'),market(period={'text':'없음','kind':'unspecified'})])
def test_invalid_task_blocked(item):
    with pytest.raises(ValueError):
        validate_plan(Plan.model_validate({'tasks':[item]}),load(ROOT))


def test_reversed_dates_blocked():
    with pytest.raises(ValidationError):
        Plan.model_validate({'tasks':[market(period={'text':'역전','kind':'range',
            'start':'2026-10-19','end':'2026-09-19'})]})


def test_dependency_cycle_blocked():
    with pytest.raises(ValueError,match='순환'):
        validate_plan(Plan.model_validate({'tasks':[market(depends_on=['b']),market('b',depends_on=['a'])]}),load(ROOT))


@pytest.mark.parametrize('agent',['financial','report'])
def test_unconnected_agents_are_not_executable(agent):
    with pytest.raises(ValidationError):
        Plan.model_validate({'tasks':[market(agent=agent)]})
