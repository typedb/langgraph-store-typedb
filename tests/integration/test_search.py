"""Integration: search by prefix and filter."""

from __future__ import annotations


def test_prefix_includes_matching_excludes_others(store):
    store.put(("users", "alice"), "k1", {"v": 1})
    store.put(("users", "bob"), "k2", {"v": 2})
    store.put(("orgs", "acme"), "k3", {"v": 3})

    results = store.search(("users",), limit=100)
    namespaces = {r.namespace for r in results}
    assert namespaces == {("users", "alice"), ("users", "bob")}


def test_empty_prefix_returns_all(store):
    store.put(("a",), "1", {"v": 1})
    store.put(("b",), "2", {"v": 2})
    results = store.search((), limit=100)
    assert len(results) == 2


def test_filter_exact_match(store):
    store.put(("docs",), "k1", {"type": "article", "v": 1})
    store.put(("docs",), "k2", {"type": "report", "v": 2})

    results = store.search(("docs",), filter={"type": "article"}, limit=100)
    assert len(results) == 1
    assert results[0].value["v"] == 1


def test_limit_and_offset(store):
    for i in range(5):
        store.put(("docs",), f"k{i}", {"i": i})

    page1 = store.search(("docs",), limit=2, offset=0)
    page2 = store.search(("docs",), limit=2, offset=2)
    assert len(page1) == 2
    assert len(page2) == 2
    assert {it.key for it in page1}.isdisjoint({it.key for it in page2})


def test_prefix_does_not_match_partial_segment(store):
    """Encoded prefix uses NS_SEP boundary so 'users' must not match 'users_archive'."""
    store.put(("users", "alice"), "k", {"v": 1})
    store.put(("users_archive", "alice"), "k", {"v": 2})

    results = store.search(("users",), limit=100)
    namespaces = {r.namespace for r in results}
    assert namespaces == {("users", "alice")}
