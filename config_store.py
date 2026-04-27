"""
数据库配置中心
==============

用于承载产品化第一阶段的基础配置数据：

- accounts: 账户与凭证
- devices: 设备与模拟器资源
- task_templates: 账户默认任务模板
- ipo_tasks: IPO 股票任务明细

当前实现优先追求平滑迁移，尽量兼容现有 collector.py 的 tuple 输出结构。
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "config.db")

TASK_STATUS_QUEUED = "queued"
TASK_STATUS_ASSIGNED = "assigned"
TASK_STATUS_RUNNING = "running"
TASK_STATUS_SAVING_RESULT = "saving_result"
TASK_STATUS_SUCCESS = "success"
TASK_STATUS_FAILED = "failed"
TASK_STATUS_CANCELLED = "cancelled"

TASK_TERMINAL_STATUSES = {
    TASK_STATUS_SUCCESS,
    TASK_STATUS_FAILED,
    TASK_STATUS_CANCELLED,
}


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _encode_secret(value: str) -> str:
    """过渡期凭证混淆。后续可替换为真正的加密方案。"""
    raw = (value or "").encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def _decode_secret(value: str) -> str:
    if not value:
        return ""
    try:
        return base64.b64decode(value.encode("ascii")).decode("utf-8")
    except Exception:
        return ""


def _row_to_dict(row):
    return dict(row) if row is not None else None


def _bool_or_none(value):
    if value is None:
        return None
    return bool(value)


def _split_csv(value: str) -> list[str] | None:
    raw = str(value or "").strip().replace("，", ",")
    if not raw:
        return None
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items or None


def init_config_tables():
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS devices (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                name           TEXT NOT NULL,
                serial         TEXT DEFAULT '',
                device_type    TEXT NOT NULL DEFAULT 'android',
                mode           TEXT NOT NULL DEFAULT 'local',
                emulator_index INTEGER,
                status         TEXT NOT NULL DEFAULT 'idle',
                current_task_id INTEGER,
                enabled        INTEGER NOT NULL DEFAULT 1,
                metadata_json  TEXT NOT NULL DEFAULT '{}',
                last_seen_at   TEXT,
                created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                username           TEXT NOT NULL UNIQUE,
                password_encrypted TEXT NOT NULL DEFAULT '',
                real_name          TEXT NOT NULL DEFAULT '',
                display_name       TEXT NOT NULL DEFAULT '',
                enabled            INTEGER NOT NULL DEFAULT 1,
                device_id          INTEGER,
                created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(device_id) REFERENCES devices(id)
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS task_templates (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                name              TEXT NOT NULL,
                account_id        INTEGER NOT NULL,
                task_type         TEXT NOT NULL DEFAULT 'collect',
                fetch_coupon      INTEGER,
                get_position      INTEGER,
                fetch_ipo         INTEGER,
                subscribe_ipo     INTEGER,
                cancel_ipo_codes  TEXT NOT NULL DEFAULT '',
                config_json       TEXT NOT NULL DEFAULT '{}',
                enabled           INTEGER NOT NULL DEFAULT 1,
                created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS ipo_tasks (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                template_id  INTEGER NOT NULL,
                stock_code   TEXT NOT NULL,
                target_qty   TEXT NOT NULL DEFAULT 'max',
                enabled      INTEGER NOT NULL DEFAULT 1,
                sort_order   INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(template_id) REFERENCES task_templates(id)
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS task_instances (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                task_type     TEXT NOT NULL DEFAULT 'collect',
                account_id    INTEGER NOT NULL,
                template_id   INTEGER,
                device_id     INTEGER,
                status        TEXT NOT NULL DEFAULT 'queued',
                priority      INTEGER NOT NULL DEFAULT 100,
                context_json  TEXT NOT NULL DEFAULT '{}',
                result_json   TEXT NOT NULL DEFAULT '{}',
                error_message TEXT NOT NULL DEFAULT '',
                retry_count   INTEGER NOT NULL DEFAULT 0,
                requested_by  TEXT NOT NULL DEFAULT 'system',
                created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                started_at    TEXT,
                finished_at   TEXT,
                updated_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(account_id) REFERENCES accounts(id),
                FOREIGN KEY(template_id) REFERENCES task_templates(id),
                FOREIGN KEY(device_id) REFERENCES devices(id)
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS task_steps (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                task_instance_id INTEGER NOT NULL,
                step_name        TEXT NOT NULL,
                status           TEXT NOT NULL,
                payload_json     TEXT NOT NULL DEFAULT '{}',
                error_message    TEXT NOT NULL DEFAULT '',
                created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(task_instance_id) REFERENCES task_instances(id)
            )
            """
        )
        device_columns = set()
        for row in db.execute("PRAGMA table_info(devices)").fetchall():
            try:
                device_columns.add(row["name"])
            except Exception:
                if len(row) > 1:
                    device_columns.add(row[1])
        if "current_task_id" not in device_columns:
            try:
                db.execute("ALTER TABLE devices ADD COLUMN current_task_id INTEGER")
            except sqlite3.OperationalError as e:
                if "duplicate column name" not in str(e).lower():
                    raise


