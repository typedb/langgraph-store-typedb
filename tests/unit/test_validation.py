"""Unit tests for namespace validation and v0.1 NotImplementedError surfaces.

These exercise our error paths without needing a TypeDB server. We stub the
driver with a `Mock` that fails loudly if anything tries to use it.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from langgraph.store.base import InvalidNamespaceError

from langgraph_store_typedb import TypeDBStore


def _store_with_stub() -> TypeDBStore:
    driver = MagicMock(name="driver")
    # If a test accidentally hits the driver, surface it as a clear test failure
    driver.transaction.side_effect = AssertionError(
        "should not have touched the driver"
    )
    return TypeDBStore(driver, database="test")


def test_get_empty_namespace_raises():
    store = _store_with_stub()
    with pytest.raises(InvalidNamespaceError):
        store.get((), "k")


def test_get_namespace_with_period_raises():
    store = _store_with_stub()
    with pytest.raises(InvalidNamespaceError):
        store.get(("a.b",), "k")


def test_put_langgraph_root_namespace_raises():
    store = _store_with_stub()
    with pytest.raises(InvalidNamespaceError):
        store.put(("langgraph", "sub"), "k", {"v": 1})


def test_search_with_query_raises_not_implemented():
    store = _store_with_stub()
    with pytest.raises(NotImplementedError):
        store.search((), query="hello")


def test_put_with_index_field_list_raises_not_implemented():
    store = _store_with_stub()
    with pytest.raises(NotImplementedError):
        store.put(("docs",), "k", {"v": 1}, index=["v"])


def test_list_namespaces_with_wildcard_raises_not_implemented():
    store = _store_with_stub()
    with pytest.raises(NotImplementedError):
        store.list_namespaces(prefix=("users", "*"))
