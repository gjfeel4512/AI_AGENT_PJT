"""기존 ontology로 구성하는 메모리 관계 그래프. DB·임베딩·LLM 추출 불필요.

YAML을 원본으로 사용하고 노드와 관계를 실행 시 구성한다.
자연어의 기업·기간 연결은 planner가 하고 이 모듈은 명시된 조건의 관계를 검색한다.
"""
from collections import defaultdict
from execution_trace import traced


class RelationGraph:
    def __init__(self, onto):
        self.onto = onto
        self.edges = []
        self.outgoing = defaultdict(list)
        self.incoming = defaultdict(list)
        for api_id, api in onto.capabilities.items():
            node = f'api:{api_id}'
            origin = onto.api_sources.get(api_id, 'knowledge/capabilities.yaml')
            for axis, values in api.get('tags', {}).items():
                for value in values:
                    self.add(node, 'supports', f'concept:{axis}:{value}', origin)
            self.add(node, 'handled_by', f"agent:{api['agent']}", origin)
            self.add(node, 'returns', f"contract:{api['output']}", origin)
            for name, spec in api.get('inputs', {}).items():
                param = f'input:{api_id}:{name}'
                self.add(node, 'has_input', param, origin)
                source = spec.get('from')
                if source:
                    self.add(param, 'reads_from', f'source:{source}', origin)
            for name in api.get('outputs', {}):
                self.add(node, 'produces', f'field:{name}', origin)
        for field,aliases in onto.quote_policy.get('field_aliases',{}).items():
            for term in aliases:
                self.add(f'term:{term}', 'means', f'field:{field}', 'knowledge/quote_policy.yaml')
        for term, slots in onto.aliases.items():
            for axis, values in slots.items():
                for value in values if isinstance(values, list) else [values]:
                    self.add(f'term:{term}', 'means', f'concept:{axis}:{value}', 'knowledge/aliases.yaml')
        for stock in onto.stocks:
            node = f"stock:{stock['stock_code']}"
            for name in [stock['name'], *stock.get('aliases', '').split('|')]:
                if name:
                    self.add(f'name:{name}', 'identifies', node, 'master/stocks.csv')
            self.add(node, 'has_code', f"code:{stock['stock_code']}", 'master/stocks.csv')
            if stock.get('market'):
                self.add(node, 'listed_in', f"market:{stock['market']}", 'master/stocks.csv')
        for sector in onto.sectors:
            node = f"sector:{sector['sector_code']}"
            self.add(f"name:{sector['name']}", 'identifies', node, 'master/upjong.csv')
            self.add(node, 'has_code', f"code:{sector['sector_code']}", 'master/upjong.csv')

    def add(self, source, relation, target, origin):
        edge = {'from': source, 'relation': relation, 'to': target, 'source': origin}
        self.edges.append(edge)
        self.outgoing[source].append(edge)
        self.incoming[target].append(edge)

    def search(self, intent, agent=None):
        """target/provides 필수. 나머지 축은 API에 정의된 경우만 비교한다."""
        normalized = {k: v if isinstance(v, list) else [v] for k, v in intent.items()}
        pools = []
        for axis in ('target', 'provides'):
            pools.append({e['from'] for value in normalized.get(axis, [])
                          for e in self.incoming[f'concept:{axis}:{value}'] if e['relation'] == 'supports'})
        nodes = set.intersection(*pools)
        matches = []
        for node in sorted(nodes):
            # history API는 기간·주기 구조가 있는 명시적 history 요청에서만 실행 후보가 된다.
            if 'history' in self.onto.capabilities[node[4:]] and 'history' not in normalized.get('data_kind', []):
                continue
            edges = self.outgoing[node]
            owners = [e for e in edges if e['relation'] == 'handled_by']
            if agent and not any(e['to'] == f'agent:{agent}' for e in owners):
                continue
            score, paths, rejected = 0, [], False
            for axis, values in normalized.items():
                axis_edges = [e for e in edges if e['relation'] == 'supports' and
                              e['to'].startswith(f'concept:{axis}:')]
                if not axis_edges:
                    continue  # API에 없는 축을 필수 입력으로 요구하지 않는다.
                hits = [e for e in axis_edges if e['to'] in {f'concept:{axis}:{v}' for v in values}]
                if not hits:
                    rejected = True
                    break
                score += 1
                # 개념에서 API로 역탐색하고 해당 담당까지 경로를 보여 준다.
                paths.extend([{'concept': e['to'], 'api': node, 'agent': owner['to'],
                               'edges': [e, owner]} for e in hits for owner in owners])
            if not rejected:
                matches.append({'api_id': node[4:], 'agent': owners[0]['to'][6:], 'score': score,
                                'paths': paths,
                                'details': [e for e in edges if e['relation'] in {'has_input', 'returns', 'produces'}] +
                                           [child for e in edges if e['relation'] == 'has_input'
                                            for child in self.outgoing[e['to']]]})
        return sorted(matches, key=lambda x: -x['score'])