def list_devices() -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            """
            SELECT id, name, serial, device_type, mode, emulator_index,
                   status, current_task_id, enabled, metadata_json, last_seen_at,
                   created_at, updated_at
            FROM devices
            ORDER BY id DESC
            """
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def create_device(payload: dict) -> dict:
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO devices
                (name, serial, device_type, mode, emulator_index,
                 status, current_task_id, enabled, metadata_json, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(payload.get("name") or "").strip(),
                str(payload.get("serial") or "").strip(),
                str(payload.get("device_type") or "android").strip() or "android",
                str(payload.get("mode") or "local").strip() or "local",
                payload.get("emulator_index"),
                str(payload.get("status") or "idle").strip() or "idle",
                payload.get("current_task_id"),
                1 if payload.get("enabled", True) else 0,
                json.dumps(payload.get("metadata") or {}, ensure_ascii=False),
                payload.get("last_seen_at"),
            ),
        )
        device_id = cur.lastrowid
        row = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return _row_to_dict(row)


def update_device(device_id: int, payload: dict) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        metadata = payload.get("metadata")
        db.execute(
            """
            UPDATE devices
            SET name = ?, serial = ?, device_type = ?, mode = ?, emulator_index = ?,
                status = ?, current_task_id = ?, enabled = ?, metadata_json = ?, last_seen_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                str(payload.get("name", current["name"]) or "").strip(),
                str(payload.get("serial", current["serial"]) or "").strip(),
                str(payload.get("device_type", current["device_type"]) or "android").strip() or "android",
                str(payload.get("mode", current["mode"]) or "local").strip() or "local",
                payload.get("emulator_index", current["emulator_index"]),
                str(payload.get("status", current["status"]) or "idle").strip() or "idle",
                payload.get("current_task_id", current.get("current_task_id")),
                1 if payload.get("enabled", bool(current["enabled"])) else 0,
                json.dumps(metadata if metadata is not None else json.loads(current["metadata_json"] or "{}"), ensure_ascii=False),
                payload.get("last_seen_at", current["last_seen_at"]),
                device_id,
            ),
        )
        row = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return _row_to_dict(row)


def delete_device(device_id: int) -> bool:
    with get_db() as db:
        device = db.execute("SELECT current_task_id FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not device:
            return False
        if device["current_task_id"]:
            raise ValueError(f"device {device_id} is occupied by task #{device['current_task_id']}")
        account_ref = db.execute("SELECT COUNT(1) AS cnt FROM accounts WHERE device_id = ?", (device_id,)).fetchone()
        if int(account_ref["cnt"] or 0) > 0:
            raise ValueError("device is still linked to accounts")
        cur = db.execute("DELETE FROM devices WHERE id = ?", (device_id,))
    return cur.rowcount > 0


def list_accounts() -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            """
            SELECT a.id, a.username, a.real_name, a.display_name, a.enabled, a.device_id,
                   a.created_at, a.updated_at,
                   d.name AS device_name, d.serial AS device_serial,
                   CASE WHEN LENGTH(a.password_encrypted) > 0 THEN 1 ELSE 0 END AS has_password
            FROM accounts a
            LEFT JOIN devices d ON d.id = a.device_id
            ORDER BY a.id DESC
            """
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_account(account_id: int) -> dict | None:
    with get_db() as db:
        row = db.execute(
            """
            SELECT a.id, a.username, a.real_name, a.display_name, a.enabled, a.device_id,
                   a.created_at, a.updated_at,
                   d.name AS device_name, d.serial AS device_serial,
                   CASE WHEN LENGTH(a.password_encrypted) > 0 THEN 1 ELSE 0 END AS has_password
            FROM accounts a
            LEFT JOIN devices d ON d.id = a.device_id
            WHERE a.id = ?
            """,
            (account_id,),
        ).fetchone()
    return _row_to_dict(row)


def create_account(payload: dict) -> dict:
    password = str(payload.get("password") or "").strip()
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO accounts
                (username, password_encrypted, real_name, display_name, enabled, device_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                str(payload.get("username") or "").strip(),
                _encode_secret(password),
                str(payload.get("real_name") or "").strip(),
                str(payload.get("display_name") or "").strip(),
                1 if payload.get("enabled", True) else 0,
                payload.get("device_id"),
            ),
        )
        account_id = cur.lastrowid
        row = db.execute(
            """
            SELECT id, username, real_name, display_name, enabled, device_id,
                   created_at, updated_at,
                   CASE WHEN LENGTH(password_encrypted) > 0 THEN 1 ELSE 0 END AS has_password
            FROM accounts WHERE id = ?
            """,
            (account_id,),
        ).fetchone()
    return _row_to_dict(row)


def update_account(account_id: int, payload: dict) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        password_encrypted = current["password_encrypted"]
        if "password" in payload:
            password_encrypted = _encode_secret(str(payload.get("password") or "").strip())
        db.execute(
            """
            UPDATE accounts
            SET username = ?, password_encrypted = ?, real_name = ?, display_name = ?,
                enabled = ?, device_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                str(payload.get("username", current["username"]) or "").strip(),
                password_encrypted,
                str(payload.get("real_name", current["real_name"]) or "").strip(),
                str(payload.get("display_name", current["display_name"]) or "").strip(),
                1 if payload.get("enabled", bool(current["enabled"])) else 0,
                payload.get("device_id", current["device_id"]),
                account_id,
            ),
        )
        row = db.execute(
            """
            SELECT id, username, real_name, display_name, enabled, device_id,
                   created_at, updated_at,
                   CASE WHEN LENGTH(password_encrypted) > 0 THEN 1 ELSE 0 END AS has_password
            FROM accounts WHERE id = ?
            """,
            (account_id,),
        ).fetchone()
    return _row_to_dict(row)


