"""Unit tests for the TypeQL query string builders."""

from __future__ import annotations

from datetime import datetime

from langgraph_store_typedb import queries
from langgraph_store_typedb.serialization import encode_path


def test_get_by_path_includes_path_literal():
    path = encode_path(("users",), "alice")
    q = queries.get_by_path(path)
    assert path in q
    assert "fetch" in q
    assert "$m isa memory" in q


def test_delete_by_path_uses_match_delete():
    q = queries.delete_by_path("p")
    assert q.startswith("match")
    assert "delete $m;" in q


def test_upsert_combines_match_delete_insert():
    q = queries.upsert(
        path="p",
        namespace_depth=2,
        key="k",
        value_json='{"a":1}',
        created_at=datetime(2026, 1, 1, 0, 0, 0),
        updated_at=datetime(2026, 1, 2, 0, 0, 0),
    )
    assert "match" in q
    assert "delete $m;" in q
    assert "insert" in q
    assert "has ns_depth 2" in q
    assert 'has value_json "{\\"a\\":1}"' in q
    assert "has created_at 2026-01-01T00:00:00" in q
    assert "has updated_at 2026-01-02T00:00:00" in q


def test_search_prefix_empty_omits_regex():
    q = queries.search_prefix("")
    assert "$p like" not in q
    assert "fetch" in q


def test_search_prefix_nonempty_includes_anchored_regex():
    q = queries.search_prefix("users")
    assert "$p like" in q
    assert "^users" in q
    # NS_SEP (\x1f) is included as a literal \x1f regex escape
    assert "\\x1f" in q


def test_list_paths_with_max_depth():
    q = queries.list_paths(prefix_encoded=None, suffix_encoded=None, max_depth=3)
    assert "$d <= 3;" in q


def test_list_paths_with_prefix_and_suffix():
    q = queries.list_paths(prefix_encoded="users", suffix_encoded="v1", max_depth=None)
    assert '$p like "^users.*"' in q
    assert '$p like ".*v1.*"' in q


def test_list_paths_with_no_constraints():
    q = queries.list_paths(prefix_encoded=None, suffix_encoded=None, max_depth=None)
    assert "$p like" not in q
    assert "$d <=" not in q
    assert "fetch" in q
