#!/usr/bin/env python3
"""Small dependency-free validator for keywords used by this Skill's schemas.

Supported: type, required, properties, additionalProperties, items, minItems,
maxItems, uniqueItems, minLength, minimum, maximum, pattern, enum, const,
anyOf and local $ref. It intentionally rejects unknown keywords as errors rather
than silently claiming complete JSON Schema support.
"""
from __future__ import annotations

import re
from typing import Any

SUPPORTED = {"$schema", "$ref", "$defs", "title", "type", "required", "properties", "additionalProperties", "items", "minItems", "maxItems", "uniqueItems", "minLength", "minimum", "maximum", "pattern", "enum", "const", "anyOf"}


def type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def resolve_ref(root: dict, reference: str) -> Any:
    if not reference.startswith("#/"):
        raise ValueError(f"Only local schema references are supported: {reference}")
    target = root
    for raw in reference[2:].split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        target = target[key]
    return target


def iter_errors(instance: Any, schema: Any, root: dict | None = None, path: str = "$"):
    root = schema if root is None else root
    if isinstance(schema, bool):
        if not schema:
            yield f"{path}: rejected by false schema"
        return
    if not isinstance(schema, dict):
        yield f"{path}: schema is not an object or boolean"
        return
    unknown = set(schema) - SUPPORTED
    if unknown:
        yield f"{path}: validator does not support schema keywords {sorted(unknown)}"
        return
    if "$ref" in schema:
        try:
            yield from iter_errors(instance, resolve_ref(root, schema["$ref"]), root, path)
        except (KeyError, ValueError) as error:
            yield f"{path}: unresolved $ref: {error}"
        return
    if "anyOf" in schema:
        alternatives = schema["anyOf"]
        if not any(not list(iter_errors(instance, candidate, root, path)) for candidate in alternatives):
            yield f"{path}: value does not satisfy anyOf"
        return
    if "const" in schema and instance != schema["const"]:
        yield f"{path}: expected constant {schema['const']!r}"
    if "enum" in schema and instance not in schema["enum"]:
        yield f"{path}: expected one of {schema['enum']!r}"
    expected_type = schema.get("type")
    if expected_type:
        alternatives = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(type_matches(instance, item) for item in alternatives):
            yield f"{path}: expected type {expected_type}, got {type(instance).__name__}"
            return
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                yield f"{path}: missing required property {key!r}"
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                yield from iter_errors(value, properties[key], root, f"{path}.{key}")
            else:
                additional = schema.get("additionalProperties", True)
                if additional is False:
                    yield f"{path}.{key}: additional property forbidden"
                elif isinstance(additional, (dict, bool)):
                    yield from iter_errors(value, additional, root, f"{path}.{key}")
    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            yield f"{path}: fewer than minItems={schema['minItems']}"
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            yield f"{path}: more than maxItems={schema['maxItems']}"
        if schema.get("uniqueItems"):
            from common import canonical_hash
            serialized = [canonical_hash(item) for item in instance]
            if len(serialized) != len(set(serialized)):
                yield f"{path}: array items are not unique"
        if "items" in schema:
            for index, value in enumerate(instance):
                yield from iter_errors(value, schema["items"], root, f"{path}[{index}]")
    if isinstance(instance, str):
        if len(instance) < schema.get("minLength", 0):
            yield f"{path}: shorter than minLength={schema['minLength']}"
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            yield f"{path}: does not match pattern {schema['pattern']}"
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            yield f"{path}: below minimum={schema['minimum']}"
        if "maximum" in schema and instance > schema["maximum"]:
            yield f"{path}: above maximum={schema['maximum']}"