def delete_account(account_id: int) -> bool:
    with get_db() as db:
        task_ref = db.execute("SELECT COUNT(1) AS cnt FROM task_instances WHERE account_id = ?", (account_id,)).fetchone()
        if int(task_ref["cnt"] or 0) > 0:
            raise ValueError("account still has task history")
        db.execute("DELETE FROM ipo_tasks WHERE template_id IN (SELECT id FROM task_templates WHERE account_id = ?)", (account_id,))
        db.execute("DELETE FROM task_templates WHERE account_id = ?", (account_id,))
        cur = db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    return cur.rowcount > 0


def list_task_templates() -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            """
            SELECT t.id, t.name, t.account_id, t.task_type, t.fetch_coupon, t.get_position,
                   t.fetch_ipo, t.subscribe_ipo, t.cancel_ipo_codes, t.config_json,
                   t.enabled, t.created_at, t.updated_at,
                   a.username, a.real_name
            FROM task_templates t
            INNER JOIN accounts a ON a.id = t.account_id
            ORDER BY t.id DESC
            """
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["config"] = _parse_template_config(item.get("config_json"))
            ipo_rows = db.execute(
                """
                SELECT id, stock_code, target_qty, enabled, sort_order
                FROM ipo_tasks
                WHERE template_id = ?
                ORDER BY sort_order ASC, id ASC
                """,
                (item["id"],),
            ).fetchall()
            item["ipo_tasks"] = [dict(ipo_row) for ipo_row in ipo_rows]
            result.append(item)
    return result


def _replace_ipo_tasks(db, template_id: int, ipo_items: list[dict]):
    db.execute("DELETE FROM ipo_tasks WHERE template_id = ?", (template_id,))
    for idx, item in enumerate(ipo_items or []):
        stock_code = str(item.get("stock_code") or "").strip()
        if not stock_code:
            continue
        db.execute(
            """
            INSERT INTO ipo_tasks (template_id, stock_code, target_qty, enabled, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                template_id,
                stock_code,
                str(item.get("target_qty") or "max").strip() or "max",
                1 if item.get("enabled", True) else 0,
                int(item.get("sort_order", idx)),
            ),
        )


def _parse_template_config(value) -> dict:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def create_task_template(payload: dict) -> dict:
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO task_templates
                (name, account_id, task_type, fetch_coupon, get_position, fetch_ipo,
                 subscribe_ipo, cancel_ipo_codes, config_json, enabled)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(payload.get("name") or "").strip(),
                payload.get("account_id"),
                str(payload.get("task_type") or "collect").strip() or "collect",
                payload.get("fetch_coupon"),
                payload.get("get_position"),
                payload.get("fetch_ipo"),
                payload.get("subscribe_ipo"),
                str(payload.get("cancel_ipo_codes") or "").strip(),
                json.dumps(payload.get("config") or {}, ensure_ascii=False),
                1 if payload.get("enabled", True) else 0,
            ),
        )
        template_id = cur.lastrowid
        _replace_ipo_tasks(db, template_id, payload.get("ipo_tasks") or [])
    return next(item for item in list_task_templates() if item["id"] == template_id)


def update_task_template(template_id: int, payload: dict) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM task_templates WHERE id = ?", (template_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        config_value = payload.get("config")
        db.execute(
            """
            UPDATE task_templates
            SET name = ?, account_id = ?, task_type = ?, fetch_coupon = ?, get_position = ?,
                fetch_ipo = ?, subscribe_ipo = ?, cancel_ipo_codes = ?, config_json = ?,
                enabled = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                str(payload.get("name", current["name"]) or "").strip(),
                payload.get("account_id", current["account_id"]),
                str(payload.get("task_type", current["task_type"]) or "collect").strip() or "collect",
                payload.get("fetch_coupon", current["fetch_coupon"]),
                payload.get("get_position", current["get_position"]),
                payload.get("fetch_ipo", current["fetch_ipo"]),
                payload.get("subscribe_ipo", current["subscribe_ipo"]),
                str(payload.get("cancel_ipo_codes", current["cancel_ipo_codes"]) or "").strip(),
                json.dumps(config_value if config_value is not None else json.loads(current["config_json"] or "{}"), ensure_ascii=False),
                1 if payload.get("enabled", bool(current["enabled"])) else 0,
                template_id,
            ),
        )
        if "ipo_tasks" in payload:
            _replace_ipo_tasks(db, template_id, payload.get("ipo_tasks") or [])
    return next((item for item in list_task_templates() if item["id"] == template_id), None)


