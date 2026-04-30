#!/usr/bin/env python3
"""
Migrate config.db toward the batch-oriented task model.

This script is intentionally conservative:
- creates a timestamped backup by default
- adds missing columns/tables incrementally
- backfills historical task_instances into task_batches

Usage:
    python scripts/migrate_task_batches.py
    python scripts/migrate_task_batches.py --db D:\path\to\config.db
    python scripts/migrate_task_batches.py --dry-run
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB = BASE_DIR / "config.db"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migrate config.db to support task batches")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="path to config.db")
    parser.add_argument("--dry-run", action="store_true", help="print planned actions without writing changes")
    parser.add_argument("--skip-backup", action="store_true", help="skip creating a timestamped backup")
    return parser.parse_args()


def log(message: str) -> None:
    print(f"[migrate_task_batches] {message}")


def ensure_db_exists(db_path: Path) -> None:
    if not db_path.exists():
        raise FileNotFoundError(f"database not found: {db_path}")


def backup_db(db_path: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.with_name(f"{db_path.name}.bak_migrate_task_batches_{timestamp}")
    shutil.copy2(db_path, backup_path)
    return backup_path


def table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(row[1]) for row in rows}


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def add_column_if_missing(
    conn: sqlite3.Connection,
    table_name: str,
    column_name: str,
    ddl: str,
    dry_run: bool,
) -> None:
    if column_name in table_columns(conn, table_name):
        log(f"skip existing column {table_name}.{column_name}")
        return
    sql = f"ALTER TABLE {table_name} ADD COLUMN {ddl}"
    if dry_run:
        log(f"dry-run add column: {sql}")
        return
    log(f"add column {table_name}.{column_name}")
    conn.execute(sql)


def ensure_task_templates_shape(conn: sqlite3.Connection, dry_run: bool) -> None:
    for column_name, ddl in [
        ("template_code", "template_code TEXT"),
        ("template_type", "template_type TEXT NOT NULL DEFAULT 'collect'"),
        ("description", "description TEXT NOT NULL DEFAULT ''"),
        ("risk_level", "risk_level TEXT NOT NULL DEFAULT 'low'"),
        ("scope_type", "scope_type TEXT NOT NULL DEFAULT 'single_or_batch'"),
    ]:
        add_column_if_missing(conn, "task_templates", column_name, ddl, dry_run)

    statements = [
        """
        UPDATE task_templates
        SET template_type = CASE
            WHEN task_type IN ('ipo_subscribe', 'ipo_preview') THEN 'ipo_subscribe'
            WHEN task_type IN ('ipo_cancel', 'ipo_cancel_preview') THEN 'ipo_cancel'
            WHEN task_type = 'coupon_collect' THEN 'coupon_collect'
            WHEN task_type = 'grey_market_sell' THEN 'grey_market_sell'
            ELSE 'collect'
        END
        WHERE template_type IS NULL OR TRIM(template_type) = ''
        """,
        """
        UPDATE task_templates
        SET risk_level = CASE
            WHEN template_type IN ('ipo_subscribe', 'ipo_cancel', 'grey_market_sell') THEN 'high'
            ELSE 'low'
        END
        WHERE risk_level IS NULL OR TRIM(risk_level) = ''
        """,
        """
        UPDATE task_templates
        SET scope_type = 'single_or_batch'
        WHERE scope_type IS NULL OR TRIM(scope_type) = ''
        """,
        """
        UPDATE task_templates
        SET template_code = LOWER(template_type) || '_' || id
        WHERE template_code IS NULL OR TRIM(template_code) = ''
        """,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_task_templates_code
        ON task_templates(template_code)
        """,
    ]
    for sql in statements:
        if dry_run:
            log(f"dry-run sql: {' '.join(sql.split())}")
        else:
            conn.execute(sql)


