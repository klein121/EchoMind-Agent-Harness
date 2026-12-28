"""Common JSON format for offline evaluation evidence and review sheets."""
import hashlib
import json
import math
from pathlib import Path


def digest(value) -> str:
    # Preserve the evaluator's case fingerprint encoding, including spaces and list order.
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON field')
    return result


def _finite(text):
    number = float(text)
    if not math.isfinite(number):
        raise ValueError('Non-finite JSON number')
    return number


def read_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_keys,
                      parse_float=_finite, parse_constant=_finite)


def create_json(path: Path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    with path.open('x', encoding='utf-8') as f:
        f.write(text + '\n')
