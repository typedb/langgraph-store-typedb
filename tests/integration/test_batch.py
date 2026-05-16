"""Integration: mixed-op batch returns results in input order."""

from __future__ import annotations

from langgraph.store.base import GetOp, PutOp, SearchOp


def test_mixed_batch(store):
    store.put(("docs",), "existing", {"v": 0})

    ops = [
        PutOp(("docs",), "new", {"v": 1}),
        GetOp(("docs",), "existing"),
        SearchOp(("docs",), filter=None, limit=10, offset=0, query=None),
    ]
    results = store.batch(ops)

    assert results[0] is None  # put returns None
    assert results[1] is not None and results[1].value == {"v": 0}
    assert isinstance(results[2], list)
    assert {it.key for it in results[2]} == {"existing", "new"}