def ensure_task_batches_table(conn: sqlite3.Connection, dry_run: bool) -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS task_batches (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_name    TEXT NOT NULL,
            template_id   INTEGER,
            template_type TEXT NOT NULL,
            target_scope  TEXT NOT NULL DEFAULT 'single_account',
            status        TEXT NOT NULL DEFAULT 'queued',
            requested_by  TEXT NOT NULL DEFAULT 'system',
            params_json   TEXT NOT NULL DEFAULT '{}',
            summary_json  TEXT NOT NULL DEFAULT '{}',
            error_message TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            started_at    TEXT,
            finished_at   TEXT,
            updated_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(template_id) REFERENCES task_templates(id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_task_batches_status ON task_batches(status)",
        "CREATE INDEX IF NOT EXISTS idx_task_batches_template_id ON task_batches(template_id)",
    ]
    for sql in statements:
        if dry_run:
            log(f"dry-run sql: {' '.join(sql.split())}")
        else:
            conn.execute(sql)


def ensure_task_instances_shape(conn: sqlite3.Connection, dry_run: bool) -> None:
    for column_name, ddl in [
        ("batch_id", "batch_id INTEGER"),
        ("params_json", "params_json TEXT NOT NULL DEFAULT '{}'"),
    ]:
        add_column_if_missing(conn, "task_instances", column_name, ddl, dry_run)

    statements = [
        """
        UPDATE task_instances
        SET params_json = '{}'
        WHERE params_json IS NULL OR TRIM(params_json) = ''
        """,
        "CREATE INDEX IF NOT EXISTS idx_task_instances_batch_id ON task_instances(batch_id)",
        "CREATE INDEX IF NOT EXISTS idx_task_instances_status ON task_instances(status)",
    ]
    for sql in statements:
        if dry_run:
            log(f"dry-run sql: {' '.join(sql.split())}")
        else:
            conn.execute(sql)


def backfill_task_batches(conn: sqlite3.Connection, dry_run: bool) -> int:
    instance_columns = table_columns(conn, "task_instances")
    has_batch_id = "batch_id" in instance_columns
    where_clause = "WHERE batch_id IS NULL" if has_batch_id else ""
    rows = conn.execute(
        f"""
        SELECT id, task_type, template_id, account_id, status, requested_by,
               error_message, created_at, started_at, finished_at, updated_at
        FROM task_instances
        {where_clause}
        ORDER BY id ASC
        """
    ).fetchall()
    if not rows:
        log("no historical task_instances need batch backfill")
        return 0

    if dry_run:
        log(f"dry-run would backfill {len(rows)} task_instances into task_batches")
        return len(rows)

    created = 0
    for row in rows:
        task_id = int(row[0])
        task_type = str(row[1] or "collect")
        template_id = row[2]
        account_id = row[3]
        status = str(row[4] or "queued")
        requested_by = str(row[5] or "migration")
        error_message = str(row[6] or "")
        created_at = row[7]
        started_at = row[8]
        finished_at = row[9]
        updated_at = row[10]

        cur = conn.execute(
            """
            INSERT INTO task_batches (
                batch_name, template_id, template_type, target_scope, status,
                requested_by, params_json, summary_json, error_message,
                created_at, started_at, finished_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"历史迁移任务 #{task_id}",
                template_id,
                task_type,
                "single_account",
                status,
                requested_by,
                "{}",
                "{}",
                error_message,
                created_at,
                started_at,
                finished_at,
                updated_at,
            ),
        )
        batch_id = cur.lastrowid
        conn.execute(
            """
            UPDATE task_instances
            SET batch_id = ?
            WHERE id = ?
            """,
            (batch_id, task_id),
        )
        log(f"backfilled task_instance #{task_id} -> batch #{batch_id} (account_id={account_id})")
        created += 1
    return created


def migrate(db_path: Path, dry_run: bool, skip_backup: bool) -> None:
    ensure_db_exists(db_path)
    if dry_run:
        log("running in dry-run mode")
    elif skip_backup:
        log("backup skipped by flag")
    else:
        backup_path = backup_db(db_path)
        log(f"backup created: {backup_path}")

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")

        if not table_exists(conn, "task_templates"):
            raise RuntimeError("task_templates table not found")
        if not table_exists(conn, "task_instances"):
            raise RuntimeError("task_instances table not found")

        if dry_run:
            ensure_task_templates_shape(conn, dry_run=True)
            ensure_task_batches_table(conn, dry_run=True)
            ensure_task_instances_shape(conn, dry_run=True)
            backfill_task_batches(conn, dry_run=True)
            log("dry-run completed")
            return

        conn.execute("BEGIN")
        ensure_task_templates_shape(conn, dry_run=False)
        ensure_task_batches_table(conn, dry_run=False)
        ensure_task_instances_shape(conn, dry_run=False)
        created = backfill_task_batches(conn, dry_run=False)
        conn.commit()
        log(f"migration completed, backfilled {created} historical batches")
    except Exception:
        if not dry_run:
            conn.rollback()
        raise
    finally:
        conn.close()


def main() -> None:
    args = parse_args()
    migrate(db_path=args.db.resolve(), dry_run=args.dry_run, skip_backup=args.skip_backup)


if __name__ == "__main__":
    main()
