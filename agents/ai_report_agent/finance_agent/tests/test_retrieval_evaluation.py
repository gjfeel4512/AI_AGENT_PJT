import json
import pytest
from steps.step3_retrieval_evaluate import evaluate, ROOT


def test_saved_real_evidence_queries():
    result = evaluate()
    assert result['case_count'] == 9
    assert result['mean_recall_at_1'] == 1
    assert all(row['precision'] == 1 for row in result['results'])


def test_invalid_gold_is_rejected():
    dataset = json.loads((ROOT / 'data/retrieval_cases.json').read_text(encoding='utf-8'))
    dataset['cases'][0]['relevant_ids'] = ['DOES-NOT-EXIST']
    with pytest.raises(ValueError, match='정답 출처'):
        evaluate(dataset)
