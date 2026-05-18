# langgraph-store-typedb — Design

A LangGraph `BaseStore` implementation backed by TypeDB 3.x.

## Constraints (agreed)

- **Python only** (no TS).
- **TypeDB 3.x only** (no 2.x). PyPI package: `typedb-driver` (≥ 3.8).
- **Opaque-blob storage**: LangGraph values stored as JSON strings on a single entity type, keyed by `(namespace, key)`. No typed schema for memory contents in v1.
- **No vector / semantic search** in v1. `BaseStore.search(query=...)` with a natural-language query raises `NotImplementedError`. Filter-based search only.
- **Build system: Poetry** (`poetry-core` backend), matching the existing `hello-langgraph` poc.

## Research findings

- **PyPI package:** `typedb-driver`. Stable: **3.8.1** (Feb 2026); pre-release 3.8.2rc0. Python 3.9+ wheels.
- **TypeDB 3.x driver API:** sessions removed. `TypeDB.driver(addr, Credentials(...), DriverOptions(...))`; transactions opened directly as `driver.transaction(db, TransactionType.{READ,WRITE,SCHEMA})`. Queries: `tx.query("...").resolve()` → iterate `.as_concept_rows()` / `.as_concept_documents()`. `tx.commit()` on writes.
- **Driver is synchronous-only** (no async API).
- **Concurrency:** thread-safe driver; snapshot isolation + optimistic concurrency. Write txns may fail at commit under contention — must retry.
- **`BaseStore` signatures (langgraph main):**
  - `namespace: tuple[str, ...]` — non-empty strings, no periods, not starting with `"langgraph"`. Validation raises `InvalidNamespaceError`.
  - `Item(value: dict, key: str, namespace: tuple[str,...], created_at: datetime, updated_at: datetime)`; `SearchItem` adds `score: float | None`.
  - Sync ops: `get / put / delete / search / list_namespaces / batch`. Async equivalents: `a*`. Non-overridden methods dispatch through `batch()` / `abatch()` — so **implementing `batch` is mandatory** and the rest can come for free.

---

## A. Repo layout

`src/` layout, single top-level package. Schema is a static `.tql` resource shipped with the package.

```
langgraph-store-typedb/
├── pyproject.toml
├── README.md
├── LICENSE                          # MIT
├── DESIGN.md                        # this file
├── .gitignore
├── .python-version                  # 3.11
├── src/
│   └── langgraph_store_typedb/
│       ├── __init__.py              # re-exports TypeDBStore, AsyncTypeDBStore
│       ├── store.py                 # TypeDBStore (sync)
│       ├── async_store.py           # AsyncTypeDBStore (wraps sync via asyncio.to_thread)
│       ├── schema.py                # apply_schema(driver, db_name) helper
│       ├── queries.py               # TypeQL query string builders (pure functions)
│       ├── serialization.py         # namespace <-> string, value <-> json
│       ├── errors.py                # TypeDBStoreError, ConflictError, etc.
│       ├── _types.py                # internal type aliases
│       └── resources/
│           └── schema.tql           # the schema definition (loaded via importlib.resources)
├── tests/
│   ├── conftest.py                  # testcontainers fixture, driver fixture
│   ├── unit/
│   │   ├── test_serialization.py    # namespace encoding, JSON round-trip
│   │   └── test_query_builders.py   # query string assertions, no TypeDB
│   └── integration/
│       ├── test_roundtrip.py        # put/get/delete
│       ├── test_search.py           # prefix + filter
│       ├── test_list_namespaces.py  # prefix/suffix/max_depth
│       ├── test_batch.py            # mixed-op batch
│       └── test_concurrency.py      # parallel writes, commit-conflict retry
└── examples/
    └── hello_memory.py              # end-to-end LangGraph agent with TypeDBStore
```

---

## B. Packaging (Poetry)

- **Python floor:** `>=3.11,<3.13`. A library should not pin exactly the way `hello-langgraph` does (`=3.11.8`) — that's an app-level pin.
- **Build backend:** `poetry-core>=2.0.0,<3.0.0`.
- **Metadata in `[project]`** (PEP 621), dev deps in `[tool.poetry.group.dev.dependencies]` — same shape as `hello-langgraph`.
- **Do NOT set `package-mode = false`.** `hello-langgraph` sets that because it's an app; this is a library.

