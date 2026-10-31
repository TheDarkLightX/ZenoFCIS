"""Bounded, duplicate-free JSON for the local prototype boundary."""
from __future__ import annotations
import json
MAX_BODY = 131072
class Refusal(ValueError):
    pass

def exact_keys(obj, keys):
    if type(obj) is not dict or set(obj) != set(keys):
        raise Refusal('unexpected or missing object fields')

def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise Refusal('duplicate JSON key')
        result[key] = value
    return result

def _integer(text):
    if len(text) > 20:
        raise Refusal('integer too large')
    value = int(text)
    if not -(2**63) <= value < 2**63:
        raise Refusal('integer outside signed 64-bit transport domain')
    return value

def _no_float(_):
    raise Refusal('floating-point JSON is unsupported')

def validate_tree(obj):
    stack = [(obj, 0)]
    nodes = 0
    while stack:
        value, depth = stack.pop()
        nodes += 1
        if nodes > 16384 or depth > 24:
            raise Refusal('JSON structure exceeds resource limit')
        if value is None or type(value) is bool:
            continue
        if type(value) is int:
            if not -(2**63) <= value < 2**63:
                raise Refusal('integer outside transport domain')
        elif type(value) is str:
            if len(value.encode('utf-8')) > 32768:
                raise Refusal('string exceeds resource limit')
        elif type(value) is list:
            if len(value) > 2048:
                raise Refusal('array exceeds resource limit')
            stack.extend((x, depth + 1) for x in value)
        elif type(value) is dict:
            if len(value) > 256 or any(type(k) is not str or len(k) > 256 for k in value):
                raise Refusal('object exceeds resource limit')
            stack.extend((x, depth + 1) for x in value.values())
        else:
            raise Refusal('unsupported JSON type')
    return obj

def loads(data):
    if type(data) is not bytes or not data or len(data) > MAX_BODY:
        raise Refusal('body size invalid')
    try:
        value = json.loads(data.decode('utf-8'), object_pairs_hook=_pairs,
                           parse_int=_integer, parse_float=_no_float, parse_constant=_no_float)
        return validate_tree(value)
    except (UnicodeError, ValueError, RecursionError, OverflowError) as error:
        raise Refusal(str(error)) from error

def canonical(obj):
    validate_tree(obj)
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')
