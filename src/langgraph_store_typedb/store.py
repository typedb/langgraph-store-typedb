"""Synchronous `TypeDBStore` — the primary implementation."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from langgraph.store.base import (
    BaseStore,
    GetOp,
    Item,
    ListNamespacesOp,
    MatchCondition,
    Op,
    PutOp,
    Result,
    SearchItem,
    SearchOp,
    _validate_namespace,
)

from langgraph_store_typedb import queries
from langgraph_store_typedb.errors import ConflictError
from langgraph_store_typedb.schema import apply_schema
from langgraph_store_typedb.serialization import (
    decode_path,
    decode_value,
    encode_namespace,
    encode_path,
    encode_value,
)

if TYPE_CHECKING:
    from typedb.driver import Driver


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _is_conflict_exception(exc: BaseException) -> bool:
    """Best-effort detection of a TypeDB commit-conflict.

    The driver raises `TypeDBDriverException`; the exact subclass / code for a
    commit-conflict is not part of the stable public API. We match on the
    class name and message substring to stay resilient across patch versions.
    """
    name = type(exc).__name__
    if "TypeDB" not in name:
        return False
    msg = str(exc).lower()
    return any(s in msg for s in ("conflict", "concurrent", "retry", "isolation"))


def _row_value(row: Any, key: str) -> Any:
    """Extract a value from a fetched concept document.

    Documents come back as JSON-shaped dicts; the exact wrapping (e.g. a
    `{"value": ...}` envelope around scalars) varies. Unwrap defensively.
    """
    val = row[key]
    if isinstance(val, dict) and "value" in val and len(val) == 1:
        return val["value"]
    return val


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"expected datetime or str, got {type(value).__name__}")


class TypeDBStore(BaseStore):
    """LangGraph `BaseStore` backed by a TypeDB 3.x database.

    The store does not own the driver lifecycle — the caller closes the driver.
    Transactions are short-lived (one per operation).
    """

    supports_ttl = False

    def __init__(
        self,
        driver: Driver,
        database: str,
        *,
        retry_on_conflict: int = 1,
    ) -> None:
        self._driver = driver
        self._db = database
        self._retry_on_conflict = retry_on_conflict

    # ------------------------------------------------------------------ setup

    def ensure_database(self) -> None:
        """Create the database if it does not exist. Idempotent."""
        dbs = self._driver.databases
        if not dbs.contains(self._db):
            dbs.create(self._db)

    def ensure_schema(self) -> None:
        """Apply the bundled schema. Safe to call once after `ensure_database`."""
        apply_schema(self._driver, self._db)

    # ------------------------------------------------------------------ batch

    def batch(self, ops: Iterable[Op]) -> list[Result]:
        results: list[Result] = []
        for op in ops:
            if isinstance(op, GetOp):
                results.append(self._do_get(op))
            elif isinstance(op, PutOp):
                self._do_put(op)
                results.append(None)
            elif isinstance(op, SearchOp):
                results.append(self._do_search(op))
            elif isinstance(op, ListNamespacesOp):
                results.append(self._do_list_namespaces(op))
            else:
                raise TypeError(f"unsupported op type: {type(op).__name__}")
        return results

    async def abatch(self, ops: Iterable[Op]) -> list[Result]:
        ops_list = list(ops)
        return await asyncio.to_thread(self.batch, ops_list)

    # ------------------------------------------------------------------ ops

    def _do_get(self, op: GetOp) -> Item | None:
        _validate_namespace(op.namespace)
        path = encode_path(op.namespace, op.key)
        from typedb.driver import TransactionType

        with self._driver.transaction(self._db, TransactionType.READ) as tx:
            result = tx.query(queries.get_by_path(path)).resolve()
            rows = list(result.as_concept_documents())
        if not rows:
            return None
        row = rows[0]
        return Item(
            value=decode_value(_row_value(row, "v")),
            key=_row_value(row, "k"),
            namespace=op.namespace,
            created_at=_parse_datetime(_row_value(row, "c")),
            updated_at=_parse_datetime(_row_value(row, "u")),
        )

    def _do_put(self, op: PutOp) -> None:
        _validate_namespace(op.namespace)
        if op.index not in (None, False):
            raise NotImplementedError(
                "index= with field paths is not supported in v0.1; "
                "TypeDBStore does not provide semantic indexing."
            )
        path = encode_path(op.namespace, op.key)
        if op.value is None:
            self._delete_path(path)
            return
        self._upsert(path, op.namespace, op.key, op.value)

    def _delete_path(self, path: str) -> None:
        from typedb.driver import TransactionType

        with self._driver.transaction(self._db, TransactionType.WRITE) as tx:
            tx.query(queries.delete_by_path(path)).resolve()
            tx.commit()

    def _upsert(
        self,
        path: str,
        namespace: tuple[str, ...],
        key: str,
        value: dict[str, Any],
    ) -> None:
        from typedb.driver import TransactionType

        value_json = encode_value(value)
        depth = len(namespace)
        last_exc: BaseException | None = None
        for attempt in range(self._retry_on_conflict + 1):
            now = _utcnow()
            existing_created = self._fetch_created_at(path)
            created_at = existing_created if existing_created is not None else now
            try:
                with self._driver.transaction(self._db, TransactionType.WRITE) as tx:
                    # Delete and insert are issued as separate statements within
                    # one transaction. A combined `match … delete … insert …`
                    # pipeline would tie the insert's execution to the match
                    # stream, so a first-time put (zero matches) would silently
                    # insert nothing.
                    tx.query(queries.delete_by_path(path)).resolve()
                    tx.query(
                        queries.insert_only(
                            path=path,
                            namespace_depth=depth,
                            key=key,
                            value_json=value_json,
                            created_at=created_at,
                            updated_at=now,
                        )
                    ).resolve()
                    tx.commit()
                return
            except Exception as exc:  # noqa: BLE001 - re-raised below
                if _is_conflict_exception(exc) and attempt < self._retry_on_conflict:
                    last_exc = exc
                    continue
                if _is_conflict_exception(exc):
                    raise ConflictError(
                        f"upsert failed after {attempt + 1} attempts: {exc}"
                    ) from exc
                raise
        if last_exc is not None:  # pragma: no cover - defensive
            raise ConflictError(str(last_exc)) from last_exc

    def _fetch_created_at(self, path: str) -> datetime | None:
        from typedb.driver import TransactionType

        with self._driver.transaction(self._db, TransactionType.READ) as tx:
            result = tx.query(queries.fetch_created_at(path)).resolve()
            rows = list(result.as_concept_documents())
        if not rows:
            return None
        return _parse_datetime(_row_value(rows[0], "c"))

    def _do_search(self, op: SearchOp) -> list[SearchItem]:
        if op.query is not None:
            raise NotImplementedError(
                "semantic search is not supported in v0.1; pass filter= instead"
            )
        from typedb.driver import TransactionType

        prefix_encoded = encode_namespace(op.namespace_prefix)
        with self._driver.transaction(self._db, TransactionType.READ) as tx:
            result = tx.query(queries.search_prefix(prefix_encoded)).resolve()
            rows = list(result.as_concept_documents())

        items: list[SearchItem] = []
        for row in rows:
            path = _row_value(row, "p")
            namespace, key = decode_path(path)
            try:
                value = decode_value(_row_value(row, "v"))
            except json.JSONDecodeError:
                continue
            if op.filter and not _matches_filter(value, op.filter):
                continue
            items.append(
                SearchItem(
                    namespace=namespace,
                    key=key,
                    value=value,
                    created_at=_parse_datetime(_row_value(row, "c")),
                    updated_at=_parse_datetime(_row_value(row, "u")),
                    score=None,
                )
            )

        items.sort(key=lambda it: (it.namespace, it.key))
        start = op.offset
        end = op.offset + op.limit
        return items[start:end]

    def _do_list_namespaces(self, op: ListNamespacesOp) -> list[tuple[str, ...]]:
        prefix_path, suffix_path = _split_match_conditions(op.match_conditions)
        prefix_encoded = encode_namespace(prefix_path) if prefix_path else None
        suffix_encoded = encode_namespace(suffix_path) if suffix_path else None

        from typedb.driver import TransactionType

        with self._driver.transaction(self._db, TransactionType.READ) as tx:
            result = tx.query(
                queries.list_paths(
                    prefix_encoded=prefix_encoded,
                    suffix_encoded=suffix_encoded,
                    max_depth=op.max_depth,
                )
            ).resolve()
            rows = list(result.as_concept_documents())

        seen: set[tuple[str, ...]] = set()
        for row in rows:
            namespace, _ = decode_path(_row_value(row, "p"))
            if op.max_depth is not None and len(namespace) > op.max_depth:
                namespace = namespace[: op.max_depth]
            if prefix_path and not _starts_with(namespace, prefix_path):
                continue
            if suffix_path and not _ends_with(namespace, suffix_path):
                continue
            seen.add(namespace)

        ordered = sorted(seen)
        start = op.offset
        end = op.offset + op.limit
        return ordered[start:end]


# ---------------------------------------------------------------- helpers


def _matches_filter(value: dict[str, Any], filter_: dict[str, Any]) -> bool:
    """Exact-match top-level filter. Operator dicts ($gt, …) are deferred to v0.2."""
    for k, v in filter_.items():
        if isinstance(v, dict):
            raise NotImplementedError(
                "operator filters ($gt, $lt, $contains, …) are not supported in v0.1"
            )
        if value.get(k) != v:
            return False
    return True


def _split_match_conditions(
    conditions: tuple[MatchCondition, ...] | None,
) -> tuple[tuple[str, ...] | None, tuple[str, ...] | None]:
    """Extract the (prefix, suffix) plain paths from match conditions.

    Wildcards (`*` in any segment) raise `NotImplementedError`.
    """
    prefix_path: tuple[str, ...] | None = None
    suffix_path: tuple[str, ...] | None = None
    if not conditions:
        return prefix_path, suffix_path
    for cond in conditions:
        if any(seg == "*" for seg in cond.path):
            raise NotImplementedError(
                "wildcard '*' in list_namespaces paths is not supported in v0.1"
            )
        path = cast(tuple[str, ...], tuple(cond.path))
        if cond.match_type == "prefix":
            prefix_path = path
        elif cond.match_type == "suffix":
            suffix_path = path
        else:
            raise ValueError(f"unknown match_type: {cond.match_type!r}")
    return prefix_path, suffix_path


def _starts_with(ns: tuple[str, ...], prefix: tuple[str, ...]) -> bool:
    return len(ns) >= len(prefix) and ns[: len(prefix)] == prefix


def _ends_with(ns: tuple[str, ...], suffix: tuple[str, ...]) -> bool:
    return len(ns) >= len(suffix) and ns[-len(suffix) :] == suffix


__all__ = ["TypeDBStore"]
