"""jsonutil.py: getting JSON out of a model's reply, and checking it against a simple schema.

Models often wrap JSON in ```json fences or add a sentence before it. extract_json() finds the first complete JSON
object or list in the text. check_schema() checks the result against a small part of JSON Schema (type, required,
properties, additionalProperties, enum, items, minItems, maxItems, minLength, maxLength, minimum, maximum) and returns
a list of plain-English problems (empty when the data fits).
"""
from __future__ import annotations

import json
import re

_FENCE = re.compile(r'```(?:json|JSON)?\s*(.*?)```', re.S)


class JSONNotFound(ValueError):
    pass


def extract_json(text: str):
    """Returns the first JSON object or list in text. Raises JSONNotFound with a short reason otherwise."""
    if text is None:
        raise JSONNotFound('the reply was empty')
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    decoder = json.JSONDecoder()
    last_error = 'no { or [ in the reply'
    for chunk in candidates:
        for i, ch in enumerate(chunk):
            if ch not in '{[':
                continue
            try:
                value, _ = decoder.raw_decode(chunk[i:])
                return value
            except json.JSONDecodeError as err:
                last_error = f'broken JSON near character {i + err.pos}: {err.msg}'
                continue
    raise JSONNotFound(last_error)


_TYPES = {
    'object': dict, 'array': list, 'string': str, 'boolean': bool, 'null': type(None),
}


def _is_type(value, name: str) -> bool:
    if name == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if name == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def check_schema(value, schema: dict, where: str = 'the reply') -> list[str]:
    problems: list[str] = []
    expected = schema.get('type')
    if expected:
        names = expected if isinstance(expected, list) else [expected]
        if not any(_is_type(value, n) for n in names):
            got = 'null' if value is None else type(value).__name__.replace('str', 'string').replace('dict', 'object').replace('list', 'array')
            return [f'{where} should be {" or ".join(names)}, not {got}']
    if 'enum' in schema and value not in schema['enum']:
        problems.append(f'{where} should be one of {schema["enum"]}, not {value!r}')
    if isinstance(value, str):
        if len(value) < schema.get('minLength', 0):
            problems.append(f'{where} is empty or too short')
        if 'maxLength' in schema and len(value) > schema['maxLength']:
            problems.append(f'{where} is longer than {schema["maxLength"]} characters')
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 'minimum' in schema and value < schema['minimum']:
            problems.append(f'{where} is below {schema["minimum"]}')
        if 'maximum' in schema and value > schema['maximum']:
            problems.append(f'{where} is above {schema["maximum"]}')
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0):
            problems.append(f'{where} has {len(value)} items; it needs at least {schema["minItems"]}')
        if 'maxItems' in schema and len(value) > schema['maxItems']:
            problems.append(f'{where} has {len(value)} items; the most allowed is {schema["maxItems"]}')
        if 'items' in schema:
            for i, item in enumerate(value):
                problems += check_schema(item, schema['items'], f'{where}[{i}]')
    if isinstance(value, dict):
        props = schema.get('properties', {})
        for name in schema.get('required', []):
            if name not in value:
                problems.append(f'{where} is missing "{name}"')
        if schema.get('additionalProperties') is False:
            for name in value:
                if name not in props:
                    problems.append(f'{where} has an extra field "{name}"')
        for name, sub in props.items():
            if name in value:
                problems += check_schema(value[name], sub, f'{where}.{name}')
    return problems
