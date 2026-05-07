# MCP Crash Course

A 30-minute introduction to the [Model Context Protocol](https://modelcontextprotocol.io) for Python developers, built around a working tic-tac-toe MCP server as the worked example.

## What's in here

- **[MCP_CRASH_COURSE.md](MCP_CRASH_COURSE.md)** — the primer. Concepts, the three MCP primitives (tools / resources / prompts), transports, gotchas, testing patterns.
- **[tic_tac_toe_server.py](tic_tac_toe_server.py)** — a runnable MCP server demonstrating tools, resources, prompts, and persistent state across calls. Read it top-to-bottom; it's annotated.
- **[test_server.py](test_server.py)** — in-process smoke test using the SDK's in-memory transport. The fastest way to iterate on a server during development.
- **[mcp_lesson_script.txt](mcp_lesson_script.txt)** — the crash course rewritten as a spoken-word script. Pipe it through `say` on macOS for a six-minute audio lesson.
- **[claude_desktop_config_example.json](claude_desktop_config_example.json)** — example config for wiring the server into Claude Desktop.

## Quickstart

```bash
pip install -r requirements.txt
python test_server.py                    # smoke test, ~1 second
python tic_tac_toe_server.py --http      # serve on streamable-http (localhost:8000)
python tic_tac_toe_server.py             # serve on stdio (for Claude Desktop, Cursor, etc.)
```

## Wiring into Claude Desktop

Edit (or create) `~/Library/Application Support/Claude/claude_desktop_config.json` using `claude_desktop_config_example.json` as a starting point. Replace the placeholder with the absolute path to `tic_tac_toe_server.py`, fully quit Claude Desktop, then reopen it. Your tools appear under the hammer icon in the chat input.

## Listen to the lesson (macOS only)

```bash
say -v Daniel -r 180 -f mcp_lesson_script.txt
```

Or save it to disk:

```bash
say -v Daniel -r 180 -f mcp_lesson_script.txt -o mcp_lesson.m4a --data-format=aac
```

## License

MIT — do whatever you like with this.
