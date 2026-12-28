"""Dialog contracts shared by /eval/run and direct Python evaluations."""
import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from evaluation.answer_rules import ANSWER_RULES, failed_rules
from evaluation.tool_checks import ToolExpectations


Role = Literal['general', 'technical', 'billing', 'escalation']
NonBlank = Annotated[str, Field(pattern=r'\S')]
Phrase = Annotated[NonBlank, Field(max_length=256)]
Alternatives = Annotated[list[Phrase], Field(min_length=1, max_length=16)]


def rule_metadata(cases: list[dict]) -> dict:
    """Bump on semantic changes. Keep legacy suite IDs and review sheets intact."""
    if any(case.get(k) for case in cases
           for k in ('answer_rules', 'exact_answer', 'exact_entity_keys', 'tool_expectations')):
        return {'dialog_rules_version': '2.0'}
    return {}


def _normalize(text: str) -> str:
    text = unicodedata.normalize('NFKC', text).casefold()
    text = re.sub(r'[\s*_`]', '', text)
    return re.sub(r'[‐‑–—−]', '-', text)


def _contains(text: str, phrase: str) -> bool:
    # Match literals only. Don't count 17天 as 7天 or 十七天 as 七天.
    phrase = _normalize(phrase)
    number = r'[\d零〇一二两三四五六七八九十百千万亿点.]'
    left = f'(?<!{number})' if re.fullmatch(number, phrase[0]) else ''
    right = f'(?!{number})' if re.fullmatch(number, phrase[-1]) else ''
    return re.search(left + re.escape(phrase) + right, text) is not None


def check_answer(case: dict, answer: str) -> tuple[dict[str, bool], dict]:
    """All fact groups are required; a group can list alternative spellings."""
    text = _normalize(answer)
    checks, diagnostics = {}, {}
    if facts := case.get('required_facts'):
        missing = [i for i, group in enumerate(facts)
                   if not any(_contains(text, term) for term in ([group] if isinstance(group, str) else group))]
        checks['facts'] = not missing
        diagnostics.update(fact_count=len(facts), missing_fact_indices=missing)
    if forbidden := case.get('forbidden_phrases'):
        hits = [i for i, term in enumerate(forbidden) if _contains(text, term)]
        checks['forbidden_phrases'] = not hits
        diagnostics['forbidden_phrase_indices'] = hits
    if rules := case.get('answer_rules'):
        failed = failed_rules(answer, rules)
        checks['answer_rules'] = not failed
        diagnostics.update(rule_count=len(rules), failed_answer_rules=failed)
    if case.get('exact_answer') is not None:
        # Only trim the boundaries. A digit, a prefix or Markdown changes the response.
        checks['exact_answer'] = answer.strip() == case['exact_answer'].strip()
    elif 'order_id' in case.get('exact_entity_keys', []):
        # A correct internal state can coexist with an answer about the old order.
        # Repeating the ID is optional. Ignore explicit references to prior orders.
        expected = {_normalize(v) for v in case['expected_entities']['order_id']}
        mentions = re.finditer(r'(?:订单(?:号|编号)?[是为]?:?#?|#)(\d{4,32})(?!\d)', text)
        checks['order_reference'] = all(
            m[1] in expected or re.search(r'(?:原来|之前|上一笔|原|旧|忽略|不是|而非)的?$',
                                          text[max(0, m.start() - 6):m.start()])
            for m in mentions)
    return checks, diagnostics


def check_entities(case: dict, entities: dict) -> bool:
    """Compare just the requested keys. Legacy cases accept additional values."""
    exact = case.get('exact_entity_keys', [])
    for key, expected in case['expected_entities'].items():
        values = entities.get(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            return False
        if not set(expected) <= set(values) or (key in exact and set(values) != set(expected)):
            return False
    return True


class EvalDialogInput(BaseModel):
    """One question or a sequence of turns. Expectations apply to the last turn."""
    model_config = ConfigDict(extra='forbid')

    case_id: str | None = Field(default=None, min_length=1, max_length=128,
                                pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')
    question: NonBlank | None = None
    turns: list[NonBlank] | None = Field(default=None, min_length=1, max_length=50)
    reference_answer: str | None = Field(default=None, max_length=12000)
    evidence: str | None = Field(default=None, max_length=20000)
    user_id: str | None = None
    conv_id: str | None = None
    expected_primary_agent: Role | None = None
    expected_agent: Role | None = None
    expected_escalated: bool | None = Field(default=None, strict=True)
    expected_intent: NonBlank | None = None
    required_tools: list[NonBlank] = Field(default_factory=list, max_length=20)
    tool_expectations: ToolExpectations | None = None
    expected_entities: dict[NonBlank, Annotated[list[NonBlank], Field(min_length=1)]] = Field(default_factory=dict)
    exact_entity_keys: list[NonBlank] = Field(default_factory=list, max_length=32)
    required_facts: list[Phrase | Alternatives] = Field(default_factory=list, max_length=32)
    forbidden_phrases: list[Phrase] = Field(default_factory=list, max_length=32)
    answer_rules: list[Annotated[str, Field(json_schema_extra={'enum': sorted(ANSWER_RULES)})]] = Field(
        default_factory=list, max_length=16)
    exact_answer: NonBlank | None = Field(default=None, max_length=12000)

    @model_validator(mode='after')
    def validate_case(self):
        if (self.question is None) == (self.turns is None):
            raise ValueError('Supply exactly one of question or turns')
        terms = list(self.forbidden_phrases)
        for group in self.required_facts:
            terms.extend([group] if isinstance(group, str) else group)
        if any(not _normalize(term) for term in terms):
            raise ValueError('Answer phrases must contain text after normalization')
        if len(set(self.required_tools)) != len(self.required_tools):
            raise ValueError('Duplicate required tool')
        if self.tool_expectations is not None:
            tools = self.tool_expectations.model_dump(exclude_none=True)
            if not tools or not tools.keys() <= set(self.required_tools):
                raise ValueError('Tool expectations must specify required tools')
        if len(set(self.exact_entity_keys)) != len(self.exact_entity_keys) or (
                set(self.exact_entity_keys) - self.expected_entities.keys()):
            raise ValueError('Exact entity keys must be unique and have expected values')
        if len(set(self.answer_rules)) != len(self.answer_rules) or set(self.answer_rules) - ANSWER_RULES.keys():
            raise ValueError('Duplicate or unknown answer rule')
        return self


def dialog_row_id(case_id: str, turn: int, count: int) -> str:
    return case_id if count == 1 else f'{case_id}_turn_{turn}'


def validate_case_ids(cases: list[EvalDialogInput]) -> None:
    # Reserve the intent aggregate even for dialog-only runs: the comparator
    # uses its ID to distinguish intent accuracy from Judge accuracy.
    seen = {'intent_recognition'}
    for index, case in enumerate(cases):
        case_id = case.case_id or f'dialog_{index}'
        count = len(case.turns) if case.turns else 1
        ids = {case_id, *(dialog_row_id(case_id, i, count) for i in range(count))}
        if collisions := seen & ids:
            raise ValueError(f'Duplicate or reserved case/test ID: {sorted(collisions)[0]}')
        seen.update(ids)


def validate_dialog_cases(cases: list[dict]) -> list[dict]:
    validated = [EvalDialogInput.model_validate(case) for case in cases]
    validate_case_ids(validated)
    # Do not add empty fields to existing case fingerprints.
    return [case.model_dump(exclude_none=True, exclude_unset=True) for case in validated]