def delete_task_template(template_id: int) -> bool:
    with get_db() as db:
        task_ref = db.execute("SELECT COUNT(1) AS cnt FROM task_instances WHERE template_id = ?", (template_id,)).fetchone()
        if int(task_ref["cnt"] or 0) > 0:
            raise ValueError("template still has task history")
        db.execute("DELETE FROM ipo_tasks WHERE template_id = ?", (template_id,))
        cur = db.execute("DELETE FROM task_templates WHERE id = ?", (template_id,))
    return cur.rowcount > 0


def fetch_runtime_accounts() -> list[tuple]:
    """
    返回兼容 collector.py 的结构：
    [(username, password, real_name, tasks, cfg_flags, emu_index), ...]
    """
    with get_db() as db:
        rows = db.execute(
            """
            SELECT a.id AS account_id, a.username, a.password_encrypted, a.real_name,
                   a.enabled AS account_enabled,
                   d.id AS device_id, d.name AS device_name, d.serial, d.mode,
                   d.emulator_index, d.enabled AS device_enabled,
                   t.id AS template_id, t.fetch_coupon, t.get_position, t.fetch_ipo,
                   t.subscribe_ipo, t.cancel_ipo_codes, t.config_json, t.enabled AS template_enabled
            FROM accounts a
            LEFT JOIN devices d ON d.id = a.device_id
            LEFT JOIN task_templates t
                   ON t.account_id = a.id AND t.enabled = 1
            WHERE a.enabled = 1
            ORDER BY a.id ASC, t.id ASC
            """
        ).fetchall()

        seen_accounts = set()
        results = []
        for row in rows:
            item = dict(row)
            account_id = item["account_id"]
            if account_id in seen_accounts:
                continue
            seen_accounts.add(account_id)

            password = _decode_secret(item["password_encrypted"])
            if not password:
                continue

            if item["device_id"] is not None and not item["device_enabled"]:
                continue

            template_id = item["template_id"]
            tasks = []
            cfg_flags = {
                "fetch_coupon": _bool_or_none(item["fetch_coupon"]),
                "get_position": _bool_or_none(item["get_position"]),
                "fetch_ipo": _bool_or_none(item["fetch_ipo"]),
                "subscribe_ipo": _bool_or_none(item["subscribe_ipo"]),
                "cancel_ipo": _split_csv(item["cancel_ipo_codes"]),
            }
            cfg_flags.update(_parse_template_config(item.get("config_json")))
            if template_id is not None:
                ipo_rows = db.execute(
                    """
                    SELECT stock_code, target_qty
                    FROM ipo_tasks
                    WHERE template_id = ? AND enabled = 1
                    ORDER BY sort_order ASC, id ASC
                    """,
                    (template_id,),
                ).fetchall()
                tasks = [(ipo_row["stock_code"], ipo_row["target_qty"]) for ipo_row in ipo_rows]

            results.append(
                (
                    item["username"],
                    password,
                    item["real_name"] or "",
                    tasks,
                    cfg_flags,
                    item["emulator_index"],
                )
            )
    return results


