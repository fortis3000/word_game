"""The outgoing queue between the Live Duel engine and one WebSocket."""

import asyncio
from unittest.mock import AsyncMock, call

import pytest
from fastapi import WebSocket, WebSocketDisconnect

from src.game.duel import CloseCode
from src.game.duel_socket import SocketConnection

pytestmark = pytest.mark.asyncio


async def test_a_receiver_that_stops_reading_is_closed_without_blocking():
    connection = SocketConnection(AsyncMock(spec=WebSocket), outbox_size=2)

    for number in range(3):
        connection.send({"number": number})  # returns at once even when full

    assert connection.closing.is_set()


async def test_queued_messages_are_delivered_before_closing():
    websocket = AsyncMock(spec=WebSocket)
    connection = SocketConnection(websocket, outbox_size=5)
    connection.send({"number": 1})
    connection.close(CloseCode.REPLACED)
    connection.close(CloseCode.NORMAL)  # the first reason stands
    connection.send({"number": 2})  # ignored after closing

    await connection.finish()

    assert websocket.mock_calls == [call.send_json({"number": 1}), call.close(4409)]


async def test_finishing_a_stalled_connection_gives_up(monkeypatch):
    async def never_returns(message: dict) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr("src.game.duel_socket.FLUSH_TIMEOUT_SECONDS", 0.01)
    websocket = AsyncMock(spec=WebSocket)
    websocket.send_json.side_effect = never_returns
    connection = SocketConnection(websocket, outbox_size=5)
    connection.send({"number": 1})

    async with asyncio.timeout(5):
        await connection.finish()


async def test_finishing_after_the_player_is_gone_does_not_fail():
    websocket = AsyncMock(spec=WebSocket)
    websocket.send_json.side_effect = WebSocketDisconnect(1006)
    websocket.close.side_effect = RuntimeError("already closed")
    connection = SocketConnection(websocket, outbox_size=5)
    connection.send({"number": 1})

    await connection.finish()
