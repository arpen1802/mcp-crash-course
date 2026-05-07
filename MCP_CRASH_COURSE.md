# MCP Crash Course (for the Abacus.AI assessment)

A 30-minute primer on Model Context Protocol so you walk into the assessment knowing the moving parts. Pair this with the included `tic_tac_toe_server.py` — read it, run it, modify it.

## What MCP actually is

MCP is an **open protocol that lets an LLM talk to external systems through a standard interface**. Think of it as USB-C for LLMs. You write a server that exposes capabilities; any MCP-compatible client (Claude Desktop, Cursor, Claude Code, custom agents) can plug into it without bespoke integration code.

Wire-level, MCP is JSON-RPC 2.0 over a transport. The transport is usually one of three:

- **stdio** — server is a subprocess, client speaks to it over stdin/stdout. This is what Claude Desktop uses for local servers. The hard rule: never `print()` to stdout in a stdio server, you'll corrupt the JSON-RPC stream. Log to stderr.
- **streamable-http** — modern HTTP transport with SSE for server-to-client streaming. Used for remote/hosted servers. This is the recommended production transport.
- **sse** — older HTTP+SSE variant, still around for backwards compatibility, being phased out.

You almost never write JSON-RPC by hand. You use the SDK.

## The three primitives

Every MCP server exposes some combination of these. They map cleanly to HTTP intuitions:

**Tools** are like POST endpoints — they let the LLM *do something*. Calling a tool can have side effects: write to a database, send an email, make a move in a game. Tools are the primary primitive; if in doubt, build a tool.

**Resources** are like GET endpoints — they let the LLM *read context*. A resource is identified by a URI (like `game://abc123` or `file:///etc/hosts`) and returns text or bytes. Use resources for reference data the model should pull in on demand.

**Prompts** are reusable, parameterized message templates. Clients surface them as slash commands or buttons. They're how you ship "best-practice instructions" alongside your tools so users don't have to remember the right way to invoke them.