@traced('relations.py · search_relations')
def search_relations(onto, intent, agent=None):
    graph = RelationGraph(onto)
    return {'intent': intent, 'matches': graph.search(intent, agent),
            'note': '관계상 지원 후보입니다. TODO 입력·실제 실행 가능 여부는 별도 검사합니다.'}


@traced('relations.py · question_relations')
def question_relations(onto, question):
    """별칭별 경로를 독립적으로 제공한다. 서로 다른 요청의 조건을 하나로 합치지 않는다."""
    graph = RelationGraph(onto)
    hints = []
    terms = set(onto.aliases) | {a for aliases in onto.quote_policy.get('field_aliases',{}).values() for a in aliases}
    for term in sorted(terms):
        if term not in question:
            continue
        for meaning in graph.outgoing[f'term:{term}']:
            for support in graph.incoming[meaning['to']]:
                if support['relation'] not in ('supports','produces'):
                    continue
                for owner in graph.outgoing[support['from']]:
                    if owner['relation'] == 'handled_by':
                        hints.append({'term': term, 'edges': [meaning, support, owner]})
    entities = [e for e in graph.edges if e['relation'] == 'identifies' and e['from'][5:] in question]
    return {'term_paths': hints, 'entity_links': entities,
            'note': '부분 용어의 관계 힌트입니다. 작업별 기업·기간 결합과 전체 조건 검사는 별도로 수행합니다.'}


def format_routes(routes):
    """터미널에서 그래프 검색 경로를 읽기 쉽게 표시한다. 화살표 방향은 원본 관계와 같다."""
    lines = []
    for task_id, result in routes.items():
        lines.append(f"[{task_id}] 조건: {result['intent']}")
        for match in result['matches']:
            lines.append(f"  API {match['api_id']} → handled_by → Agent {match['agent']}")
            for path in match['paths']:
                lines.append(f"    {path['concept']} ← supports ← {path['api']}")
        if not result['matches']:
            lines.append('  지원하는 관계 경로 없음')
    return '\n'.join(lines)


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    from ontology import load
    parser = argparse.ArgumentParser(description='LLM 없이 ontology 관계 검색을 확인한다.')
    parser.add_argument('question', help='별칭별 관계 힌트를 확인할 질문')
    parser.add_argument('--target', choices=['stock', 'market', 'sector'])
    parser.add_argument('--provides', choices=['price', 'investor_flow'])
    parser.add_argument('--time', choices=['realtime', 'daily', 'period'])
    args = parser.parse_args()
    if bool(args.target) != bool(args.provides):
        parser.error('--target과 --provides는 함께 지정하세요')
    onto = load(Path(__file__).resolve().parent)
    print('== 질문의 용어별 관계 힌트 (작업 분해 결과 아님) ==')
    print(json.dumps(question_relations(onto, args.question), ensure_ascii=False, indent=2))
    if args.target:
        intent = {'target': [args.target], 'provides': [args.provides], 'action': ['inquire']}
        if args.time:
            intent['time'] = [args.time]
        print('== 직접 지정한 조건으로 관계 검색 ==')
        print(format_routes({'manual': search_relations(onto, intent)}))