def get_runtime_account(account_id: int, template_id: int | None = None) -> tuple | None:
    with get_db() as db:
        account = db.execute(
            """
            SELECT a.id AS account_id, a.username, a.password_encrypted, a.real_name,
                   a.enabled AS account_enabled,
                   d.id AS device_id, d.serial, d.mode, d.emulator_index, d.enabled AS device_enabled
            FROM accounts a
            LEFT JOIN devices d ON d.id = a.device_id
            WHERE a.id = ? AND a.enabled = 1
            """,
            (account_id,),
        ).fetchone()
        if not account:
            return None
        account = dict(account)
        password = _decode_secret(account["password_encrypted"])
        if not password:
            return None
        if account["device_id"] is not None and not account["device_enabled"]:
            return None

        template = None
        if template_id:
            template = db.execute(
                """
                SELECT *
                FROM task_templates
                WHERE id = ? AND account_id = ? AND enabled = 1
                """,
                (template_id, account_id),
            ).fetchone()
        else:
            template = db.execute(
                """
                SELECT *
                FROM task_templates
                WHERE account_id = ? AND enabled = 1
                ORDER BY id ASC
                LIMIT 1
                """,
                (account_id,),
            ).fetchone()

        cfg_flags = {
            "fetch_coupon": None,
            "get_position": None,
            "fetch_ipo": None,
            "subscribe_ipo": None,
            "cancel_ipo": None,
        }
        tasks = []
        if template:
            template = dict(template)
            cfg_flags = {
                "fetch_coupon": _bool_or_none(template["fetch_coupon"]),
                "get_position": _bool_or_none(template["get_position"]),
                "fetch_ipo": _bool_or_none(template["fetch_ipo"]),
                "subscribe_ipo": _bool_or_none(template["subscribe_ipo"]),
                "cancel_ipo": _split_csv(template["cancel_ipo_codes"]),
            }
            cfg_flags.update(_parse_template_config(template.get("config_json")))
            ipo_rows = db.execute(
                """
                SELECT stock_code, target_qty
                FROM ipo_tasks
                WHERE template_id = ? AND enabled = 1
                ORDER BY sort_order ASC, id ASC
                """,
                (template["id"],),
            ).fetchall()
            tasks = [(ipo_row["stock_code"], ipo_row["target_qty"]) for ipo_row in ipo_rows]

        return (
            account["username"],
            password,
            account["real_name"] or "",
            tasks,
            cfg_flags,
            account["emulator_index"],
        )


def list_task_instances(limit: int = 200) -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            """
            SELECT t.id, t.task_type, t.account_id, t.template_id, t.device_id, t.status,
                   t.priority, t.context_json, t.result_json, t.error_message,
                   t.retry_count, t.requested_by, t.created_at, t.started_at,
                   t.finished_at, t.updated_at,
                   a.username, a.real_name
            FROM task_instances t
            INNER JOIN accounts a ON a.id = t.account_id
            ORDER BY t.priority ASC, t.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_task_instance(task_id: int) -> dict | None:
    items = [item for item in list_task_instances(limit=1000) if item["id"] == task_id]
    return items[0] if items else None


def list_task_steps(task_id: int) -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            """
            SELECT id, task_instance_id, step_name, status, payload_json, error_message, created_at
            FROM task_steps
            WHERE task_instance_id = ?
            ORDER BY id ASC
            """,
            (task_id,),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def create_task_instance(payload: dict) -> dict:
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO task_instances
                (task_type, account_id, template_id, device_id, status, priority,
                 context_json, result_json, error_message, retry_count, requested_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(payload.get("task_type") or "collect").strip() or "collect",
                payload.get("account_id"),
                payload.get("template_id"),
                payload.get("device_id"),
                str(payload.get("status") or "queued").strip() or "queued",
                int(payload.get("priority", 100)),
                json.dumps(payload.get("context") or {}, ensure_ascii=False),
                json.dumps(payload.get("result") or {}, ensure_ascii=False),
                str(payload.get("error_message") or "").strip(),
                int(payload.get("retry_count", 0)),
                str(payload.get("requested_by") or "system").strip() or "system",
            ),
        )
        task_id = cur.lastrowid
    return get_task_instance(task_id)


def update_task_instance(task_id: int, payload: dict) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        context_value = payload.get("context")
        result_value = payload.get("result")
        db.execute(
            """
            UPDATE task_instances
            SET task_type = ?, account_id = ?, template_id = ?, device_id = ?, status = ?,
                priority = ?, context_json = ?, result_json = ?, error_message = ?,
                retry_count = ?, requested_by = ?, started_at = ?, finished_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                str(payload.get("task_type", current["task_type"]) or "collect").strip() or "collect",
                payload.get("account_id", current["account_id"]),
                payload.get("template_id", current["template_id"]),
                payload.get("device_id", current["device_id"]),
                str(payload.get("status", current["status"]) or "queued").strip() or "queued",
                int(payload.get("priority", current["priority"])),
                json.dumps(context_value if context_value is not None else json.loads(current["context_json"] or "{}"), ensure_ascii=False),
                json.dumps(result_value if result_value is not None else json.loads(current["result_json"] or "{}"), ensure_ascii=False),
                str(payload.get("error_message", current["error_message"]) or "").strip(),
                int(payload.get("retry_count", current["retry_count"])),
                str(payload.get("requested_by", current["requested_by"]) or "system").strip() or "system",
                payload.get("started_at", current["started_at"]),
                payload.get("finished_at", current["finished_at"]),
                task_id,
            ),
        )
    return get_task_instance(task_id)


