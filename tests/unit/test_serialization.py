"""Unit tests for serialization helpers."""

from __future__ import annotations

import pytest

from langgraph_store_typedb.serialization import (
    NS_KEY_SEP,
    NS_SEP,
    decode_path,
    decode_value,
    encode_namespace,
    encode_path,
    encode_value,
    escape_tql_regex,
    escape_tql_string,
)


@pytest.mark.parametrize(
    "namespace,key",
    [
        (("users",), "k"),
        (("users", "alice"), "pref-1"),
        (("a", "b", "c", "d"), "deeply-nested"),
    ],
)
def test_encode_decode_path_roundtrip(namespace, key):
    encoded = encode_path(namespace, key)
    assert NS_KEY_SEP in encoded
    assert encoded.endswith(NS_KEY_SEP + key)
    assert decode_path(encoded) == (namespace, key)


def test_encode_namespace_uses_unit_separator():
    assert encode_namespace(("a", "b")) == "a" + NS_SEP + "b"


def test_encode_value_is_stable_and_compact():
    out = encode_value({"b": 2, "a": 1})
    assert out == '{"a":1,"b":2}'
    assert decode_value(out) == {"a": 1, "b": 2}


def test_escape_tql_string_escapes_quotes_and_backslashes():
    assert escape_tql_string('he said "hi"') == 'he said \\"hi\\"'
    assert escape_tql_string("c:\\path") == "c:\\\\path"


def test_escape_tql_regex_escapes_metachars_then_quotes():
    # `re.escape` produces a single backslash before the dot. That backslash is then
    # TQL-string-escaped (doubled) so the regex still receives one backslash after
    # TypeQL string parsing.
    assert escape_tql_regex("users.archive") == r"users\\.archive"
    # A literal double-quote first becomes the same character (regex doesn't escape it
    # on Python 3.7+), then TQL doubles it: `\"`.
    assert escape_tql_regex('a"b') == 'a\\"b'
