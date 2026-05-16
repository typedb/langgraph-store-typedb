"""Integration: basic put/get/delete round-trip against a real TypeDB."""

from __future__ import annotations

import time


def test_put_then_get_returns_same_value(store):
    store.put(("users", "alice"), "pref-1", {"theme": "dark"})
    item = store.get(("users", "alice"), "pref-1")
    assert item is not None
    assert item.value == {"theme": "dark"}
    assert item.key == "pref-1"
    assert item.namespace == ("users", "alice")


def test_get_missing_returns_none(store):
    assert store.get(("users", "nobody"), "x") is None


def test_delete_removes_item(store):
    store.put(("docs",), "k", {"v": 1})
    store.delete(("docs",), "k")
    assert store.get(("docs",), "k") is None


def test_delete_missing_is_noop(store):
    # must not raise
    store.delete(("docs",), "absent")


def test_update_preserves_created_at_and_advances_updated_at(store):
    store.put(("docs",), "k", {"v": 1})
    first = store.get(("docs",), "k")
    assert first is not None
    time.sleep(0.01)
    store.put(("docs",), "k", {"v": 2})
    second = store.get(("docs",), "k")
    assert second is not None
    assert second.value == {"v": 2}
    assert second.created_at == first.created_at
    assert second.updated_at >= first.updated_at


def test_put_none_value_deletes(store):
    from langgraph.store.base import PutOp

    store.put(("docs",), "k", {"v": 1})
    # batch interface allows None — store.put doesn't (typed dict[str, Any])
    store.batch([PutOp(("docs",), "k", None)])
    assert store.get(("docs",), "k") is None
