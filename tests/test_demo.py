import pytest

from demo import ROOT, lookup_check, summarize
from evaluation.artifacts import read_json
from evaluation.dialog_cases import validate_dialog_cases
from evaluation.tool_checks import diagnose_required_tools


@pytest.mark.parametrize('version', ['v1', 'v2'])
def test_dialog_sets(version):
    cases = [case for file in (ROOT / 'evaluation/datasets').glob(f'*_{version}.json')
             for case in read_json(file)['dialog_cases']]
    assert len(validate_dialog_cases(cases)) == 56
    assert sum(len(c.get('turns') or [c['question']]) for c in cases) == 67


def test_wrong_argument_even_if_tool_succeeds():
    assert lookup_check('401')['observed_failures'] == ['tool_contract_mismatch']
    assert lookup_check('403')['passed']


def test_missing_trace_is_not_a_missing_call():
    for trace, status in [(None, 'unknown'), ([], 'not_called')]:
        result = diagnose_required_tools(trace, ['search_knowledge_base'])
        assert not result['passed']
        assert result['tools']['search_knowledge_base']['status'] == status


def test_recompute_pairs():
    rows = read_json(ROOT / 'evidence/skill_pair.json')
    base, before = summarize(rows, 'baseline')
    candidate, after = summarize(rows, 'candidate')
    assert len(base) == 3 and len(candidate) == 6
    assert 'account_security_suspicious_login' not in base  # Judge 0.85, tool check failed
    assert f'{before:.4f}' == '0.7958'
    assert f'{after:.4f}' == '0.9438'
    del rows['control_refund_window']['candidate']
    with pytest.raises(ValueError, match='complete pairs'):
        summarize(rows, 'baseline')
