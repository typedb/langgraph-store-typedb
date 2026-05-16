"""Integration: smoke-test AsyncTypeDBStore."""

from __future__ import annotations

import pytest

from langgraph_store_typedb import AsyncTypeDBStore


@pytest.mark.asyncio
async def test_aput_aget_roundtrip(store):
    astore = AsyncTypeDBStore(store)
    await astore.aput(("users", "alice"), "pref", {"theme": "dark"})
    item = await astore.aget(("users", "alice"), "pref")
    assert item is not None
    assert item.value == {"theme": "dark"}


@pytest.mark.asyncio
async def test_adelete(store):
    astore = AsyncTypeDBStore(store)
    await astore.aput(("docs",), "k", {"v": 1})
    await astore.adelete(("docs",), "k")
    assert await astore.aget(("docs",), "k") is None
