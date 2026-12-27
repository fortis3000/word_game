"""Run the Game API and the fake Embedding Service on local ports."""

import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

import uvicorn
from fastapi import FastAPI

from tests.support.fake_embedding import app as fake_embedding_app
from tests.support.game_app import hermetic_game_app

STARTUP_TIMEOUT_SECONDS = 10


@contextmanager
def serve_in_thread(app: FastAPI, host: str = "127.0.0.1", port: int = 0) -> Iterator[int]:
    """Serve an app in a background thread and yield its port."""
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        # Wait on the server's own readiness flag, with an upper bound.
        for _ in range(STARTUP_TIMEOUT_SECONDS * 100):
            if server.started or not thread.is_alive():
                break
            thread.join(timeout=0.01)
        if not server.started:
            raise RuntimeError(f"Server on {host}:{port} did not start")
        yield sock.getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(timeout=STARTUP_TIMEOUT_SECONDS)
        sock.close()


@contextmanager
def game_with_fake_embeddings() -> Iterator[FastAPI]:
    """Yield the Game API, wired to a running fake Embedding Service."""
    with serve_in_thread(fake_embedding_app) as fake_port:
        url = f"http://127.0.0.1:{fake_port}"
        with patch.dict(os.environ, {"EMBEDDING_SERVICE_URL": url}), hermetic_game_app() as app:
            yield app


@contextmanager
def running_stack() -> Iterator[str]:
    """Yield the base URL of a running game."""
    with game_with_fake_embeddings() as app, serve_in_thread(app) as port:
        yield f"http://127.0.0.1:{port}"
