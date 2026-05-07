"""
Tic-Tac-Toe MCP Server — a worked example.

Demonstrates the three MCP primitives:
  - tools     (the LLM calls these to take action)
  - resources (the LLM reads these for context, like a GET endpoint)
  - prompts   (reusable instructions the user/client can invoke)

Plus the things any non-trivial MCP server needs:
  - persistent state across tool calls
  - clear input validation and useful error messages
  - structured return values the LLM can reason about

Run it standalone:
    python tic_tac_toe_server.py                 # stdio (for Claude Desktop, mcp clients)
    python tic_tac_toe_server.py --http          # streamable-http on localhost:8000

Test it without a full MCP client:
    python test_server.py
"""

from __future__ import annotations

import argparse
import sys
import uuid
from dataclasses import dataclass, field
from typing import Literal

from mcp.server.fastmcp import FastMCP

# --------------------------------------------------------------------------
# Game model
# --------------------------------------------------------------------------

Cell = Literal["X", "O", " "]
Player = Literal["X", "O"]

WIN_LINES = [
    (0, 1, 2), (3, 4, 5), (6, 7, 8),  # rows
    (0, 3, 6), (1, 4, 7), (2, 5, 8),  # cols
    (0, 4, 8), (2, 4, 6),             # diagonals
]


@dataclass
class Game:
    id: str
    board: list[Cell] = field(default_factory=lambda: [" "] * 9)
    turn: Player = "X"
    winner: Player | None = None
    finished: bool = False
    moves: list[tuple[Player, int]] = field(default_factory=list)

    def render(self) -> str:
        """Pretty-print the board for the LLM."""
        b = self.board
        rows = [
            f" {b[0]} | {b[1]} | {b[2]} ",
            "-----------",
            f" {b[3]} | {b[4]} | {b[5]} ",
            "-----------",
            f" {b[6]} | {b[7]} | {b[8]} ",
        ]
        return "\n".join(rows)

    def status(self) -> str:
        if self.winner:
            return f"{self.winner} wins"
        if self.finished:
            return "draw"
        return f"{self.turn} to move"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "board": self.board,
            "turn": self.turn,
            "winner": self.winner,
            "finished": self.finished,
            "status": self.status(),
            "rendered": self.render(),
            "move_count": len(self.moves),
        }


# In-memory store. For an assessment, in-memory is fine; in production you'd
# back this with sqlite/redis/etc. Note: lives only as long as the server
# process — restart and games are gone.
GAMES: dict[str, Game] = {}


def _check_winner(board: list[Cell]) -> Player | None:
    for a, b, c in WIN_LINES:
        if board[a] != " " and board[a] == board[b] == board[c]:
            return board[a]  # type: ignore[return-value]
    return None


# --------------------------------------------------------------------------
# MCP server
# --------------------------------------------------------------------------

mcp = FastMCP("tic-tac-toe")


@mcp.tool()
def new_game() -> dict:
    """Start a new tic-tac-toe game. Returns the game_id and initial board.

    X always moves first. Use `make_move` with the returned game_id to play.
    """
    game = Game(id=uuid.uuid4().hex[:8])
    GAMES[game.id] = game
    return game.to_dict()


@mcp.tool()
def make_move(game_id: str, position: int) -> dict:
    """Play a move. `position` is 0-8, indexed left-to-right, top-to-bottom:

        0 | 1 | 2
        ---------
        3 | 4 | 5
        ---------
        6 | 7 | 8

    Returns the updated game state. Raises if the game is over, the cell is
    occupied, or the position is out of range.
    """
    game = GAMES.get(game_id)
    if game is None:
        raise ValueError(f"unknown game_id: {game_id!r}")
    if game.finished:
        raise ValueError(f"game {game_id} is already finished ({game.status()})")
    if not (0 <= position <= 8):
        raise ValueError(f"position must be 0..8, got {position}")
    if game.board[position] != " ":
        raise ValueError(f"cell {position} is already taken by {game.board[position]!r}")

    game.board[position] = game.turn
    game.moves.append((game.turn, position))

    winner = _check_winner(game.board)
    if winner:
        game.winner = winner
        game.finished = True
    elif " " not in game.board:
        game.finished = True  # draw
    else:
        game.turn = "O" if game.turn == "X" else "X"

    return game.to_dict()


@mcp.tool()
def forfeit(game_id: str) -> dict:
    """End a game early. The current player to move forfeits — the other player wins."""
    game = GAMES.get(game_id)
    if game is None:
        raise ValueError(f"unknown game_id: {game_id!r}")
    if game.finished:
        return game.to_dict()
    game.winner = "O" if game.turn == "X" else "X"
    game.finished = True
    return game.to_dict()


@mcp.tool()
def list_games() -> list[dict]:
    """List all games this server knows about, in creation order."""
    return [g.to_dict() for g in GAMES.values()]


# --- Resources --------------------------------------------------------------
# Resources are how the LLM (or client) *reads* server data. The URI template
# can include parameters in {braces} that get parsed out of the request URI.

@mcp.resource("game://{game_id}")
def get_game(game_id: str) -> str:
    """Fetch a single game's full state, rendered as a human-readable summary."""
    game = GAMES.get(game_id)
    if game is None:
        return f"unknown game_id: {game_id!r}"
    return (
        f"Game {game.id}\n"
        f"Status: {game.status()}\n"
        f"Move #: {len(game.moves)}\n\n"
        f"{game.render()}"
    )


@mcp.resource("games://active")
def list_active_games() -> str:
    """List unfinished games, one per line."""
    active = [g for g in GAMES.values() if not g.finished]
    if not active:
        return "(no active games)"
    return "\n".join(f"{g.id}\t{g.status()}\tmoves={len(g.moves)}" for g in active)


# --- Prompts ---------------------------------------------------------------
# Prompts are reusable, parameterized templates. Clients (e.g. Claude Desktop)
# surface them as slash commands. They're a way to ship "best practice"
# instructions alongside your tools.

@mcp.prompt()
def play_strategically(game_id: str) -> str:
    """A prompt that asks the LLM to play this game with optimal strategy."""
    return (
        f"You are playing tic-tac-toe as the current player in game `{game_id}`.\n\n"
        "Strategy priorities, in order:\n"
        "  1. If you can win this turn, take it.\n"
        "  2. If your opponent can win next turn, block them.\n"
        "  3. Take the center (position 4) if free.\n"
        "  4. Take a corner (0, 2, 6, 8) if free.\n"
        "  5. Otherwise, take any open edge.\n\n"
        "First call the `game://" + game_id + "` resource to see the board, "
        "then call `make_move` with your chosen position. Briefly explain your reasoning."
    )


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--http", action="store_true",
        help="Serve over streamable-http on localhost:8000 instead of stdio",
    )
    args = parser.parse_args()

    if args.http:
        # Streamable HTTP — useful for testing in a browser or with curl, and
        # for production deployments behind a reverse proxy.
        mcp.run(transport="streamable-http")
    else:
        # stdio — the default. This is what Claude Desktop and most local
        # MCP clients speak. The server reads JSON-RPC messages from stdin
        # and writes responses to stdout, so DO NOT print() to stdout —
        # use stderr (or a logger) for any debug output.
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
