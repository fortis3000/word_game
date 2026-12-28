"""Version of the running code."""

import os


def get_version() -> str:
    """Return the version that ``make deploy`` built into the image, or ``dev``."""
    return os.getenv("APP_VERSION") or "dev"
