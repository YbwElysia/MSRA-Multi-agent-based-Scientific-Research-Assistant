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
    # ybw [2026-05-23]: 每次启动时自动补全缺失字段，避免旧数据库报错
    Base.metadata.create_all(conn)
    _add_column_if_missing(conn, "subscriptions", "seen_arxiv_ids", "seen_arxiv_ids JSON")
    _add_column_if_missing(conn, "subscriptions", "user_query", "user_query TEXT")
    _add_column_if_missing(conn, "subscriptions", "search_query", "search_query TEXT")
    _add_column_if_missing(conn, "subscriptions", "query_strategy", "query_strategy JSON")
    _add_column_if_missing(conn, "subscriptions", "arxiv_category_label", "arxiv_category_label VARCHAR(128)")
    _add_column_if_missing(conn, "subscriptions", "deleted_at", "deleted_at DATETIME")
    _add_column_if_missing(conn, "subscriptions", "daily_fetch_limit", "daily_fetch_limit INTEGER DEFAULT 5")
    _add_column_if_missing(conn, "subscriptions", "daily_brief_limit", "daily_brief_limit INTEGER DEFAULT 2")
    _add_column_if_missing(conn, "subscriptions", "weekly_fetch_limit", "weekly_fetch_limit INTEGER DEFAULT 15")
    _add_column_if_missing(conn, "subscriptions", "weekly_brief_limit", "weekly_brief_limit INTEGER DEFAULT 4")
    _add_column_if_missing(conn, "digests", "meta", "meta JSON")
    _add_column_if_missing(conn, "digests", "subscription_id", "subscription_id INTEGER")
    _add_column_if_missing(conn, "digests", "task_id", "task_id INTEGER")
    _add_column_if_missing(conn, "digests", "topic_key", "topic_key VARCHAR(256)")
    _add_column_if_missing(conn, "digests", "run_date", "run_date DATE")
    _add_column_if_missing(conn, "digests", "period_key", "period_key VARCHAR(32)")
    _add_column_if_missing(conn, "tracker_runs", "period_key", "period_key VARCHAR(32)")
    _add_column_if_missing(conn, "tracker_runs", "error_message", "error_message TEXT")
    _add_column_if_missing(conn, "tracker_runs", "trigger_type", "trigger_type VARCHAR(32) DEFAULT 'manual'")
    _add_column_if_missing(conn, "tracker_runs", "started_at", "started_at DATETIME")
    _add_column_if_missing(conn, "tracker_runs", "finished_at", "finished_at DATETIME")
    _add_column_if_missing(conn, "tracker_automations", "run_time", "run_time VARCHAR(5) DEFAULT '09:00'")
    _add_column_if_missing(conn, "tracker_automations", "weekday", "weekday INTEGER")
    _add_column_if_missing(conn, "tracker_automations", "last_run_at", "last_run_at DATETIME")
    _add_column_if_missing(conn, "tracker_automations", "next_run_at", "next_run_at DATETIME")
    _add_column_if_missing(conn, "papers", "category", "category VARCHAR(64) DEFAULT '未分类'")
    _add_column_if_missing(conn, "papers", "user_notes", "user_notes TEXT")
    # ybw [2026-05-23]: 新增对话表字段（conversations / conversation_messages 由 create_all 创建）
    _add_column_if_missing(conn, "conversations", "paper_id", "paper_id INTEGER")
    # ybw [2026-05-27]: Handoff 会话状态
    _add_column_if_missing(conn, "conversations", "active_agent", "active_agent VARCHAR(64) DEFAULT 'MainAgent'")
    _add_column_if_missing(conn, "conversations", "handoff_meta", "handoff_meta JSON")


def migrate_schema(connection: Connection) -> None:
    dialect = connection.dialect.name
    if dialect == "sqlite":
        run_sqlite_migrations(connection)
    else:
        Base.metadata.create_all(connection)
