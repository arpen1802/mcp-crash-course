"""
Smoke test the tic-tac-toe server WITHOUT spinning up a full MCP client.

This uses the in-process MCP client transport from the SDK, which is the
fastest way to iterate on a server during development. If this passes, your
server's tools, resources, and prompts are wired up correctly.
"""

from __future__ import annotations

import asyncio
import json

from mcp.shared.memory import create_connected_server_and_client_session

import tic_tac_toe_server


def parse(result) -> dict:
    """Tool results come back as content blocks. FastMCP serializes dict
    return values as a single JSON text block — parse that for assertions."""
    return json.loads(result.content[0].text)


async def run() -> None:
    # `create_connected_server_and_client_session` is a test helper that wires
    # an in-memory transport between your server and a client. No subprocess,
    # no sockets — just async queues. Great for unit tests.
    async with create_connected_server_and_client_session(
        tic_tac_toe_server.mcp._mcp_server,
    ) as client:
        # 1. List what the server exposes
        tools = await client.list_tools()
        print("TOOLS:", [t.name for t in tools.tools])

        resources = await client.list_resource_templates()
        print("RESOURCE TEMPLATES:", [r.uriTemplate for r in resources.resourceTemplates])

        prompts = await client.list_prompts()
        print("PROMPTS:", [p.name for p in prompts.prompts])

        # 2. Play a quick game: X wins on the top row
        result = await client.call_tool("new_game", {})
        game_id = parse(result)["id"]
        print(f"\nNew game: {game_id}")

        for pos in [0, 3, 1, 4, 2]:  # X: 0,1,2 (wins) / O: 3,4
            result = await client.call_tool(
                "make_move", {"game_id": game_id, "position": pos}
            )
            state = parse(result)
            print(f"  move @ {pos} -> {state['status']}")

        # 3. Read the resource for the finished game
        contents = await client.read_resource(f"game://{game_id}")
        print("\nResource read:")
        print(contents.contents[0].text)

        # 4. Fetch the prompt template
        prompt = await client.get_prompt("play_strategically", {"game_id": game_id})
        print("\nPrompt preview:")
        print(prompt.messages[0].content.text[:200] + "...")

        # 5. Try an illegal move and confirm the server reports an error
        result = await client.call_tool(
            "make_move", {"game_id": game_id, "position": 0}
        )
        print(f"\nIllegal move -> isError={result.isError}, msg={result.content[0].text[:80]!r}")


if __name__ == "__main__":
    asyncio.run(run())
