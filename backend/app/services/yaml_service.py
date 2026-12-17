from __future__ import annotations

import hashlib
from typing import Any, Dict, Optional, Tuple

import yaml


class UniqueKeySafeLoader(yaml.SafeLoader):
    """YAML SafeLoader that rejects duplicate keys within any mapping."""


def _construct_mapping(loader: UniqueKeySafeLoader, node: yaml.MappingNode, deep: bool = False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key '{key}'",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping,
)


def compute_sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def parse_yaml_safe(
    content: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[int], Optional[int]]:
    """Parse YAML safely and return (data, error_message, line, column)."""
    if not content or not content.strip():
        return None, "YAML content cannot be empty", 1, 1

    try:
        loaded = yaml.load(content, Loader=UniqueKeySafeLoader)
    except yaml.YAMLError as exc:
        line = None
        column = None
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            line = mark.line + 1
            column = mark.column + 1
        problem = getattr(exc, "problem", None) or str(exc)
        return None, f"YAML syntax error: {problem}", line, column

    if not isinstance(loaded, dict):
        return None, "Root YAML document must be a key-value mapping (object)", 1, 1

    return loaded, None, None, None