def append_task_step(task_id: int, step_name: str, status: str, payload: dict | None = None, error_message: str = "") -> dict:
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO task_steps
                (task_instance_id, step_name, status, payload_json, error_message)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                task_id,
                str(step_name or "").strip(),
                str(status or "").strip(),
                json.dumps(payload or {}, ensure_ascii=False),
                str(error_message or "").strip(),
            ),
        )
        step_id = cur.lastrowid
        row = db.execute("SELECT * FROM task_steps WHERE id = ?", (step_id,)).fetchone()
    return _row_to_dict(row)


def count_task_instances_by_status(status: str) -> int:
    with get_db() as db:
        row = db.execute(
            "SELECT COUNT(1) AS cnt FROM task_instances WHERE status = ?",
            (status,),
        ).fetchone()
    return int(row["cnt"] if row else 0)


def _normalize_task_status(value: str) -> str:
    return str(value or "").strip()


def _task_transition_map() -> dict[str, set[str]]:
    return {
        TASK_STATUS_QUEUED: {TASK_STATUS_ASSIGNED, TASK_STATUS_CANCELLED, TASK_STATUS_FAILED},
        TASK_STATUS_ASSIGNED: {TASK_STATUS_RUNNING, TASK_STATUS_CANCELLED, TASK_STATUS_FAILED, TASK_STATUS_QUEUED},
        TASK_STATUS_RUNNING: {TASK_STATUS_SAVING_RESULT, TASK_STATUS_CANCELLED, TASK_STATUS_FAILED},
        TASK_STATUS_SAVING_RESULT: {TASK_STATUS_SUCCESS, TASK_STATUS_FAILED},
        TASK_STATUS_SUCCESS: set(),
        TASK_STATUS_FAILED: {TASK_STATUS_QUEUED},
        TASK_STATUS_CANCELLED: {TASK_STATUS_QUEUED},
    }


def get_task_allowed_actions(item: dict | None) -> dict[str, bool]:
    status = _normalize_task_status(item.get("status") if item else "")
    return {
        "assign": status in {TASK_STATUS_QUEUED, TASK_STATUS_ASSIGNED},
        "cancel": status in {TASK_STATUS_QUEUED, TASK_STATUS_ASSIGNED, TASK_STATUS_RUNNING},
        "retry": status in {TASK_STATUS_FAILED, TASK_STATUS_CANCELLED},
        "start": status == TASK_STATUS_ASSIGNED,
        "saving_result": status == TASK_STATUS_RUNNING,
        "finish_success": status == TASK_STATUS_SAVING_RESULT,
        "finish_failed": status in {TASK_STATUS_QUEUED, TASK_STATUS_ASSIGNED, TASK_STATUS_RUNNING, TASK_STATUS_SAVING_RESULT},
    }


def _assert_task_transition(current_status: str, next_status: str, action: str) -> None:
    normalized_current = _normalize_task_status(current_status)
    normalized_next = _normalize_task_status(next_status)
    if normalized_current == normalized_next:
        return

    allowed = _task_transition_map().get(normalized_current, set())
    if normalized_next not in allowed:
        raise ValueError(f"invalid task transition for {action}: {normalized_current} -> {normalized_next}")


