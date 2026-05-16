"""Async wrapper around `TypeDBStore`.

The TypeDB Python driver is synchronous-only. `AsyncTypeDBStore` offloads each
operation to a thread via `asyncio.to_thread`. The driver does I/O over gRPC
(releases the GIL) so this gives real concurrency.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

from langgraph.store.base import BaseStore, Op, Result

from langgraph_store_typedb.store import TypeDBStore


class AsyncTypeDBStore(BaseStore):
    """Thread-offload async wrapper around a sync `TypeDBStore`."""

    supports_ttl = False

    def __init__(self, sync_store: TypeDBStore) -> None:
        self._s = sync_store

    def batch(self, ops: Iterable[Op]) -> list[Result]:
        return self._s.batch(ops)

    async def abatch(self, ops: Iterable[Op]) -> list[Result]:
        ops_list = list(ops)
        return await asyncio.to_thread(self._s.batch, ops_list)


__all__ = ["AsyncTypeDBStore"]
