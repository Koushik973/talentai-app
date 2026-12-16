from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from app.config import Settings


@contextmanager
def get_connection(settings: Settings) -> Iterator[psycopg.Connection]:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


def ensure_database_configured(settings: Settings) -> None:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is required for database operations")