def list_task_instances_by_status(status: str, limit: int = 20) -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            """
            SELECT id, task_type, account_id, template_id, device_id, status,
                   priority, context_json, result_json, error_message,
                   retry_count, requested_by, created_at, started_at,
                   finished_at, updated_at
            FROM task_instances
            WHERE status = ?
            ORDER BY priority ASC, id ASC
            LIMIT ?
            """,
            (status, limit),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def mark_task_assigned(task_id: int, device_id: int | None = None) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        context = json.loads(current.get("context_json") or "{}")
        if isinstance(context, dict) and "queue_wait" in context:
            context.pop("queue_wait", None)
        if isinstance(context, dict) and "auto_retry" in context:
            context.pop("auto_retry", None)
        _assert_task_transition(current.get("status"), TASK_STATUS_ASSIGNED, "assign")
        assigned_device_id = current.get("device_id")

        if device_id is not None:
            target_device = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
            if not target_device:
                raise ValueError("device not found")
            target_device = dict(target_device)
            if not int(target_device.get("enabled") or 0):
                raise ValueError("device is disabled")
            current_task_id = target_device.get("current_task_id")
            if current_task_id and int(current_task_id) != int(task_id):
                raise ValueError(f"device {device_id} is occupied by task #{current_task_id}")

            if assigned_device_id and int(assigned_device_id) != int(device_id):
                db.execute(
                    """
                    UPDATE devices
                    SET status = 'idle',
                        current_task_id = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND current_task_id = ?
                    """,
                    (assigned_device_id, task_id),
                )

            db.execute(
                """
                UPDATE devices
                SET status = 'busy',
                    current_task_id = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (task_id, device_id),
            )
            assigned_device_id = device_id

        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                device_id = ?,
                context_json = ?,
                error_message = '',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (TASK_STATUS_ASSIGNED, assigned_device_id, json.dumps(context, ensure_ascii=False), task_id),
        )
    return get_task_instance(task_id)


def acquire_device_for_task(task_id: int, preferred_device_id: int | None = None, account_id: int | None = None) -> dict | None:
    with get_db() as db:
        candidates = []
        if preferred_device_id:
            candidates.append(preferred_device_id)
        if account_id:
            account = db.execute("SELECT device_id FROM accounts WHERE id = ?", (account_id,)).fetchone()
            if account and account["device_id"] and account["device_id"] not in candidates:
                candidates.append(account["device_id"])

        selected = None
        for device_id in candidates:
            row = db.execute(
                """
                SELECT *
                FROM devices
                WHERE id = ? AND enabled = 1 AND status IN ('idle', 'offline')
                """,
                (device_id,),
            ).fetchone()
            if row:
                selected = dict(row)
                break

        if not selected:
            row = db.execute(
                """
                SELECT *
                FROM devices
                WHERE enabled = 1 AND status = 'idle'
                ORDER BY id ASC
                LIMIT 1
                """
            ).fetchone()
            if row:
                selected = dict(row)

        if not selected:
            return None

        db.execute(
            """
            UPDATE devices
            SET status = 'busy',
                current_task_id = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (task_id, selected["id"]),
        )

        db.execute(
            """
            UPDATE task_instances
            SET device_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (selected["id"], task_id),
        )

        row = db.execute("SELECT * FROM devices WHERE id = ?", (selected["id"],)).fetchone()
    return _row_to_dict(row)


def defer_task_instance(task_id: int, reason: str, context_patch: dict | None = None) -> dict | None:
    with get_db() as db:
        current = db.execute(
            "SELECT status, context_json, retry_count FROM task_instances WHERE id = ?",
            (task_id,),
        ).fetchone()
        if not current:
            return None

        current_status = _normalize_task_status(current["status"])
        if current_status != TASK_STATUS_QUEUED:
            raise ValueError(f"only queued tasks can be deferred, got {current_status}")

        context = json.loads(current["context_json"] or "{}")
        wait_context = context.get("queue_wait") if isinstance(context.get("queue_wait"), dict) else {}
        defer_count = int(wait_context.get("defer_count") or 0) + 1
        wait_context.update(
            {
                "reason": str(reason or "").strip(),
                "defer_count": defer_count,
                "last_deferred_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        if isinstance(context_patch, dict):
            wait_context.update(context_patch)
        context["queue_wait"] = wait_context

        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                context_json = ?,
                error_message = ?,
                device_id = NULL,
                started_at = NULL,
                finished_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                TASK_STATUS_QUEUED,
                json.dumps(context, ensure_ascii=False),
                str(reason or "").strip(),
                task_id,
            ),
        )
    return get_task_instance(task_id)


def release_device_for_task(task_id: int, next_status: str = "idle") -> bool:
    with get_db() as db:
        row = db.execute(
            "SELECT id FROM devices WHERE current_task_id = ?",
            (task_id,),
        ).fetchone()
        if not row:
            return False
        db.execute(
            """
            UPDATE devices
            SET status = ?, current_task_id = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (next_status, row["id"]),
        )
    return True


