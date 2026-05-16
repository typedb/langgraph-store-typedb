"""Encoding helpers for namespaces, keys, and JSON values."""

from __future__ import annotations

import json
import re
from typing import Any

NS_SEP = "\x1f"
NS_KEY_SEP = "\x1e"


def encode_path(namespace: tuple[str, ...], key: str) -> str:
    """Join a namespace tuple and key into a single string for storage as `@key`."""
    return NS_SEP.join(namespace) + NS_KEY_SEP + key


def decode_path(path: str) -> tuple[tuple[str, ...], str]:
    """Inverse of `encode_path`."""
    ns_str, _, key = path.partition(NS_KEY_SEP)
    namespace = tuple(ns_str.split(NS_SEP)) if ns_str else ()
    return namespace, key


def encode_namespace(namespace: tuple[str, ...]) -> str:
    """Encode just a namespace (no key)."""
    return NS_SEP.join(namespace)


def encode_value(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def decode_value(payload: str) -> dict[str, Any]:
    return json.loads(payload)


_TQL_STRING_ESCAPE_RE = re.compile(r'([\\"])')


def escape_tql_string(value: str) -> str:
    """Escape a Python string for inclusion as a TypeQL double-quoted literal.

    Backslashes and double quotes are escaped. The ASCII Unit / Record
    Separator characters used for namespace encoding are passed through
    unchanged — they are not special to TypeQL.
    """
    return _TQL_STRING_ESCAPE_RE.sub(r"\\\1", value)


def escape_tql_regex(value: str) -> str:
    """Escape a Python string for inclusion as a literal inside a TypeQL `like` regex.

    The regex itself is delivered as a TypeQL string, so we apply regex escaping
    first, then TypeQL string escaping on top.
    """
    return escape_tql_string(re.escape(value))
