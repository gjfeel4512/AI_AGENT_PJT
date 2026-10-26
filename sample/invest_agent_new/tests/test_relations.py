"""관계 경로·조건 결합·미지원·YAML 변경 반영을 검증한다."""
import sys
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ontology import load
from relations import RelationGraph, search_relations, question_relations

ROOT = Path(__file__).resolve().parents[1]


def test_price_route_does_not_require_market_or_investor():
    result = search_relations(load(ROOT), {'target': ['stock'], 'provides': ['price'], 'time': ['realtime'], 'product': ['stock']})
    assert [(m['api_id'], m['agent']) for m in result['matches']] == [('kis.inquire_price', 'market')]
    match = result['matches'][0]
    assert any(p['concept'] == 'concept:provides:price' for p in match['paths'])
    assert any(e['relation'] == 'reads_from' and e['to'] == 'source:master.stock_code' for e in match['details'])
    assert all(e['source'] == 'knowledge/quote_apis.yaml' for p in match['paths'] for e in p['edges'])


def test_stock_period_flow_is_distinct_from_market_total():
    result = search_relations(load(ROOT), {'target': ['stock'], 'provides': ['investor_flow'],
        'time': ['period'], 'investor_type': ['foreign']})
    assert [m['api_id'] for m in result['matches']] == ['kis.investor_by_stock_daily']
    assert not search_relations(load(ROOT), {'target': ['stock'], 'provides': ['price'], 'time': ['period']})['matches']


def test_no_silent_fallback_on_unknown_concept_or_wrong_agent():
    onto = load(ROOT)
    assert not search_relations(onto, {'target': ['stock'], 'provides': ['unknown']})['matches']
    assert not search_relations(onto, {'target': ['stock'], 'provides': ['price']}, agent='report')['matches']


def test_graph_is_derived_from_current_ontology_not_hardcoded():
    onto = load(ROOT)
    api = deepcopy(onto.capabilities['kis.inquire_price'])
    api['agent'] = 'other'
    onto.capabilities = {'custom.price': api}
    result = search_relations(onto, {'target': ['stock'], 'provides': ['price']})
    assert [(m['api_id'], m['agent']) for m in result['matches']] == [('custom.price', 'other')]


def test_mixed_question_paths_are_hints_not_one_merged_intent():
    hints = question_relations(load(ROOT), '삼성전자 현재가와 SK하이닉스 최근 외국인 매매동향')
    assert {p['term'] for p in hints['term_paths']} >= {'현재가', '최근', '외국인'}
    assert 'intent' not in hints
    assert {e['to'] for e in hints['entity_links']} == {'stock:005930', 'stock:000660'}
    paths = [p for p in hints['term_paths'] if p['term'] == '현재가']
    assert any(p['edges'][0]['to'] == 'concept:provides:price' for p in paths)


def test_todo_market_api_is_support_candidate_not_ready_claim():
    result = search_relations(load(ROOT), {'target': ['market'], 'provides': ['investor_flow'], 'time': ['realtime']})
    assert result['matches'][0]['api_id'] == 'kis.investor_time_by_market'
    assert '별도 검사' in result['note']
