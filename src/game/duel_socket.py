"""WebSocket transport for Live Duels: handshake, outgoing queue and command loop."""

import asyncio
import contextlib
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from src.game.duel import (
    CloseCode,
    Command,
    DuelManager,
    ErrorMessage,
    HelloMessage,
    InvalidTokenError,
    LeaveCommand,
    PlayerLink,
    parse_command,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

# How long a closing connection may take to deliver its last messages.
FLUSH_TIMEOUT_SECONDS = 2


class SocketConnection:
    """The engine's ``Connection`` over a WebSocket.

    A bounded queue separates the engine from the network, so a stalled player never
    delays the opponent.
    """

    def __init__(self, websocket: WebSocket, outbox_size: int):
        self._websocket = websocket
        self._outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue(outbox_size)
        self._close_code = CloseCode.NORMAL
        self.closing = asyncio.Event()

    def send(self, message: dict[str, Any]) -> None:
        if self.closing.is_set():
            return
        try:
            self._outbox.put_nowait(message)
        except asyncio.QueueFull:
            logger.warning("Closing a Live Duel connection that stopped reading")
            self.close(CloseCode.TRY_AGAIN_LATER)

    def close(self, code: int) -> None:
        if self.closing.is_set():
            return
        self._close_code = code
        self.closing.set()

    async def write(self) -> None:
        """Send queued messages until cancelled."""
        while True:
            await self._websocket.send_json(await self._outbox.get())

    async def finish(self) -> None:
        """Send what is still queued, then close."""
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(FLUSH_TIMEOUT_SECONDS):
                with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                    while not self._outbox.empty():
                        await self._websocket.send_json(self._outbox.get_nowait())
                await _close(self._websocket, self._close_code)


async def serve_duel_socket(
    websocket: WebSocket, manager: DuelManager, duel_id: str, client_type: str
) -> None:
    """Serve one player's connection until either side ends it."""
    # Accept first: a refused handshake would hide the close code from browsers.
    await websocket.accept()
    token = await _receive_token(websocket, manager.config.hello_timeout_seconds)
    if token is None:
        await _close(websocket, CloseCode.BAD_TOKEN)
        return
    duel = manager.get(duel_id)
    if duel is None:
        await _close(websocket, CloseCode.UNKNOWN_DUEL)
        return
    connection = SocketConnection(websocket, manager.config.outbox_size)
    try:
        link = duel.connect(token, connection, client_type)
    except InvalidTokenError:
        await _close(websocket, CloseCode.BAD_TOKEN)
        return

    inbox: asyncio.Queue[Command] = asyncio.Queue(manager.config.inbox_size)
    tasks = [
        asyncio.create_task(connection.write()),
        asyncio.create_task(_read_commands(websocket, link, connection, inbox)),
        asyncio.create_task(_run_commands(link, inbox)),
        asyncio.create_task(connection.closing.wait()),
    ]
    try:
        # The first task to end, for whatever reason, ends the connection.
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        link.disconnect()
        for task in tasks:
            task.cancel()
        await asyncio.wait(tasks)
        for task in tasks:
            error = None if task.cancelled() else task.exception()
            if error and not isinstance(error, WebSocketDisconnect):
                logger.error(f"Live Duel connection failed: {error!r}")
        await connection.finish()


async def _receive_token(websocket: WebSocket, timeout: float) -> str | None:
    """Wait for the ``hello`` message. Return None if it is late, missing or malformed."""
    try:
        async with asyncio.timeout(timeout):
            message = await websocket.receive()
        return HelloMessage.model_validate_json(message.get("text") or "").token
    except (TimeoutError, ValidationError):
        return None


async def _read_commands(
    websocket: WebSocket,
    link: PlayerLink,
    connection: SocketConnection,
    inbox: asyncio.Queue[Command],
) -> None:
    """Read until the player disconnects. Reading goes on while a Guess is being scored."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        command = parse_command(message.get("text"))
        if isinstance(command, ErrorMessage):
            connection.send(command.model_dump(mode="json"))
        elif isinstance(command, LeaveCommand):
            await link.handle(command)  # must not wait behind a slow Guess
        else:
            await inbox.put(command)


async def _run_commands(link: PlayerLink, inbox: asyncio.Queue[Command]) -> None:
    """Run this player's commands one at a time, in order."""
    while True:
        await link.handle(await inbox.get())


async def _close(websocket: WebSocket, code: int) -> None:
    # The player may be gone already.
    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
        await websocket.close(code)