There are also a few less-used primitives you may run into: **roots** (filesystem boundaries the client grants the server), **sampling** (server can ask the client's LLM to generate text on its behalf — inverts the usual direction), and **logging/notifications** (push events to the client). For a 2-hour assessment you likely won't need these — but knowing they exist is useful in case the brief mentions them.

## The minimal Python server, annotated

The official SDK ships with `FastMCP`, which removes 90% of the boilerplate. Decorate Python functions and the SDK derives the JSON schema from your type hints and docstring.

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("my-server")

@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers."""        # docstring becomes the tool description
    return a + b                    # type hints become the input/output schema

@mcp.resource("note://{note_id}")
def get_note(note_id: str) -> str:
    """Resource URIs can have {param} placeholders."""
    return load_note(note_id)

@mcp.prompt()
def review_code(language: str = "python") -> str:
    return f"Review the following {language} code for bugs and style issues."

if __name__ == "__main__":
    mcp.run(transport="stdio")      # or "streamable-http"
```

Things to internalize:

- **The docstring is part of the contract.** It's what the LLM sees when deciding whether and how to call the tool. Treat it like API documentation, not a comment.
- **Type hints drive validation.** `int`, `str`, `bool`, `list[str]`, `Literal["a","b"]`, Pydantic models — all work and produce strict input schemas. If the model sends garbage, the SDK rejects it before your function runs.
- **Return values are auto-serialized.** Return a `dict`/`list`/Pydantic model and the SDK encodes it as a content block. Return a string and it goes back as plain text.
- **Errors propagate.** `raise ValueError("bad input")` becomes an `isError=True` response with the message attached. The LLM can read it and try again.

## State across calls

Each tool call is a separate JSON-RPC request, but your server is a long-lived process. Stash state in module-level dicts or instance attributes — that's how the tic-tac-toe example tracks games. For anything you need to survive restarts, persist to sqlite/redis/disk. Don't reach for a database unless the assessment actually requires it; in-memory is usually fine for a 2-hour build.

If you need request-scoped data (the active connection, progress reporting, the current LLM model name), inject `Context` as a parameter:

```python
from mcp.server.fastmcp import Context

@mcp.tool()
async def long_task(item_count: int, ctx: Context) -> str:
    for i in range(item_count):
        await ctx.report_progress(i, item_count)
        await ctx.info(f"processing item {i}")
        # do work
    return "done"
```

The SDK fills in `ctx` automatically; the LLM never sees it in the tool's input schema.

## Testing without a full client

Spinning up Claude Desktop every time you change a line is too slow. Two faster options:

**In-process test client** (what `test_server.py` does). The SDK ships an in-memory transport that wires a client to your server with no subprocess. Perfect for unit tests and quick iteration.

```python
from mcp.shared.memory import create_connected_server_and_client_session

async with create_connected_server_and_client_session(my_mcp._mcp_server) as client:
    tools = await client.list_tools()
    result = await client.call_tool("add", {"a": 2, "b": 3})
    # result.content[0].text == "5"
```

**MCP Inspector** — an official browser-based debugger. Run `npx @modelcontextprotocol/inspector python my_server.py` and a UI opens where you can poke at every tool, resource, and prompt by hand. Great for exploratory testing before you hook the server up to an LLM.

## The gotchas you'll actually hit

These bite people on real assessments. Internalize them now.

1. **stdout is sacred in stdio mode.** No `print`. Use `logging` configured to stderr, or pass `--http` and use a normal logger setup.
2. **Tool descriptions matter more than tool names.** The LLM picks tools by reading descriptions. A tool named `q` with a great docstring works; a tool named `query_database` with no docstring often doesn't get called.
3. **Schemas are strict.** If your tool takes `position: int` and the LLM sends `"5"`, it fails validation. Either accept `int | str` and coerce, or trust the validator and let the LLM retry.
4. **Don't return giant blobs.** Tool results are stuffed into the LLM's context window. If you have a tool that could return 100 MB of logs, paginate it (`offset`, `limit`) or summarize.
5. **State is process-local.** If you run the server with `--reload` or it crashes mid-game, state evaporates. For a game-style assessment, persisting to a JSON file or sqlite is a small, impressive add.
6. **URIs in resources are templates, not regex.** `note://{note_id}` matches `note://abc` with `note_id="abc"`. You can't put `{a}/{b}` and expect path-style matching unless your URI structure supports it.
7. **Async vs sync.** `@mcp.tool()` works on both `def` and `async def`. Use `async def` whenever the tool does I/O.
8. **Context window pollution.** Every tool call's full result lands in context. If you have a chatty tool, the LLM gets dumber as the conversation grows. Return only what's needed.
9. **Concurrent calls.** The SDK can serve multiple tool calls concurrently. If you mutate shared state (like a global dict), use a lock — or just be aware most assessments are single-user and won't hit this.
10. **Version mismatch.** The SDK gets new releases often. Pin a version (`mcp>=1.27,<2`) so a breaking change doesn't bite you mid-assessment.

## Wiring into Claude Desktop

If the assessment wants you to demo with Claude Desktop, edit (or create) the config file:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Use the example in `claude_desktop_config_example.json` — fill in the absolute path. Restart Claude Desktop fully (quit, don't just close the window). Your server's tools appear under the hammer icon in the chat input.

## First 30 minutes of the assessment — a checklist

Once they send you the brief, before writing any code:

1. **Read the entire spec twice.** Note explicit deliverables, success criteria, and any "must use X" constraints. Underline what's required vs. nice-to-have.
2. **Identify the MCP shape.** Are you writing a server, a client, or both? What does it expose? What does it consume?
3. **Sketch the tool surface on paper** — name + signature + one-sentence description for each tool. 4–8 tools is usually right. If you have 15, you're probably over-modeling.
4. **Decide on transport.** Default to stdio unless they want a hosted/remote server. stdio is fewer moving parts.
5. **Decide on state.** In-memory is fine unless they say otherwise. If state needs to persist, sqlite via `sqlite3` (stdlib) is fastest.
6. **Set up the skeleton:**
   ```bash
   pip install mcp
   touch server.py
   # paste the FastMCP boilerplate, define one stub tool, run it under MCP Inspector to confirm wiring
   ```
7. **Ship one end-to-end thing first.** Get a single tool working and verifiable through Inspector or the in-process test client. Then add the rest.
8. **Write a README.** Short, but it shows you can communicate. List how to install, how to run, how to test, what each tool does.
9. **Last 15 minutes: polish, don't expand.** Error messages, type hints, docstrings, removing dead code.

## Working with AI tools (since they explicitly allow it)

The role is "GenAI Product Engineer" and they explicitly allow AI tooling — they want to see you use it well, not avoid it. Practical advice:

- Use Cursor or Claude Code as your IDE. Let it scaffold the boilerplate so you spend time on the interesting parts.
- Drop the MCP spec or SDK README into context up front so the model isn't guessing API shapes.
- When debugging, paste the *exact error message* into the AI rather than describing it. Saves rounds.
- Write your own commit messages. AI-generated git history is a tell that you weren't actually thinking.
- Ask the AI to *review* your code before you submit — "what's wrong with this", "what's missing", "what would a senior engineer flag". That last pass catches a lot.

## Reference material to keep open

- Spec: <https://modelcontextprotocol.io>
- Python SDK: <https://github.com/modelcontextprotocol/python-sdk>
- FastMCP docs: <https://gofastmcp.com>
- MCP Inspector: `npx @modelcontextprotocol/inspector <command>`
- Example servers (great patterns to crib from): <https://github.com/modelcontextprotocol/servers>

## Files in this folder

- `tic_tac_toe_server.py` — a working MCP game server with tools, resources, prompts, and state. Read top-to-bottom for an annotated tour.
- `test_server.py` — in-process smoke test. Run with `python test_server.py`.
- `requirements.txt` — single dep: `mcp`.
- `claude_desktop_config_example.json` — drop this into your Claude Desktop config to wire the server up.

## Run it now

```bash
pip install -r requirements.txt
python test_server.py                  # smoke test, ~1 second
python tic_tac_toe_server.py --http    # serve on http://127.0.0.1:8000/mcp
```

Or hand it to Claude Desktop and ask it to play tic-tac-toe against itself.
