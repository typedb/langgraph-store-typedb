"""Unit tests for the TypeQL query string builders."""

from __future__ import annotations

import re
from datetime import datetime

from langgraph_store_typedb import queries
from langgraph_store_typedb.serialization import (
    NS_KEY_SEP,
    NS_SEP,
    encode_path,
)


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


def test_insert_only_is_unconditional_insert():
    q = queries.insert_only(
        path="p",
        namespace_depth=2,
        key="k",
        value_json='{"a":1}',
        created_at=datetime(2026, 1, 1, 0, 0, 0),
        updated_at=datetime(2026, 1, 2, 0, 0, 0),
    )
    # No `match` stage — the insert must be unconditional so that a first-time
    # put (where no row exists for the path) actually creates the row.
    assert "match" not in q
    assert q.startswith("insert")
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
    # After the prefix, match either NS_SEP (sub-namespace) or NS_KEY_SEP
    # (key directly under the prefix) so leaf-namespace searches return items.
    assert f"[{NS_SEP}{NS_KEY_SEP}]" in q


def test_search_prefix_matches_path_with_either_boundary():
    """Regression: the boundary class must match both a stored sub-namespace
    path and a stored direct-key path under the searched namespace."""
    q = queries.search_prefix("users")
    pattern_start = '$p like "^users'
    pattern_end = '.*"'
    assert pattern_start in q
    assert pattern_end in q
    # Build the same regex as TypeQL would see (after unescaping the literal)
    # and confirm it matches both kinds of stored paths.
    sub_ns_path = encode_path(("users", "alice"), "k")
    direct_path = encode_path(("users",), "k")
    regex = re.compile(f"^users[{re.escape(NS_SEP)}{re.escape(NS_KEY_SEP)}].*")
    assert regex.match(sub_ns_path)
    assert regex.match(direct_path)
    # And does not match a partial-segment neighbor.
    assert not regex.match(encode_path(("users_archive",), "k"))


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
