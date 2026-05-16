"""Integration: list_namespaces with prefix/suffix/max_depth."""

from __future__ import annotations


def _seed(store):
    store.put(("a", "b", "c"), "k", {"v": 1})
    store.put(("a", "b", "d", "e"), "k", {"v": 2})
    store.put(("a", "b", "d", "i"), "k", {"v": 3})
    store.put(("a", "b", "f"), "k", {"v": 4})
    store.put(("a", "c", "f"), "k", {"v": 5})


def test_prefix_only(store):
    _seed(store)
    result = store.list_namespaces(prefix=("a", "b"), limit=100)
    assert ("a", "b", "c") in result
    assert ("a", "b", "f") in result
    assert ("a", "c", "f") not in result


def test_max_depth_truncates(store):
    _seed(store)
    result = store.list_namespaces(prefix=("a", "b"), max_depth=3, limit=100)
    expected = {("a", "b", "c"), ("a", "b", "d"), ("a", "b", "f")}
    assert set(result) == expected


def test_suffix_only(store):
    _seed(store)
    result = store.list_namespaces(suffix=("f",), limit=100)
    assert set(result) == {("a", "b", "f"), ("a", "c", "f")}


def test_prefix_and_suffix(store):
    _seed(store)
    result = store.list_namespaces(prefix=("a",), suffix=("f",), limit=100)
    assert set(result) == {("a", "b", "f"), ("a", "c", "f")}


def test_dedup(store):
    # two items in same namespace -> one namespace result
    store.put(("x", "y"), "k1", {"v": 1})
    store.put(("x", "y"), "k2", {"v": 2})
    result = store.list_namespaces(prefix=("x",), limit=100)
    assert result == [("x", "y")]