```toml
[project]
name = "langgraph-store-typedb"
version = "0.1.0"
description = "LangGraph BaseStore implementation backed by TypeDB 3.x"
authors = [
    {name = "Ganeshwara Hananda", email = "ganesh@typedb.com"}
]
readme = "README.md"
license = "MIT"
requires-python = ">=3.11,<3.13"
dependencies = [
    "langgraph (>=1.1,<2.0.0)",
    "typedb-driver (>=3.8,<4.0.0)"
]

[tool.poetry.group.dev.dependencies]
pytest = ">=8.0.0,<10.0.0"
pytest-asyncio = ">=0.23"
testcontainers = ">=4.7"
ruff = ">=0.6"
mypy = ">=1.10"

[build-system]
requires = ["poetry-core>=2.0.0,<3.0.0"]
build-backend = "poetry.core.masonry.api"

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

**User-facing API:**

```python
pip install langgraph-store-typedb
```

```python
from langgraph_store_typedb import TypeDBStore
from typedb.driver import TypeDB, Credentials, DriverOptions, DriverTlsConfig

driver = TypeDB.driver(
    "localhost:1729",
    Credentials("admin", "password"),
    DriverOptions(DriverTlsConfig.disabled()),
)
store = TypeDBStore(driver, database="langgraph_memory")
store.ensure_database()
store.ensure_schema()
store.put(("users", "alice"), "pref-1", {"theme": "dark"})
```

---

## C. TypeDB schema (opaque-blob)

`src/langgraph_store_typedb/resources/schema.tql`:

```
define
  entity memory,
    owns namespace_path @key,
    owns ns_depth,
    owns mem_key,
    owns value_json,
    owns created_at,
    owns updated_at;

  attribute namespace_path, value string;
  attribute ns_depth, value integer;
  attribute mem_key, value string;
  attribute value_json, value string;
  attribute created_at, value datetime;
  attribute updated_at, value datetime;
```

### Namespace encoding

`namespace_path` is the joined string `NS_SEP.join(namespace) + NS_KEY_SEP + key`, where:

- `NS_SEP = "\x1f"` (ASCII Unit Separator)
- `NS_KEY_SEP = "\x1e"` (ASCII Record Separator)

Both characters are forbidden in valid LangGraph namespace segments and keys (which restrict to printable, non-period strings), so collisions are impossible.

`@key` on `namespace_path` enforces `(namespace, key)` uniqueness. `ns_depth = len(namespace)` is denormalized for cheap `max_depth` filtering and `list_namespaces`.

### Tradeoff explicitly cut from v0.1

Wildcard `*` in `list_namespaces` paths (e.g. `("users", "*", "prefs")`) would require per-segment attributes with positional ordering. That complexity is deferred to v0.2. v0.1 supports only plain prefix/suffix on `MatchCondition` paths; a `*` in any segment raises `NotImplementedError`.

---

## D. `BaseStore` method-by-method mapping

All queries run inside `driver.transaction(self._db, TransactionType.{READ,WRITE})`. Writes commit at end.

### Encoding helpers (`serialization.py`)

```python
NS_SEP = "\x1f"
NS_KEY_SEP = "\x1e"

def encode_path(ns: tuple[str, ...], key: str) -> str:
    return NS_SEP.join(ns) + NS_KEY_SEP + key

def decode_path(path: str) -> tuple[tuple[str, ...], str]:
    ns_str, _, key = path.partition(NS_KEY_SEP)
    return tuple(ns_str.split(NS_SEP)) if ns_str else (), key

def encode_namespace(ns: tuple[str, ...]) -> str:
    return NS_SEP.join(ns)
```

`value` (a `dict[str, Any]`) is serialized as `json.dumps(value, sort_keys=True, separators=(",", ":"))`.

### `get(namespace, key) -> Item | None`

READ txn:

```
match
  $m isa memory,
    has namespace_path "<encoded_path>",
    has mem_key $k,
    has value_json $v,
    has created_at $c,
    has updated_at $u;
