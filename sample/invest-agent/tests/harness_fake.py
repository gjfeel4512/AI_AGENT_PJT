"""문서 도구를 차례로 호출하는 가짜 모델. 외부 API/LLM은 호출하지 않는다."""
import json
from types import SimpleNamespace


def with_reads(final):
    def create(**kw):
        if kw['tools'][0]['name'] == 'submit_plan':
            return final(**kw)
        task = json.loads(kw['messages'][0]['content'])['task']
        price = task['provides'] == 'price'
        skill = 'kis-price' if price else 'kis-investor-flow'
        api = 'kis.inquire_price' if price else 'kis.investor_by_stock_daily'
        step = (len(kw['messages']) - 1) // 2
        intent = {'target': [task['target']], 'provides': [task['provides']],
                  'action': ['inquire'], 'time': ['period' if task['period']['kind']=='range' else 'realtime']}
        for key in ('investor_type', 'measure'):
            if task.get(key): intent[key] = [task[key]]
        reads = [('search_relations', {'intent': intent}), ('read_skill', {'name': skill}),
                 ('read_reference', {'skill': skill, 'path': 'references/price.md' if price else 'references/flow.md'}),
                 ('read_api_spec', {'api_id': api})]
        if step < len(reads):
            name, args = reads[step]
            return SimpleNamespace(content=[SimpleNamespace(type='tool_use', id=f'read-{step}', name=name, input=args)])
        return final(**kw)
    return create