def force_reset_device_runtime(device_id: int, next_status: str = "idle") -> tuple[dict | None, int | None]:
    with get_db() as db:
        current = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not current:
            return None, None
        current = dict(current)
        previous_task_id = current.get("current_task_id")
        metadata = json.loads(current.get("metadata_json") or "{}")
        metadata["last_manual_reset"] = {
            "status": str(next_status or "idle").strip() or "idle",
            "at": datetime.now().isoformat(timespec="seconds"),
            "previous_task_id": previous_task_id,
        }
        db.execute(
            """
            UPDATE devices
            SET status = ?,
                current_task_id = NULL,
                metadata_json = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                str(next_status or "idle").strip() or "idle",
                json.dumps(metadata, ensure_ascii=False),
                device_id,
            ),
        )
        row = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return _row_to_dict(row), int(previous_task_id) if previous_task_id else None


def mark_task_running(task_id: int) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT status FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        _assert_task_transition(current["status"], TASK_STATUS_RUNNING, "start")
        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                started_at = COALESCE(started_at, CURRENT_TIMESTAMP),
                finished_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (TASK_STATUS_RUNNING, task_id),
        )
    return get_task_instance(task_id)


def mark_task_saving_result(task_id: int, result: dict | None = None) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT status, result_json FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        _assert_task_transition(current["status"], TASK_STATUS_SAVING_RESULT, "saving_result")
        current_result = json.loads(current["result_json"] or "{}")
        final_result = result if result is not None else current_result
        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                result_json = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (TASK_STATUS_SAVING_RESULT, json.dumps(final_result, ensure_ascii=False), task_id),
        )
    return get_task_instance(task_id)


def mark_task_finished(task_id: int, status: str, error_message: str = "", result: dict | None = None) -> dict | None:
    with get_db() as db:
        target_status = _normalize_task_status(status)
        current = db.execute("SELECT status, result_json, retry_count FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        _assert_task_transition(current["status"], target_status, "finish")
        current_result = json.loads(current["result_json"] or "{}")
        final_result = result if result is not None else current_result
        retry_count = int(current["retry_count"] or 0)
        if target_status == TASK_STATUS_FAILED:
            retry_count += 1
        db.execute(
            """
            UPDATE task_instances
            SET status = ?, error_message = ?, result_json = ?, retry_count = ?,
                finished_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                target_status,
                str(error_message or "").strip(),
                json.dumps(final_result, ensure_ascii=False),
                retry_count,
                task_id,
            ),
        )
        if target_status == TASK_STATUS_SUCCESS:
            db.execute(
                """
                UPDATE devices
                SET status = 'idle',
                    current_task_id = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE current_task_id = ?
                """,
                (task_id,),
            )
        elif target_status == TASK_STATUS_FAILED:
            db.execute(
                """
                UPDATE devices
                SET status = 'error',
                    current_task_id = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE current_task_id = ?
                """,
                (task_id,),
            )
    return get_task_instance(task_id)


def retry_task_instance(task_id: int) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        context = json.loads(current.get("context_json") or "{}")
        if isinstance(context, dict) and "queue_wait" in context:
            context.pop("queue_wait", None)
        if isinstance(context, dict) and "auto_retry" in context:
            context.pop("auto_retry", None)
        _assert_task_transition(current.get("status"), TASK_STATUS_QUEUED, "retry")
        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                context_json = ?,
                error_message = '',
                device_id = NULL,
                started_at = NULL,
                finished_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (TASK_STATUS_QUEUED, json.dumps(context, ensure_ascii=False), task_id),
        )
        db.execute(
            """
            UPDATE devices
            SET status = 'idle',
                current_task_id = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE current_task_id = ?
            """,
            (task_id,),
        )
    return get_task_instance(task_id)


def requeue_task_instance(task_id: int, reason: str = "", context_patch: dict | None = None) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        current = dict(current)

        current_status = _normalize_task_status(current.get("status"))
        if current_status == TASK_STATUS_SUCCESS:
            raise ValueError("success task cannot be requeued")

        context = json.loads(current.get("context_json") or "{}")
        if isinstance(context, dict) and "queue_wait" in context:
            context.pop("queue_wait", None)
        if not isinstance(context, dict):
            context = {}

        recovery_context = context.get("manual_recovery") if isinstance(context.get("manual_recovery"), dict) else {}
        recovery_context.update(
            {
                "reason": str(reason or "").strip(),
                "requeued_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "from_status": current_status,
            }
        )
        if isinstance(context_patch, dict):
            recovery_context.update(context_patch)
        context["manual_recovery"] = recovery_context

        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                context_json = ?,
                error_message = ?,
                device_id = NULL,
                started_at = NULL,
                finished_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                TASK_STATUS_QUEUED,
                json.dumps(context, ensure_ascii=False),
                str(reason or "").strip(),
                task_id,
            ),
        )
        db.execute(
            """
            UPDATE devices
            SET status = 'idle',
                current_task_id = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE current_task_id = ?
            """,
            (task_id,),
        )
    return get_task_instance(task_id)


def cancel_task_instance(task_id: int) -> dict | None:
    with get_db() as db:
        current = db.execute("SELECT * FROM task_instances WHERE id = ?", (task_id,)).fetchone()
        if not current:
            return None
        current = dict(current)
        _assert_task_transition(current.get("status"), TASK_STATUS_CANCELLED, "cancel")
        assigned_device_id = current.get("device_id")
        if assigned_device_id:
            db.execute(
                """
                UPDATE devices
                SET status = 'idle',
                    current_task_id = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND current_task_id = ?
                """,
                (assigned_device_id, task_id),
            )
        db.execute(
            """
            UPDATE task_instances
            SET status = ?,
                finished_at = COALESCE(finished_at, CURRENT_TIMESTAMP),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (TASK_STATUS_CANCELLED, task_id),
        )
    return get_task_instance(task_id)