fetch { "k": $k, "v": $v, "c": $c, "u": $u };
```

Zero rows → `None`; otherwise build `Item`. `refresh_ttl` accepted and ignored in v0.1.

### `put(namespace, key, value, index=None, *, ttl=NOT_PROVIDED)`

- If `value is None` → delete (per `PutOp` semantics).
- `index` arg accepted; **non-`False` raises `NotImplementedError`** in v0.1 (no indexing). `False` / `None` are accepted no-ops.
- `ttl` accepted and ignored.

TypeDB has no upsert. Use **delete-then-insert as two separate statements in a single WRITE transaction** to be atomic at commit:

1. READ txn: fetch existing `created_at` for the path. Close.
2. WRITE txn — issue both statements, then commit:
   ```
   match $m isa memory, has namespace_path "<path>"; delete $m;
   ```
   ```
   insert
     $new isa memory,
       has namespace_path "<path>",
       has ns_depth <depth>,
       has mem_key "<key>",
       has value_json "<json_escaped>",
       has created_at <existing_or_now_iso>,
       has updated_at <now_iso>;
   ```
3. Commit. On commit conflict, **retry once** with a fresh read of `created_at`. Surface `ConflictError` after second failure.

The `match … delete` silently no-ops if no match. The `insert` is run as a
separate statement so it executes unconditionally — combining them into one
`match … delete … insert …` pipeline would tie the insert's execution to the
(possibly empty) match stream and silently no-op on first put.

### `delete(namespace, key)`

WRITE txn, commit:

```
match $m isa memory, has namespace_path "<encoded_path>";
delete $m;
```

No-op if absent — matches `BaseStore.delete` semantics.

### `search(namespace_prefix, *, query=None, filter=None, limit=10, offset=0, refresh_ttl=None)`

- If `query is not None` → raise `NotImplementedError("semantic search not supported in v0.1; pass filter= instead")`.
- Prefix scan with regex on `namespace_path`:

  ```
  match
    $m isa memory,
      has namespace_path $p,
      has mem_key $k,
      has value_json $v,
      has ns_depth $d,
      has created_at $c,
      has updated_at $u;
    $p like "^<escaped_prefix><NS_SEP>.*";
  fetch { "p": $p, "k": $k, "v": $v, "c": $c, "u": $u };
  ```

  Encoded prefix is `NS_SEP.join(namespace_prefix) + NS_SEP` so `("users",)` matches `users\x1f...` but not `users_archive\x1f...`. Empty prefix `()` matches everything.

- **`filter` dict** applied client-side after `json.loads(value_json)`. Exact match on top-level keys only in v0.1; operator dicts (`$gt`, `$contains`, …) deferred to v0.2.
- **`limit` / `offset`** are applied client-side after filter. To avoid under-filling pages, fetch up to `(offset + limit) * 4` raw rows from TypeDB, filter, then slice. Documented limitation.
- `score` always `None`.

### `list_namespaces(*, prefix=None, suffix=None, max_depth=None, limit=100, offset=0)`

- **Wildcards (`*`) in prefix/suffix not supported in v0.1** — raise `NotImplementedError` if any segment equals `"*"`.
- Plain prefix/suffix matching:

  ```
  match
    $m isa memory, has namespace_path $p, has ns_depth $d;
    $p like "^<escaped_prefix>...";        # if prefix
    $p like ".*<escaped_suffix>...";        # if suffix
    $d <= <max_depth>;                      # if max_depth
  fetch { "p": $p };
  ```

- Python-side: parse each `namespace_path` via `decode_path`, take the namespace tuple, dedupe (`set`), sort, apply `offset` / `limit`.

### `batch(ops)`

v0.1: iterate `ops`, dispatch each to its corresponding method, collect results. **No transactional grouping across ops** — each op gets its own txn. This satisfies `BaseStore`'s contract (no atomicity required across batch elements) and avoids merging potentially-conflicting writes.

Grouping reads/writes into shared txns deferred to v0.2.

---

## E. Sync vs async

- TypeDB Python driver is **synchronous-only**.
- **`TypeDBStore` (sync) is the primary implementation.**
- **`AsyncTypeDBStore` wraps the sync store** using `asyncio.to_thread`:

  ```python
  class AsyncTypeDBStore(AsyncBaseStore):
      def __init__(self, sync_store: TypeDBStore):
          self._s = sync_store
      async def abatch(self, ops):
          return await asyncio.to_thread(self._s.batch, ops)
      # all aget/aput/adelete/asearch/alist_namespaces dispatch through abatch
  ```

  The driver does I/O over gRPC (releases the GIL) so `to_thread` gives real concurrency. Documented as a thread-offload wrapper, not native async.

Both ship in v0.1.

---

## F. Connection management

**User supplies the driver.** The store does not own its lifecycle.

```python
class TypeDBStore(BaseStore):
    def __init__(
        self,
        driver: "Driver",
        database: str,
        *,
        retry_on_conflict: int = 1,
    ):
        self._driver = driver
        self._db = database
        self._retry_on_conflict = retry_on_conflict

    def ensure_database(self) -> None: ...   # idempotent
    def ensure_schema(self) -> None: ...     # idempotent
```

- **No driver lifecycle management** — user closes the driver.
- **Transaction-per-operation.** Short-lived; matches TypeDB's snapshot isolation model.
- **Thread-safety**: driver is documented thread-safe; store holds only immutable refs → also thread-safe. No locks.
- **Conflict handling:** `put` retries `retry_on_conflict` times on commit conflict (default 1).

---

## G. Testing strategy

### Layout

- `tests/unit/` — no Docker, no network. Tests for `serialization.py` (round-trip namespace/key/value encoding) and `queries.py` (assert generated TypeQL string equals fixtures).
- `tests/integration/` — testcontainers-python with the official TypeDB image.

### Testcontainers fixture (`conftest.py`)

```python
import pytest, uuid
from testcontainers.core.container import DockerContainer
from testcontainers.core.waiting_utils import wait_for_logs
from typedb.driver import TypeDB, Credentials, DriverOptions, DriverTlsConfig

