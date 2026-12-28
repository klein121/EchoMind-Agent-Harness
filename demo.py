"""Run deterministic checks and recompute a recorded six-case Skill comparison."""
from decimal import Decimal
from pathlib import Path
from statistics import mean

from evaluation.artifacts import read_json
from evaluation.dialog_cases import check_answer
from evaluation.failure_analyzer import analyze_result
from evaluation.tool_checks import diagnose_required_tools

ROOT = Path(__file__).resolve().parent
CASES = (
    'account_security_password_policy', 'account_security_password_reset',
    'account_security_suspicious_login', 'account_security_two_factor',
    'control_refund_window', 'control_refund_review_time',
)


def refund_check(version, answer):
    data = read_json(ROOT / 'evaluation' / 'datasets' / f'core_{version}.json')
    case = next(c for c in data['dialog_cases'] if c['case_id'] == f'core_{version}_refund_stages')
    checks, details = check_answer(case, answer)
    return bool(checks) and all(checks.values()), details


def lookup_check(actual_code):
    """The user corrected the original error code from 401 to 403."""
    tool = 'lookup_error_code'
    trace = [{'tool_name': tool, 'input': {'error_code': actual_code}, 'success': True}]
    tools = diagnose_required_tools(trace, [tool], {tool: {'error_code': '403'}})
    return analyze_result({
        'test_id': 'corrected_code',
        'passed': tools['passed'] and tools['contract_passed'],
        'metadata': {'required_tool_diagnostics': tools,
                     'deterministic_checks': {'tool_contract': tools['contract_passed']}},
    })


def summarize(rows, arm):
    """Aggregate only complete pairs. The evidence file contains final, valid runs."""
    if set(rows) != set(CASES) or any(set(r) != {'baseline', 'candidate'} for r in rows.values()):
        raise ValueError('Expected six complete pairs')
    passed, scores = [], []
    for case in CASES:
        row = rows[case][arm]
        checks, dims = row['checks'], row['scores']
        if set(checks) != {'agent', 'intent', 'tools'} or not all(type(v) is bool for v in checks.values()):
            raise ValueError(f'Invalid checks: {case}')
        if set(dims) != {'relevance', 'accuracy', 'completeness', 'helpfulness'} or not all(
                type(v) in (int, float) and 0 <= v <= 1 for v in dims.values()):
            raise ValueError(f'Invalid scores: {case}')
        score = mean(Decimal(str(value)) for value in dims.values())
        scores.append(score)
        if all(checks.values()) and score >= Decimal('0.75'):
            passed.append(case)
    return passed, mean(scores)


def main():
    answer = '审核用5-7个工作日，审核通过后1-3个工作日退回。'
    print('01 退款时限：', answer)
    for version in ('v1', 'v2'):
        passed, details = refund_check(version, answer)
        print(version, '放行' if passed else '拦截', details)
    print('\n02 更正为 403 后，工具仍查询 401：', lookup_check('401')['observed_failures'])
    print('\n03 复算历史 Skill 配对实验')
    rows = read_json(ROOT / 'evidence' / 'skill_pair.json')
    for arm in ('baseline', 'candidate'):
        passed, score = summarize(rows, arm)
        target = sum(case.startswith('account_security_') for case in passed)
        print(f'{arm:10}  账户安全 {target}/4  退款 {len(passed)-target}/2  '
              f'总计 {len(passed)}/6  Judge 均分 {score:.4f}')


if __name__ == '__main__':
    main()
