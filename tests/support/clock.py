"""A server clock that moves only when a test says so."""


class FakeClock:
    """Stand-in for the ``time`` module as used by ``src.game.main``."""

    def __init__(self, now: float = 1_000_000.0):
        self.now = now

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds
