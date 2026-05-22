"""Small SQLite migrations for existing local desktop databases."""

from sqlalchemy import text
from sqlalchemy.engine import Connection

import app.models.entities  # noqa: F401 - register ORM models in metadata

from app.core.database import Base


def _sqlite_columns(conn: Connection, table: str) -> set[str]:
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return {r[1] for r in rows}


def _sqlite_table_exists(conn: Connection, table: str) -> bool:
    row = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"),
        {"t": table},
    ).fetchone()
    return row is not None


def _add_column_if_missing(conn: Connection, table: str, column: str, ddl: str) -> None:
    if not _sqlite_table_exists(conn, table):
        return
    if column in _sqlite_columns(conn, table):
        return
    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))


def run_sqlite_migrations(conn: Connection) -> None:
    Base.metadata.create_all(conn)
    _add_column_if_missing(conn, "subscriptions", "seen_arxiv_ids", "seen_arxiv_ids JSON")
    _add_column_if_missing(conn, "digests", "meta", "meta JSON")
    _add_column_if_missing(conn, "digests", "subscription_id", "subscription_id INTEGER")
    _add_column_if_missing(conn, "papers", "category", "category VARCHAR(64) DEFAULT '未分类'")


def migrate_schema(connection: Connection) -> None:
    dialect = connection.dialect.name
    if dialect == "sqlite":
        run_sqlite_migrations(connection)
    else:
        Base.metadata.create_all(connection)
