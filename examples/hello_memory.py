"""End-to-end example: a LangGraph agent with persistent memory in TypeDB.

Run prerequisites:
  - A TypeDB 3.8+ server reachable at TYPEDB_ADDR (default localhost:1729)
  - ANTHROPIC_API_KEY exported in your environment

The agent writes and reads notes scoped to a user namespace ("users", USER_ID).
Restarting the script and re-running the same prompt should surface the note.
"""

from __future__ import annotations

import os
import uuid

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent
from typedb.driver import (
    Credentials,
    DriverOptions,
    DriverTlsConfig,
    TypeDB,
)

from langgraph_store_typedb import TypeDBStore

USER_ID = "alice"
DATABASE = "langgraph_memory"


def build_store() -> TypeDBStore:
    addr = os.environ.get("TYPEDB_ADDR", "localhost:1729")
    driver = TypeDB.driver(
        addr,
        Credentials("admin", "password"),
        DriverOptions(DriverTlsConfig.disabled()),
    )
    store = TypeDBStore(driver, database=DATABASE)
    store.ensure_database()
    store.ensure_schema()
    return store


def build_tools(store: TypeDBStore):
    @tool
    def remember(note: str) -> str:
        """Save a note to the user's long-term memory."""
        key = uuid.uuid4().hex
        store.put(("users", USER_ID, "notes"), key, {"note": note})
        return f"saved note {key}"

    @tool
    def recall() -> list[str]:
        """List every note the user has saved."""
        items = store.search(("users", USER_ID, "notes"), limit=100)
        return [it.value["note"] for it in items]

    return [remember, recall]


def main() -> None:
    store = build_store()
    tools = build_tools(store)
    agent = create_react_agent("anthropic:claude-sonnet-4-6", tools=tools)

    prompts = [
        "Remember that I prefer dark mode.",
        "What do you remember about me?",
    ]
    for prompt in prompts:
        print(f"\n--- user: {prompt}")
        result = agent.invoke({"messages": [HumanMessage(content=prompt)]})
        print(result["messages"][-1].content)


if __name__ == "__main__":
    main()
