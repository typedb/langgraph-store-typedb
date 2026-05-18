"""Pure TypeQL query string builders.

Each function returns a TypeQL query as a string. The functions are deliberately
free of TypeDB driver imports so that they can be unit-tested without a server.
"""

from __future__ import annotations

import re
from datetime import datetime

from langgraph_store_typedb.serialization import (
    NS_KEY_SEP,
    NS_SEP,
    escape_tql_regex,
    escape_tql_string,
)

# Regex character class matching either separator that can follow a namespace
# prefix in a stored path: NS_SEP (deeper sub-namespace) or NS_KEY_SEP (key
# directly under the prefix). Doubly-escaped for embedding in a TypeQL string
# literal.
_NS_BOUNDARY_LIKE = escape_tql_string(
    f"[{re.escape(NS_SEP)}{re.escape(NS_KEY_SEP)}]"
)


def _dt(dt: datetime) -> str:
    """Render a `datetime` as a TypeQL datetime literal (no quotes)."""
    return dt.isoformat()


def get_by_path(path: str) -> str:
    p = escape_tql_string(path)
    return (
        "match\n"
        f'  $m isa memory, has namespace_path "{p}",\n'
        "    has mem_key $k,\n"
        "    has value_json $v,\n"
        "    has created_at $c,\n"
        "    has updated_at $u;\n"
        'fetch { "k": $k, "v": $v, "c": $c, "u": $u };'
    )


def fetch_created_at(path: str) -> str:
    p = escape_tql_string(path)
    return (
        "match\n"
        f'  $m isa memory, has namespace_path "{p}", has created_at $c;\n'
        'fetch { "c": $c };'
    )


def delete_by_path(path: str) -> str:
    p = escape_tql_string(path)
    return (
        "match\n"
        f'  $m isa memory, has namespace_path "{p}";\n'
        "delete $m;"
    )


def upsert(
    *,
    path: str,
    namespace_depth: int,
    key: str,
    value_json: str,
    created_at: datetime,
    updated_at: datetime,
) -> str:
    """Build the delete-then-insert TypeQL for an upsert in one WRITE txn."""
    p = escape_tql_string(path)
    k = escape_tql_string(key)
    v = escape_tql_string(value_json)
    c = _dt(created_at)
    u = _dt(updated_at)
    return (
        "match\n"
        f'  $m isa memory, has namespace_path "{p}";\n'
        "delete $m;\n"
        "insert\n"
        "  $new isa memory,\n"
        f'    has namespace_path "{p}",\n'
        f"    has ns_depth {namespace_depth},\n"
        f'    has mem_key "{k}",\n'
        f'    has value_json "{v}",\n'
        f"    has created_at {c},\n"
        f"    has updated_at {u};"
    )


def insert_only(
    *,
    path: str,
    namespace_depth: int,
    key: str,
    value_json: str,
    created_at: datetime,
    updated_at: datetime,
) -> str:
    """Build the insert-only TypeQL used when no existing row is known."""
    p = escape_tql_string(path)
    k = escape_tql_string(key)
    v = escape_tql_string(value_json)
    c = _dt(created_at)
    u = _dt(updated_at)
    return (
        "insert\n"
        "  $new isa memory,\n"
        f'    has namespace_path "{p}",\n'
        f"    has ns_depth {namespace_depth},\n"
        f'    has mem_key "{k}",\n'
        f'    has value_json "{v}",\n'
        f"    has created_at {c},\n"
        f"    has updated_at {u};"
    )


def search_prefix(prefix_encoded: str) -> str:
    """Build a prefix-scan query.

    `prefix_encoded` is the encoded namespace string. Empty string means "any" —
    that case is handled by skipping the regex predicate.
    """
    if prefix_encoded == "":
        return (
            "match\n"
            "  $m isa memory,\n"
            "    has namespace_path $p,\n"
            "    has mem_key $k,\n"
            "    has value_json $v,\n"
            "    has ns_depth $d,\n"
            "    has created_at $c,\n"
            "    has updated_at $u;\n"
            'fetch { "p": $p, "k": $k, "v": $v, "c": $c, "u": $u };'
        )
    pattern = f"^{escape_tql_regex(prefix_encoded)}{_NS_BOUNDARY_LIKE}.*"
    return (
        "match\n"
        "  $m isa memory,\n"
        "    has namespace_path $p,\n"
        "    has mem_key $k,\n"
        "    has value_json $v,\n"
        "    has ns_depth $d,\n"
        "    has created_at $c,\n"
        "    has updated_at $u;\n"
        f'  $p like "{pattern}";\n'
        'fetch { "p": $p, "k": $k, "v": $v, "c": $c, "u": $u };'
    )


def list_paths(
    *,
    prefix_encoded: str | None,
    suffix_encoded: str | None,
    max_depth: int | None,
) -> str:
    """Build a query that returns all `namespace_path` strings matching the filters."""
    constraints = []
    if prefix_encoded:
        constraints.append(f'$p like "^{escape_tql_regex(prefix_encoded)}.*";')
    if suffix_encoded:
        constraints.append(f'$p like ".*{escape_tql_regex(suffix_encoded)}.*";')
    if max_depth is not None:
        constraints.append(f"$d <= {max_depth};")
    constraint_block = "\n  ".join(constraints)
    constraint_line = f"\n  {constraint_block}" if constraint_block else ""
    return (
        "match\n"
        "  $m isa memory, has namespace_path $p, has ns_depth $d;"
        f"{constraint_line}\n"
        'fetch { "p": $p, "d": $d };'
    )
