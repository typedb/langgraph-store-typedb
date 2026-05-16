"""Integration: parallel writes and commit-conflict retry."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed


def test_parallel_writes_to_distinct_keys(store):
    n = 10
    with ThreadPoolExecutor(max_workers=n) as pool:
        futures = [
            pool.submit(store.put, ("docs",), f"k{i}", {"i": i}) for i in range(n)
        ]
        for f in as_completed(futures):
            f.result()

    for i in range(n):
        item = store.get(("docs",), f"k{i}")
        assert item is not None
        assert item.value == {"i": i}


def test_racing_writes_same_key_one_wins(store):
    """Two threads racing on the same key — both must complete without raising
    (the store retries once on commit conflict)."""
    errors: list[BaseException] = []

    def writer(value: int) -> None:
        try:
            store.put(("docs",), "shared", {"v": value})
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(writer, v) for v in (1, 2)]
        for f in as_completed(futures):
            f.result()

    assert errors == []
    item = store.get(("docs",), "shared")
    assert item is not None
    assert item.value["v"] in (1, 2)
