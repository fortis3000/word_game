"""Serve the game with the fake Embedding Service, e.g. for a phone on the same network."""

import uvicorn

from e2e.stack import game_with_fake_embeddings
from src.utils.logger import get_logger

logger = get_logger(__name__)

HOST = "0.0.0.0"
PORT = 8080


def main() -> None:
    with game_with_fake_embeddings() as app:
        logger.info(f"Open http://<this computer's LAN address>:{PORT} on the phone")
        uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    main()