@pytest.fixture(scope="session")
def typedb_container():
    c = DockerContainer("typedb/typedb:3.8.1").with_exposed_ports(1729)
    c.start()
    wait_for_logs(c, "TypeDB server is now running", timeout=60)
    yield c
    c.stop()

@pytest.fixture(scope="session")
def driver(typedb_container):
    host = typedb_container.get_container_host_ip()
    port = typedb_container.get_exposed_port(1729)
    d = TypeDB.driver(
        f"{host}:{port}",
        Credentials("admin", "password"),
        DriverOptions(DriverTlsConfig.disabled()),
    )
    yield d
    d.close()

@pytest.fixture
def store(driver):
    db = f"test_{uuid.uuid4().hex[:8]}"
    driver.databases.create(db)
    s = TypeDBStore(driver, database=db)
    s.ensure_schema()
    yield s
    driver.databases.get(db).delete()
```

Image: **`typedb/typedb:3.8.1`** (pinned in lockstep with driver minor).

### Test coverage in v0.1

- `test_roundtrip.py`: put → get returns same value; delete → get returns None; put-existing-key updates `updated_at` but preserves `created_at`.
- `test_search.py`: prefix include/exclude; `filter={"k":"v"}` exact match; empty prefix returns all; `limit`/`offset` pagination.
- `test_list_namespaces.py`: prefix only, suffix only, prefix+suffix, `max_depth`, dedup.
- `test_batch.py`: mixed `GetOp`/`PutOp`/`SearchOp` returns results in input order.
- `test_concurrency.py`: 10 threads each putting to distinct keys all succeed; 2 threads racing on same key — exactly one wins, no exception escapes (retried once internally).
- `test_async.py`: smoke-test `AsyncTypeDBStore.aget`/`aput` under `asyncio.run`.
- `test_namespace_validation.py`: invalid namespaces (empty, with period, starts with `"langgraph"`) raise `InvalidNamespaceError`.

---

## H. Open questions (resolve during implementation)

1. **Driver exception class for commit conflicts.** TypeDB 3.x raises `TypeDBDriverException`; the specific subclass / error code for commit-conflict needs to be confirmed by reading driver source or running a conflict experiment. The retry logic in `put` depends on this.
2. **TypeQL string-escaping rules in 3.x.** Confirm double-quote escaping and behavior with embedded `\x1f` / `\x1e` separators inside query string literals.
3. **`like` predicate availability in TypeDB 3.x.** TypeQL 3 reference should be checked for the exact regex-match keyword on string attributes — older docs say `like`, but 3.x may have renamed. Fallback: fetch all and filter client-side by prefix.
4. **`tx.query(...).resolve()` semantics.** Confirm whether `.resolve()` is required for every query or only writes.
5. **`InvalidNamespaceError` import path.** Whether to import LangGraph's validator or duplicate the rules. Prefer the former; verify it's part of the public API.
6. **TTL.** Spec accepts `ttl` in `PutOp` but v0.1 has no plan for it. Recommend silently ignoring (matches Postgres store behavior when TTL columns aren't configured); alternative is to raise on non-None.
7. **Datetime granularity.** Confirm whether TypeDB 3.x `datetime` preserves sub-second precision in round-trip.

---

## I. Phased delivery

### v0.1.0 — MVP

In scope:
- Sync `TypeDBStore` with `get`, `put`, `delete`, `search` (filter-only, exact-match top-level keys), `list_namespaces` (no wildcards), `batch` (per-op txns).
- `AsyncTypeDBStore` as thread-offload wrapper.
- `ensure_database()` and `ensure_schema()` helpers.
- One-retry on commit conflict for `put`.
- Schema shipped as `.tql` resource.
- Unit + integration tests via testcontainers against `typedb/typedb:3.8.1`.
- README with quickstart, schema explanation, limitations table.
- Example: agent with persistent memory in `examples/hello_memory.py`.

**Cut from v0.1:**
- Semantic search (`query=` raises `NotImplementedError`).
- Index hints (`index=` non-False raises `NotImplementedError`).
- TTL (silently ignored).
- Wildcard `*` in `MatchCondition` paths.
- Operator filters in `search` (`$gt`, `$contains`, etc.).
- Atomic batching across ops.
- Server-side filter pushdown.
- TLS/auth helpers — user constructs `Credentials` / `DriverOptions`.
- Multi-tenancy / per-tenant database routing.

### v0.2.0 — filter pushdown + wildcards

- Wildcard `*` in `list_namespaces` paths via per-segment positional encoding.
- Operator filter dict (`$gt`/`$lt`/`$contains`) — still client-side but exposed.
- Batched-into-one-txn writes inside `batch`.
- TTL support (`ttl_at` attribute + lazy expiration on read).

### v0.3.0 — indexing / semantic search

- Optional vector index via side-car or native TypeDB vectors once available. At that point, "opaque blob" may need revisiting — flag for re-decision then.
