"""
Data Server
===========

当前同时承担两类职责：

1. 采集结果接收、持久化和展示
2. 产品化第一阶段的后台配置 API
"""

import json
import importlib.util
import logging
import os
import sqlite3
import subprocess
import shutil
import sys
from contextlib import contextmanager
from datetime import datetime

from flask import Flask, jsonify, request, send_file
from dotenv import load_dotenv, set_key

from config_store import (
    append_task_step,
    cancel_task_instance,
    count_task_instances_by_status,
    create_account,
    create_task_batch,
    create_task_instances_for_batch,
    create_device,
    create_task_instance,
    create_task_template,
    delete_account,
    delete_device,
    delete_task_template,
    get_account,
    get_task_batch,
    get_task_instance,
    get_task_allowed_actions,
    get_task_template,
    init_config_tables,
    list_accounts,
    list_batch_task_instances,
    list_task_batches,
    list_devices,
    list_task_instances,
    list_task_steps,
    list_task_templates,
    mark_task_assigned,
    mark_task_finished,
    mark_task_running,
    retry_task_instance,
    requeue_task_instance,
    refresh_task_batch_summary,
    mark_task_saving_result,
    force_reset_device_runtime,
    update_account,
    update_task_batch,
    update_device,
    update_task_instance,
    update_task_template,
)

app = Flask(__name__)
logger = logging.getLogger(__name__)

load_dotenv(override=True)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data.db")
FRONTEND_DIST_DIR = os.path.join(BASE_DIR, "frontend", "dist")
LOG_DIR = os.path.join(BASE_DIR, "log")
RUNTIME_DIR = os.path.join(BASE_DIR, "runtime")
WORKER_STATE_FILE = os.path.join(RUNTIME_DIR, "task_worker.json")
ENV_FILE = os.path.join(BASE_DIR, ".env")

MANAGED_ENV_FIELDS = [
    {
        "key": "USE_HTTP_MODE",
        "label": "HTTP mode",
        "kind": "boolean",
        "description": "是否启用 HTTP 模式。启用后优先走接口链路，关闭后更偏向本地设备直连执行。",
        "default": "false",
        "placeholder": "true / false",
    },
    {
        "key": "ENABLE_EXCEL_FALLBACK",
        "label": "Excel fallback",
        "kind": "boolean",
        "description": "是否允许在数据库缺少配置时回退读取 Excel。建议个人过渡期启用，稳定后关闭。",
        "default": "false",
        "placeholder": "true / false",
    },
    {
        "key": "DEVICE_SERIAL",
        "label": "Device serial",
        "kind": "text",
        "description": "真机或远程设备串号。纯 MuMu 本地模式下通常可以留空。",
        "default": "",
        "placeholder": "例如：127.0.0.1:16384 或 adb serial",
    },
    {
        "key": "MUMU_PATH",
        "label": "MuMu path",
        "kind": "text",
        "description": "MuMu 安装目录或可执行文件路径。4A 模式必须正确，后台会检查路径是否存在。",
        "default": "",
        "placeholder": r"例如：D:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell",
    },
    {
        "key": "DATA_API_URL",
        "label": "Data API URL",
        "kind": "text",
        "description": "数据回传接口地址。需要把采集结果推送到外部服务时填写。",
        "default": "",
        "placeholder": "例如：http://127.0.0.1:5002/api",
    },
    {
        "key": "TASK_WORKER_POLL_INTERVAL",
        "label": "Worker poll interval",
        "kind": "number",
        "description": "任务消费器轮询间隔，单位秒。值越小响应越快，值越大越省资源。",
        "default": "5",
        "placeholder": "默认 5",
    },
    {
        "key": "TASK_WORKER_BATCH_LIMIT",
        "label": "Worker batch limit",
        "kind": "number",
        "description": "任务消费器每轮最多领取的任务数。单人单机建议保持 1，避免并发抢设备。",
        "default": "1",
        "placeholder": "默认 1",
    },
]

# 每个账户保留一条最新数据，供前端快速读取
_store: dict = {}


def _normalize_task_template_item(item: dict) -> dict:
    normalized = dict(item or {})
    config = normalized.get("config")
    if not isinstance(config, dict):
        try:
            config = json.loads(normalized.get("config_json") or "{}")
        except Exception:
            config = {}
    normalized["config"] = config if isinstance(config, dict) else {}
    return normalized


def resolve_storage_account(payload: dict) -> str:
    return (
        str(payload.get("配置账户") or "").strip()
        or str(payload.get("登录账号") or "").strip()
        or str(payload.get("账户") or "").strip()
        or "unknown"
    )


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS records (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                account      TEXT NOT NULL,
                date         TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                cash_balance TEXT,
                net_asset    TEXT,
                avail_funds  TEXT,
                market_value TEXT,
                check_trf    TEXT,
                cash_flow    TEXT,
                raw          TEXT
            )
            """
        )
        db.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_acct_date
                ON records(account, date)
            """
        )
    init_config_tables()
    logger.info("[DB] database ready: %s", DB_PATH)


def load_latest_from_db():
    restored = 0
    with get_db() as db:
        rows = db.execute(
            """
            SELECT r.* FROM records r
            INNER JOIN (
                SELECT account, MAX(collected_at) AS max_collected_at
                FROM records GROUP BY account
            ) m ON r.account = m.account AND r.collected_at = m.max_collected_at
            """
        ).fetchall()

    for row in rows:
        acct = row["account"]
        raw = row["raw"]
        if acct and acct != "unknown" and raw:
            try:
                payload = json.loads(raw)
            except Exception as exc:
                logger.warning("[DB] skip invalid stored snapshot for account %s: %s", acct, exc)
                continue
            storage_account = resolve_storage_account(payload)
            if storage_account and storage_account != "unknown":
                _store[storage_account] = payload
                restored += 1

    if restored:
        logger.info("[DB] restored %d latest account snapshots", restored)
    return restored


def save_to_db(payload: dict):
    account = resolve_storage_account(payload)
    collected_at = payload.get("采集时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    date = collected_at[:10]

    with get_db() as db:
        net_asset = payload.get("投资组合总值") or payload.get("资产净值")
        cash_bal = payload.get("总现金结余") or payload.get("可用现金") or payload.get("昨日结存")
        cash_flow = payload.get("即日收支") or payload.get("即时收支")

        db.execute(
            """
            INSERT INTO records
                (account, date, collected_at,
                 cash_balance, net_asset, avail_funds,
                 market_value, check_trf, cash_flow, raw)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account, date) DO UPDATE SET
                collected_at = excluded.collected_at,
                cash_balance = excluded.cash_balance,
                net_asset    = excluded.net_asset,
                avail_funds  = excluded.avail_funds,
                market_value = excluded.market_value,
                check_trf    = excluded.check_trf,
                cash_flow    = excluded.cash_flow,
                raw          = excluded.raw
            """,
            (
                account,
                date,
                collected_at,
                cash_bal,
                net_asset,
                cash_bal,
                payload.get("证券市值"),
                payload.get("支票及转账"),
                cash_flow,
                json.dumps(payload, ensure_ascii=False),
            ),
        )


def _get_json_payload():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, (jsonify({"success": False, "error": "invalid JSON"}), 400)
    return payload, None


def _safe_json_loads(value, default):
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        return value
    try:
        return json.loads(value or "")
    except Exception:
        return default


def _resolve_batch_account_ids(payload: dict) -> list[int]:
    target_scope = str(payload.get("target_scope") or "single_account").strip() or "single_account"
    account_ids = payload.get("account_ids")
    if isinstance(account_ids, list):
        normalized = []
        for item in account_ids:
            try:
                value = int(item)
            except Exception:
                continue
            if value not in normalized:
                normalized.append(value)
        if target_scope in {"single_account", "selected_accounts"}:
            return normalized

    if target_scope == "all_accounts":
        return [item["id"] for item in list_accounts() if bool(item.get("enabled", 1)) and bool(item.get("has_password"))]

    if payload.get("account_id"):
        try:
            return [int(payload.get("account_id"))]
        except Exception:
            return []

    return []


def _enrich_task_batch(item: dict | None, tasks: list[dict] | None = None) -> dict | None:
    if not item:
        return None
    enriched = dict(item)
    enriched["params"] = _safe_json_loads(enriched.get("params_json"), {})
    enriched["summary"] = _safe_json_loads(enriched.get("summary_json"), {})
    if tasks is None:
        tasks = list_batch_task_instances(enriched["id"])
    enriched["task_count"] = len(tasks)
    enriched["success_count"] = sum(1 for task in tasks if task.get("status") == "success")
    enriched["failed_count"] = sum(1 for task in tasks if task.get("status") == "failed")
    enriched["running_count"] = sum(
        1 for task in tasks if task.get("status") in {"running", "saving_result", "assigned"}
    )
    return enriched


def _resolve_template_for_account(account_id: int, template_type: str, template_id: int | None = None) -> dict | None:
    templates = list_task_templates()
    if template_id:
        matched = next((item for item in templates if item["id"] == int(template_id) and item.get("account_id") == account_id), None)
        if matched:
            return matched
    normalized_type = str(template_type or "").strip()
    if normalized_type == "coupon_collect":
        normalized_type = "collect"
    return next(
        (
            item
            for item in templates
            if item.get("account_id") == account_id
            and bool(item.get("enabled", 1))
            and str(item.get("template_type") or item.get("task_type") or "").strip() == normalized_type
        ),
        None,
    )


TASK_STEP_LABELS = {
    "task_created": "任务已创建",
    "task_prepare": "准备运行环境",
    "task_prepare_completed": "准备完成",
    "task_assigned": "设备已分配",
    "task_device_ready": "设备已就绪",
    "task_started": "任务开始执行",
    "task_login_started": "开始登录账号",
    "task_login_completed": "账号登录完成",
    "task_collect_started": "开始业务采集",
    "task_collect_completed": "业务采集完成",
    "task_report_started": "开始回写结果",
    "task_saving_result": "结果写入中",
    "task_report_completed": "结果回写完成",
    "task_completed": "任务完成",
    "task_cancelled": "任务已取消",
    "task_requeued": "任务重新入队",
    "task_updated": "任务配置已更新",
}

TASK_EXECUTION_SEGMENTS = {
    "bootstrap": {"label": "启动 App", "description": "设备连接、环境准备与启动 App。"},
    "login": {"label": "登录", "description": "输入账号密码、处理登录态与验证。"},
    "ui": {"label": "页面识别", "description": "识别页面元素并执行业务采集动作。"},
    "report": {"label": "结果回写", "description": "整理结果并写回接口或数据库。"},
    "queue": {"label": "排队调度", "description": "等待指派、等待设备或等待 Worker。"},
    "finish": {"label": "完成收口", "description": "任务完成、失败收口或取消。"},
    "unknown": {"label": "未知环节", "description": "暂时无法判断更细的执行片段。"},
}

TASK_DIAGNOSTIC_STAGE_THRESHOLDS = {
    "running": 180,
    "saving": 30,
}

TASK_DIAGNOSTIC_STEP_THRESHOLDS = {
    "task_login_started": 60,
    "task_collect_started": 180,
    "task_report_started": 30,
    "task_saving_result": 30,
}


def _task_step_label(step_name: str) -> str:
    normalized = str(step_name or "").strip()
    return TASK_STEP_LABELS.get(normalized, normalized or "-")


def _execution_segment_for_step(step_name: str) -> str:
    normalized = str(step_name or "").strip()
    if normalized in {"task_created", "task_assigned", "task_requeued", "task_updated"}:
        return "queue"
    if normalized in {"task_prepare", "task_prepare_completed", "task_device_ready", "task_started"}:
        return "bootstrap"
    if normalized in {"task_login_started", "task_login_completed"}:
        return "login"
    if normalized in {"task_collect_started", "task_collect_completed"}:
        return "ui"
    if normalized in {"task_report_started", "task_saving_result", "task_report_completed"}:
        return "report"
    if normalized in {"task_completed", "task_cancelled"}:
        return "finish"
    return "unknown"


def _execution_segment_meta(segment_key: str) -> dict:
    normalized = str(segment_key or "").strip() or "unknown"
    meta = TASK_EXECUTION_SEGMENTS.get(normalized, TASK_EXECUTION_SEGMENTS["unknown"])
    return {
        "key": normalized,
        "label": meta["label"],
        "description": meta["description"],
    }


def _execution_segment_for_issue(category: str) -> str:
    normalized = str(category or "").strip()
    if normalized in {"capacity", "auto_retry", "recovery", "cancelled"}:
        return "queue"
    if normalized in {"device", "environment"}:
        return "bootstrap"
    if normalized.startswith("login"):
        return "login"
    if normalized == "ui":
        return "ui"
    if normalized == "report":
        return "report"
    if normalized in {"unknown"}:
        return "unknown"
    return "unknown"


def _parse_task_time(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _seconds_between(start_value: str | None, end_value: str | None) -> int | None:
    start_dt = _parse_task_time(start_value)
    end_dt = _parse_task_time(end_value)
    if not start_dt or not end_dt:
        return None
    return max(int((end_dt - start_dt).total_seconds()), 0)


def _stage_key_for_step(step_name: str) -> str:
    normalized = str(step_name or "").strip()
    if normalized in {"task_created"}:
        return "created"
    if normalized in {"task_assigned", "task_device_ready"}:
        return "assigned"
    if normalized in {
        "task_prepare",
        "task_prepare_completed",
        "task_started",
        "task_login_started",
        "task_login_completed",
        "task_collect_started",
        "task_collect_completed",
    }:
        return "running"
    if normalized in {"task_report_started", "task_saving_result", "task_report_completed"}:
        return "saving"
    if normalized in {"task_completed", "task_cancelled"}:
        return "finished"
    return "other"


def _diagnostic_severity(duration_seconds: int | None, threshold_seconds: int | None) -> str:
    if duration_seconds is None or threshold_seconds is None or threshold_seconds <= 0:
        return "info"
    if duration_seconds >= threshold_seconds * 2:
        return "danger"
    if duration_seconds >= threshold_seconds:
        return "warning"
    return "success"


def _build_task_diagnostics(item: dict, steps: list[dict]) -> dict:
    step_items = []
    stage_totals: dict[str, int] = {}
    alerts = []

    for index, step in enumerate(steps):
        next_step = steps[index + 1] if index + 1 < len(steps) else None
        duration_seconds = _seconds_between(step.get("created_at"), next_step.get("created_at") if next_step else None)
        stage_key = _stage_key_for_step(step.get("step_name"))
        step_name = step.get("step_name") or ""
        step_threshold = TASK_DIAGNOSTIC_STEP_THRESHOLDS.get(step_name)
        step_severity = _diagnostic_severity(duration_seconds, step_threshold)
        if duration_seconds is not None and stage_key != "other":
            stage_totals[stage_key] = stage_totals.get(stage_key, 0) + duration_seconds

        step_item = {
            "step_name": step_name,
            "step_label": _task_step_label(step_name),
            "status": step.get("status") or "",
            "created_at": step.get("created_at") or "",
            "duration_seconds": duration_seconds,
            "stage_key": stage_key,
            "execution_segment_key": _execution_segment_for_step(step_name),
            "execution_segment_label": _execution_segment_meta(_execution_segment_for_step(step_name))["label"],
            "threshold_seconds": step_threshold,
            "severity": step_severity,
            "is_latest": index == len(steps) - 1,
        }
        step_items.append(step_item)
        if step_severity in {"warning", "danger"}:
            alerts.append(
                {
                    "type": "step",
                    "severity": step_severity,
                    "message": f"{step_item['step_label']}耗时 {duration_seconds}s，超过阈值 {step_threshold}s",
                    "step_name": step_name,
                    "stage_key": stage_key,
                }
            )

    duration_candidates = [item for item in step_items if item.get("duration_seconds") is not None]
    slowest_step = None
    if duration_candidates:
        slowest_step = max(duration_candidates, key=lambda candidate: candidate["duration_seconds"])

    total_runtime_seconds = _seconds_between(item.get("created_at"), item.get("finished_at") or item.get("updated_at"))
    current_wait_seconds = None
    if steps and str(item.get("status") or "") not in {"success", "failed", "cancelled"}:
        current_wait_seconds = _seconds_between(steps[-1].get("created_at"), item.get("updated_at"))

    stage_durations = []
    for stage_key, duration in stage_totals.items():
        threshold_seconds = TASK_DIAGNOSTIC_STAGE_THRESHOLDS.get(stage_key)
        severity = _diagnostic_severity(duration, threshold_seconds)
        stage_durations.append(
            {
                "stage_key": stage_key,
                "duration_seconds": duration,
                "threshold_seconds": threshold_seconds,
                "severity": severity,
            }
        )
        if severity in {"warning", "danger"}:
            alerts.append(
                {
                    "type": "stage",
                    "severity": severity,
                    "message": f"{stage_key} 阶段耗时 {duration}s，超过阈值 {threshold_seconds}s",
                    "stage_key": stage_key,
                }
            )

    current_wait_alert = None
    if steps:
        latest_stage_key = _stage_key_for_step(steps[-1].get("step_name"))
        latest_step_name = steps[-1].get("step_name") or ""
        wait_threshold = TASK_DIAGNOSTIC_STEP_THRESHOLDS.get(latest_step_name) or TASK_DIAGNOSTIC_STAGE_THRESHOLDS.get(latest_stage_key)
        wait_severity = _diagnostic_severity(current_wait_seconds, wait_threshold)
        if wait_severity in {"warning", "danger"}:
            current_wait_alert = {
                "type": "wait",
                "severity": wait_severity,
                "message": f"当前步骤已等待 {current_wait_seconds}s，超过阈值 {wait_threshold}s",
                "step_name": latest_step_name,
                "stage_key": latest_stage_key,
            }
            alerts.append(current_wait_alert)

    overall_severity = "success"
    if any(alert["severity"] == "danger" for alert in alerts):
        overall_severity = "danger"
    elif any(alert["severity"] == "warning" for alert in alerts):
        overall_severity = "warning"

    return {
        "total_runtime_seconds": total_runtime_seconds,
        "current_wait_seconds": current_wait_seconds,
        "slowest_step": slowest_step,
        "overall_severity": overall_severity,
        "alerts": alerts,
        "current_wait_alert": current_wait_alert,
        "stage_durations": stage_durations,
        "steps": step_items,
    }


def _build_task_stage_summary(item: dict, steps: list[dict]) -> dict:
    stages = [
        {"key": "created", "label": "已创建", "step_names": {"task_created"}},
        {"key": "assigned", "label": "已分配", "step_names": {"task_assigned"}},
        {
            "key": "running",
            "label": "执行中",
            "step_names": {
                "task_started",
                "task_prepare",
                "task_prepare_completed",
                "task_device_ready",
                "task_login_started",
                "task_login_completed",
                "task_collect_started",
                "task_collect_completed",
            },
        },
        {"key": "saving", "label": "回写结果", "step_names": {"task_report_started", "task_saving_result", "task_report_completed"}},
        {"key": "finished", "label": "已完成", "step_names": {"task_completed"}},
    ]

    task_status = str(item.get("status") or "")
    seen_steps = {str(step.get("step_name") or "") for step in steps}
    failed_step = next((step for step in reversed(steps) if step.get("status") == "failed" or step.get("error_message")), None)
    latest_step = steps[-1] if steps else None

    stage_items = []
    for idx, stage in enumerate(stages):
        state = "wait"
        if stage["step_names"] & seen_steps:
            state = "done"
        if stage["key"] == "assigned" and task_status in {"assigned", "running", "saving_result", "success", "failed", "cancelled"}:
            state = "done"
        if stage["key"] == "running" and task_status == "running":
            state = "active"
        if stage["key"] == "saving" and task_status == "saving_result":
            state = "active"
        if stage["key"] == "finished" and task_status in {"success", "cancelled"}:
            state = "done"
        if task_status == "queued" and stage["key"] == "created":
            state = "active" if not failed_step else state
        if failed_step and stage["key"] == "finished":
            state = "error"
        stage_items.append(
            {
                "key": stage["key"],
                "label": stage["label"] if not (stage["key"] == "finished" and failed_step) else "执行异常",
                "state": state,
                "order": idx,
            }
        )

    current_stage = next((stage for stage in stage_items if stage["state"] == "error"), None)
    if not current_stage:
        current_stage = next((stage for stage in stage_items if stage["state"] == "active"), None)
    if not current_stage:
        completed = [stage for stage in stage_items if stage["state"] == "done"]
        current_stage = completed[-1] if completed else stage_items[0]

    execution_segment_key = "queue"
    if latest_step:
        execution_segment_key = _execution_segment_for_step(latest_step.get("step_name"))
    elif task_status in {"running", "saving_result"}:
        execution_segment_key = "bootstrap" if task_status == "running" else "report"
    elif task_status in {"success", "failed", "cancelled"}:
        execution_segment_key = "finish"

    if failed_step:
        execution_segment_key = _execution_segment_for_step(failed_step.get("step_name"))
        if execution_segment_key == "unknown":
            execution_segment_key = "finish"

    execution_segment = _execution_segment_meta(execution_segment_key)

    done_count = len([stage for stage in stage_items if stage["state"] == "done"])
    progress_percent = int((done_count / len(stage_items)) * 100)
    if current_stage and current_stage["state"] == "active":
        progress_percent = min(progress_percent + 10, 95)
    if task_status in {"success", "cancelled"}:
        progress_percent = 100
    if failed_step:
        progress_percent = max(progress_percent, 80)

    return {
        "current_stage_key": current_stage["key"],
        "current_stage_label": current_stage["label"],
        "progress_percent": progress_percent,
        "latest_step_name": latest_step.get("step_name") if latest_step else "",
        "latest_step_label": _task_step_label(latest_step.get("step_name")) if latest_step else "",
        "latest_step_status": latest_step.get("status") if latest_step else "",
        "latest_error": item.get("error_message") or (failed_step.get("error_message") if failed_step else ""),
        "execution_segment_key": execution_segment["key"],
        "execution_segment_label": execution_segment["label"],
        "execution_segment_description": execution_segment["description"],
        "stage_items": stage_items,
    }


def _classify_task_issue(item: dict, steps: list[dict]) -> dict:
    latest_error = str(item.get("error_message") or "").strip()
    failed_step = next((step for step in reversed(steps) if step.get("status") == "failed" or step.get("error_message")), None)
    if not latest_error and failed_step:
        latest_error = str(failed_step.get("error_message") or "").strip()
    task_context = _safe_json_loads(item.get("context_json"), {})

    task_status = str(item.get("status") or "")
    issue = {
        "category": "none",
        "label": "无异常",
        "severity": "info",
        "retryable": False,
        "message": latest_error,
        "execution_segment_key": "queue",
        "execution_segment_label": _execution_segment_meta("queue")["label"],
    }

    if task_status == "cancelled":
        issue.update(
            {
                "category": "cancelled",
                "label": "已取消",
                "severity": "warning",
                "retryable": True,
                "message": latest_error or "任务被手动取消",
            }
        )
        return issue

    if task_status == "queued" and latest_error:
        text = (latest_error or "").lower()
        auto_retry = task_context.get("auto_retry") if isinstance(task_context, dict) else None
        if isinstance(auto_retry, dict) and int(auto_retry.get("count") or 0) > 0:
            issue.update(
                {
                    "category": "auto_retry",
                    "label": "自动重试中",
                    "severity": "warning",
                    "retryable": False,
                    "suggestion": f"系统正在自动重试，当前第 {int(auto_retry.get('count') or 0)} 次，最多 {int(auto_retry.get('limit') or 0)} 次。",
                }
            )
            return issue
        if "no available device" in text:
            issue.update(
                {
                    "category": "capacity",
                    "label": "等待设备",
                    "severity": "warning",
                    "retryable": False,
                    "suggestion": "当前没有空闲设备，任务会继续排队。可等待 Worker 自动领取，或先去设备页修复异常设备。",
                }
            )
            return issue
        if "manually released" in text or "manually reset" in text:
            issue.update(
                {
                    "category": "recovery",
                    "label": "已恢复排队",
                    "severity": "info",
                    "retryable": False,
                    "suggestion": "设备已完成手工恢复，任务已经重新排队，等待 Worker 自动重新领取即可。",
                }
            )
            return issue

    if task_status not in {"failed"} and not latest_error:
        return issue

    text = (latest_error or "").lower()
    if any(keyword in text for keyword in ["device", "adb", "mumu", "serial", "uiautomator2"]):
        issue.update(
            {
                "category": "device",
                "label": "设备不可用",
                "severity": "danger",
                "retryable": True,
            }
        )
    elif any(keyword in text for keyword in ["password", "密码错误", "受到账户拦截", "受到系统拦截"]):
        issue.update(
            {
                "category": "login_password",
                "label": "密码或账号拦截",
                "severity": "danger",
                "retryable": False,
                "suggestion": "优先检查账号密码是否正确，或券商 App 是否对该账号触发了风控拦截。",
            }
        )
    elif any(keyword in text for keyword in ["otp", "2fa", "验证码", "二次验证", "短信验证", "图形验证"]):
        issue.update(
            {
                "category": "login_verify",
                "label": "二次验证拦截",
                "severity": "danger",
                "retryable": False,
                "suggestion": "当前登录流程被验证码或二次验证打断，适合人工确认后再继续。",
            }
        )
    elif any(keyword in text for keyword in ["登录界面未加载", "redirect", "跳转", "确认弹窗", "登录态"]):
        issue.update(
            {
                "category": "login_state",
                "label": "登录态异常",
                "severity": "danger",
                "retryable": False,
                "suggestion": "更像 App 当前登录态、弹窗或页面流转异常，建议先人工确认当前界面。",
            }
        )
    elif any(keyword in text for keyword in ["login", "登录"]):
        issue.update(
            {
                "category": "login",
                "label": "登录失败",
                "severity": "danger",
                "retryable": False,
            }
        )
    elif any(keyword in text for keyword in ["not installed", "path", "module named", "环境", "缺少"]):
        issue.update(
            {
                "category": "environment",
                "label": "环境缺失",
                "severity": "danger",
                "retryable": False,
            }
        )
    elif any(keyword in text for keyword in ["xml", "element", "ui", "页面", "控件", "识别"]):
        issue.update(
            {
                "category": "ui",
                "label": "页面识别失败",
                "severity": "warning",
                "retryable": True,
            }
        )
    elif any(keyword in text for keyword in ["data", "save", "report", "api", "db", "result"]):
        issue.update(
            {
                "category": "report",
                "label": "结果回写失败",
                "severity": "warning",
                "retryable": True,
            }
        )
    else:
        issue.update(
            {
                "category": "unknown",
                "label": "未知异常",
                "severity": "warning",
                "retryable": True,
            }
        )
    segment_key = _execution_segment_for_issue(issue.get("category"))
    if failed_step:
        step_segment = _execution_segment_for_step(failed_step.get("step_name"))
        if step_segment != "unknown":
            segment_key = step_segment
    segment_meta = _execution_segment_meta(segment_key)
    issue["execution_segment_key"] = segment_meta["key"]
    issue["execution_segment_label"] = segment_meta["label"]
    return issue


def _enrich_task_item(item: dict, steps: list[dict] | None = None) -> dict:
    resolved_steps = steps if steps is not None else list_task_steps(item["id"])
    enriched_item = dict(item)
    enriched_item["summary"] = _build_task_stage_summary(item, resolved_steps)
    enriched_item["issue"] = _classify_task_issue(item, resolved_steps)
    enriched_item["diagnostics"] = _build_task_diagnostics(item, resolved_steps)
    enriched_item["allowed_actions"] = get_task_allowed_actions(item)
    enriched_item["evidence"] = _build_task_evidence(item, resolved_steps)
    return enriched_item


def _enrich_task_steps(steps: list[dict]) -> list[dict]:
    enriched_steps = []
    for step in steps:
        enriched_step = dict(step)
        enriched_step["step_label"] = _task_step_label(step.get("step_name"))
        enriched_steps.append(enriched_step)
    return enriched_steps


def _should_auto_requeue_task_after_device_reset(task: dict | None) -> bool:
    if not task:
        return False
    status = str(task.get("status") or "").strip()
    return status in {"assigned", "running", "saving_result", "failed", "cancelled"}


def _safe_artifact_label(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(value or ""))


def _read_log_tail(file_path: str, max_lines: int = 400) -> list[str]:
    if not os.path.exists(file_path):
        return []
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as fp:
            lines = fp.readlines()
    except Exception:
        return []
    return [line.rstrip("\r\n") for line in lines[-max_lines:]]


def _build_task_evidence(item: dict, steps: list[dict]) -> dict:
    evidence = {
        "screenshots": [],
        "log_excerpt": [],
        "log_file": "",
    }
    if not os.path.isdir(LOG_DIR):
        return evidence

    labels = []
    for candidate in (item.get("real_name"), item.get("username")):
        safe_label = _safe_artifact_label(candidate)
        if safe_label and safe_label not in labels:
            labels.append(safe_label)

    screenshot_items = []
    try:
        for filename in os.listdir(LOG_DIR):
            if not filename.lower().endswith(".png"):
                continue
            if labels and not any(filename.startswith(f"error_{label}_") for label in labels):
                continue
            file_path = os.path.join(LOG_DIR, filename)
            if not os.path.isfile(file_path):
                continue
            screenshot_items.append(
                {
                    "name": filename,
                    "url": f"/api/admin/artifacts/{filename}",
                    "modified_at": datetime.fromtimestamp(os.path.getmtime(file_path)).strftime("%Y-%m-%d %H:%M:%S"),
                    "size": os.path.getsize(file_path),
                }
            )
    except Exception:
        screenshot_items = []

    screenshot_items.sort(key=lambda item: item["modified_at"], reverse=True)
    evidence["screenshots"] = screenshot_items[:4]

    log_file_path = os.path.join(LOG_DIR, "run.log")
    if os.path.exists(log_file_path):
        evidence["log_file"] = "/api/admin/artifacts/run.log"
        tail_lines = _read_log_tail(log_file_path, max_lines=500)
        task_tokens = [f"#{item.get('id')}"]
        for candidate in (item.get("username"), item.get("real_name")):
            text = str(candidate or "").strip()
            if text:
                task_tokens.append(text)
        latest_error = str(item.get("error_message") or "").strip()
        if latest_error:
            task_tokens.append(latest_error)
        for step in steps[-3:]:
            step_name = str(step.get("step_name") or "").strip()
            error_message = str(step.get("error_message") or "").strip()
            if step_name:
                task_tokens.append(step_name)
            if error_message:
                task_tokens.append(error_message)

        unique_tokens = []
        for token in task_tokens:
            normalized = str(token or "").strip()
            if normalized and normalized not in unique_tokens:
                unique_tokens.append(normalized)

        matched_lines = [line for line in tail_lines if any(token in line for token in unique_tokens)]
        if not matched_lines:
            matched_lines = ["No task-specific log lines matched recent run.log output."]
        evidence["log_excerpt"] = matched_lines[-20:]

    latest_error = str(item.get("error_message") or "").strip()
    failed_step = next((step for step in reversed(steps) if step.get("error_message")), None)
    if failed_step and latest_error and latest_error not in evidence["log_excerpt"]:
        evidence["log_excerpt"].append(f"task_error: {latest_error}")

    return evidence


def _resolve_adb_path() -> str:
    adb_path = shutil.which("adb")
    if adb_path:
        return adb_path

    mumu_path = os.environ.get("MUMU_PATH", "")
    if mumu_path:
        candidate = os.path.join(mumu_path, "adb.exe")
        if os.path.exists(candidate):
            return candidate
    return ""


def _resolve_python_executable() -> str:
    bundled = os.path.join(BASE_DIR, ".conda", "python.exe")
    if os.path.exists(bundled):
        return bundled
    return sys.executable or "python"


def _read_runtime_json(file_path: str) -> dict:
    if not os.path.exists(file_path):
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return {}


def _write_runtime_json(file_path: str, payload: dict):
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)


def _is_pid_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        output = (completed.stdout or "").strip()
        return bool(output) and "No tasks are running" not in output and str(pid) in output
    except Exception:
        return False


def _get_worker_runtime_status() -> dict:
    state = _read_runtime_json(WORKER_STATE_FILE)
    pid = state.get("pid")
    running = _is_pid_running(int(pid)) if pid else False
    if not running and state:
        state["running"] = False
    return {
        "running": running,
        "pid": int(pid) if running and pid else None,
        "started_at": state.get("started_at", ""),
        "python": state.get("python", ""),
        "command": state.get("command", []),
    }


def _start_worker_process() -> dict:
    status = _get_worker_runtime_status()
    if status["running"]:
        return status

    python_exe = _resolve_python_executable()
    command = [python_exe, "run_task_worker.py"]
    creation_flags = 0
    if os.name == "nt":
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    process = subprocess.Popen(
        command,
        cwd=BASE_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "pid": process.pid,
        "started_at": started_at,
        "python": python_exe,
        "command": command,
    }
    _write_runtime_json(WORKER_STATE_FILE, payload)
    payload["running"] = True
    return payload


def _stop_worker_process() -> dict:
    status = _get_worker_runtime_status()
    pid = status.get("pid")
    if not pid:
        return {"running": False, "stopped": False}

    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except Exception:
        pass

    stopped = not _is_pid_running(pid)
    if stopped and os.path.exists(WORKER_STATE_FILE):
        try:
            os.remove(WORKER_STATE_FILE)
        except OSError:
            pass

    return {"running": not stopped, "stopped": stopped, "pid": pid}


def _get_launcher_status() -> dict:
    worker = _get_worker_runtime_status()
    admin_url = f"http://127.0.0.1:{os.environ.get('PORT', '5004')}/admin"
    python_exe = _resolve_python_executable()
    frontend_ready = os.path.exists(os.path.join(FRONTEND_DIST_DIR, "index.html"))
    return {
        "admin": {
            "running": True,
            "pid": os.getpid(),
            "url": admin_url,
        },
        "worker": worker,
        "environment": {
            "python": python_exe,
            "frontend_ready": frontend_ready,
            "config_db_exists": os.path.exists(os.path.join(BASE_DIR, "config.db")),
            "adb_ready": bool(_resolve_adb_path()),
            "mumu_path_exists": bool(os.environ.get("MUMU_PATH", "")) and os.path.exists(os.environ.get("MUMU_PATH", "")),
        },
    }


def _read_env_setup_summary() -> dict:
    items = []
    for field in MANAGED_ENV_FIELDS:
        key = field["key"]
        raw_value = os.environ.get(key, "")
        display_value = raw_value
        if field["kind"] == "boolean":
            normalized = str(raw_value or "").strip().lower()
            display_value = "true" if normalized == "true" else "false"
        elif raw_value is None:
            display_value = ""

        exists = bool(str(raw_value or "").strip())
        if key == "MUMU_PATH":
            exists = exists and os.path.exists(str(raw_value or ""))

        items.append(
            {
                "key": key,
                "label": field["label"],
                "kind": field["kind"],
                "value": display_value,
                "effective_value": display_value if bool(str(raw_value or "").strip()) else str(field.get("default", "")),
                "configured": bool(str(raw_value or "").strip()),
                "valid": exists if key in {"MUMU_PATH"} else bool(str(display_value or "").strip()) or field["kind"] == "boolean",
                "default_value": str(field.get("default", "")),
                "description": field.get("description", ""),
                "placeholder": field.get("placeholder", key),
            }
        )

    return {
        "env_file": ENV_FILE,
        "items": items,
    }


def _save_env_setup(payload: dict) -> dict:
    os.makedirs(BASE_DIR, exist_ok=True)
    if not os.path.exists(ENV_FILE):
        with open(ENV_FILE, "a", encoding="utf-8"):
            pass

    updates = payload.get("items") or {}
    if not isinstance(updates, dict):
        raise ValueError("items must be an object")

    allowed_keys = {field["key"] for field in MANAGED_ENV_FIELDS}
    for key, raw_value in updates.items():
        if key not in allowed_keys:
            continue

        value = str(raw_value or "").strip()
        field = next((item for item in MANAGED_ENV_FIELDS if item["key"] == key), None)
        if field and field["kind"] == "boolean":
            value = "true" if value.lower() == "true" else "false"

        set_key(ENV_FILE, key, value)
        os.environ[key] = value

    load_dotenv(ENV_FILE, override=True)
    return _read_env_setup_summary()


def _import_excel_to_db() -> dict:
    from model.config import _parse_accounts_excel_fallback

    imported_rows = _parse_accounts_excel_fallback()
    if not imported_rows:
        return {
            "imported_accounts": 0,
            "imported_devices": 0,
            "imported_templates": 0,
            "message": "no runnable Excel rows found",
        }

    existing_accounts = {item["username"]: item for item in list_accounts()}
    existing_devices = {(item.get("device_type"), item.get("mode"), item.get("emulator_index")): item for item in list_devices()}
    existing_templates = list_task_templates()

    imported_accounts = 0
    imported_devices = 0
    imported_templates = 0

    for username, password, real_name, tasks, cfg_flags, emu_index in imported_rows:
        device_id = None
        if emu_index is not None:
            device_key = ("mumu", "local", emu_index)
            device = existing_devices.get(device_key)
            if not device:
                device = create_device(
                    {
                        "name": f"MuMu #{emu_index}",
                        "device_type": "mumu",
                        "mode": "local",
                        "serial": "",
                        "emulator_index": emu_index,
                        "status": "idle",
                    }
                )
                existing_devices[device_key] = device
                imported_devices += 1
            device_id = device["id"]

        account = existing_accounts.get(username)
        account_payload = {
            "username": username,
            "password": password,
            "real_name": real_name,
            "device_id": device_id,
            "enabled": True,
        }
        if account:
            account = update_account(account["id"], account_payload)
        else:
            account = create_account(account_payload)
            imported_accounts += 1
        existing_accounts[username] = account

        matched_templates = [item for item in existing_templates if item["account_id"] == account["id"]]
        template_payload = {
            "name": f"{username}-imported",
            "account_id": account["id"],
            "task_type": "collect",
            "fetch_coupon": 1 if cfg_flags.get("fetch_coupon") else 0,
            "get_position": 1 if cfg_flags.get("get_position") or cfg_flags.get("get_position") is None else 0,
            "fetch_ipo": 1 if cfg_flags.get("fetch_ipo") else 0,
            "subscribe_ipo": 1 if cfg_flags.get("subscribe_ipo") else 0,
            "cancel_ipo_codes": ",".join(cfg_flags.get("cancel_ipo") or []),
            "ipo_tasks": [
                {
                    "stock_code": stock_code,
                    "target_qty": target_qty,
                    "sort_order": idx,
                }
                for idx, (stock_code, target_qty) in enumerate(tasks or [])
            ],
            "enabled": True,
        }

        if matched_templates:
            update_task_template(matched_templates[0]["id"], template_payload)
        else:
            create_task_template(template_payload)
            imported_templates += 1

    return {
        "imported_accounts": imported_accounts,
        "imported_devices": imported_devices,
        "imported_templates": imported_templates,
        "message": "excel import completed",
    }


def _get_device_check_support(device: dict) -> dict:
    mumu_path = os.environ.get("MUMU_PATH", "")
    return {
        "adb_path": _resolve_adb_path(),
        "uiautomator2_installed": importlib.util.find_spec("uiautomator2") is not None,
        "mumu_path": mumu_path,
        "mumu_path_exists": bool(mumu_path) and os.path.exists(mumu_path),
        "serial_present": bool(str(device.get("serial") or "").strip()),
        "emulator_index_present": device.get("emulator_index") is not None,
    }


def _run_adb_command(args: list[str], timeout: int = 15) -> dict:
    adb_path = _resolve_adb_path()
    if not adb_path:
        return {"ok": False, "command": "adb " + " ".join(args), "output": "adb not found in PATH"}
    try:
        completed = subprocess.run(
            [adb_path, *args],
            timeout=timeout,
            capture_output=True,
            text=True,
        )
        output = (completed.stdout or completed.stderr or "").strip()
        return {
            "ok": completed.returncode == 0,
            "command": "adb " + " ".join(args),
            "output": output,
            "returncode": completed.returncode,
        }
    except Exception as exc:
        return {"ok": False, "command": "adb " + " ".join(args), "output": str(exc)}


def _check_device_runtime(device: dict) -> dict:
    support = _get_device_check_support(device)
    details = []
    serial = str(device.get("serial") or "").strip()
    mode = str(device.get("mode") or "local").strip().lower()
    device_type = str(device.get("device_type") or "android").strip().lower()
    emulator_index = device.get("emulator_index")

    if support["adb_path"]:
        details.append({"name": "adb", "ok": True, "message": support["adb_path"]})
    else:
        details.append({"name": "adb", "ok": False, "message": "adb not found in PATH"})

    details.append(
        {
            "name": "uiautomator2",
            "ok": support["uiautomator2_installed"],
            "message": "installed" if support["uiautomator2_installed"] else "not installed",
        }
    )

    if device_type == "mumu":
        details.append(
            {
                "name": "mumu",
                "ok": bool(support["mumu_path_exists"]),
                "message": support["mumu_path"] if support["mumu_path"] else "MUMU_PATH not set",
            }
        )
        details.append(
            {
                "name": "emulator_index",
                "ok": emulator_index is not None,
                "message": str(emulator_index) if emulator_index is not None else "missing emulator_index",
            }
        )
    else:
        details.append(
            {
                "name": "serial",
                "ok": bool(serial),
                "message": serial if serial else "missing serial",
            }
        )

    adb_result = None
    if serial and support["adb_path"]:
        adb_result = _run_adb_command(["connect", serial], timeout=8)
        details.append(
            {
                "name": "adb_connect",
                "ok": adb_result["ok"],
                "message": adb_result.get("output") or adb_result.get("command"),
            }
        )

    if not support["uiautomator2_installed"]:
        return {
            "ok": False,
            "message": "uiautomator2 not installed",
            "support": support,
            "details": details,
        }

    from model.device import connect_direct, connect_emu

    if mode == "remote":
        if not serial:
            raise ValueError("remote mode requires serial")
        d = connect_direct(serial)
    elif device_type == "mumu":
        if emulator_index is None:
            raise ValueError("mumu device requires emulator_index")
        d, _mumu = connect_emu(int(emulator_index), [device.get("name") or "device"])
    elif serial:
        d = connect_direct(serial)
    else:
        raise ValueError("device is missing serial or emulator_index")

    info = d.info
    return {
        "ok": True,
        "message": "device is reachable",
        "support": support,
        "details": details,
        "product_name": info.get("productName") or "",
        "display": f'{info.get("displayWidth", "-")}x{info.get("displayHeight", "-")}',
    }


def _init_device_runtime(device: dict) -> dict:
    support = _get_device_check_support(device)
    serial = str(device.get("serial") or "").strip()
    steps = []

    adb_start = _run_adb_command(["start-server"], timeout=10)
    steps.append({"name": "adb_start_server", **adb_start})

    if serial:
        adb_connect = _run_adb_command(["connect", serial], timeout=10)
        steps.append({"name": "adb_connect", **adb_connect})

    if not support["uiautomator2_installed"]:
        return {
            "ok": False,
            "message": "uiautomator2 not installed",
            "support": support,
            "steps": steps,
        }

    try:
        cmd = ["python", "-m", "uiautomator2", "init"]
        if serial:
            cmd.extend(["--serial", serial])
        completed = subprocess.run(cmd, timeout=90, capture_output=True, text=True)
        output = (completed.stdout or completed.stderr or "").strip()
        steps.append(
            {
                "name": "uiautomator2_init",
                "ok": completed.returncode == 0,
                "command": " ".join(cmd),
                "output": output,
                "returncode": completed.returncode,
            }
        )
        return {
            "ok": completed.returncode == 0,
            "message": "device init completed" if completed.returncode == 0 else "device init failed",
            "support": support,
            "steps": steps,
        }
    except Exception as exc:
        steps.append(
            {
                "name": "uiautomator2_init",
                "ok": False,
                "command": "python -m uiautomator2 init",
                "output": str(exc),
            }
        )
        return {
            "ok": False,
            "message": str(exc),
            "support": support,
            "steps": steps,
        }


@app.post("/api/data")
def receive_data():
    payload, err = _get_json_payload()
    if err:
        return err

    account = resolve_storage_account(payload)
    if not account or account == "unknown":
        logger.warning("[report] invalid account payload ignored")
        return jsonify({"success": False, "error": "invalid account"}), 400

    _store[account] = payload
    save_to_db(payload)
    logger.info("[report] received data for account %s", account)
    return jsonify({"success": True, "account": account})


@app.get("/api/data")
def get_all():
    # The task worker can persist directly to data.db, so keep the legacy page
    # backed by the durable store instead of only the current Flask process memory.
    load_latest_from_db()
    return jsonify(
        {
            "success": True,
            "data": _store,
            "accounts": list(_store.keys()),
            "timestamp": datetime.now().isoformat(),
        }
    )


@app.get("/api/data/<account>")
def get_account(account):
    if account not in _store:
        load_latest_from_db()
    if account not in _store:
        return jsonify({"success": False, "error": "account not found"}), 404
    return jsonify({"success": True, "data": _store[account]})


@app.get("/api/history/<account>")
def get_history(account):
    days = request.args.get("days", 30, type=int)
    with get_db() as db:
        rows = db.execute(
            """
            SELECT date, collected_at,
                   cash_balance, net_asset, avail_funds,
                   market_value, check_trf, cash_flow
            FROM records
            WHERE account = ?
            ORDER BY date DESC
            LIMIT ?
            """,
            (account, days),
        ).fetchall()
    return jsonify(
        {
            "success": True,
            "account": account,
            "count": len(rows),
            "records": [dict(r) for r in rows],
        }
    )


@app.get("/api/admin/accounts")
def admin_list_accounts():
    return jsonify({"success": True, "items": list_accounts()})


@app.post("/api/admin/accounts")
def admin_create_account():
    payload, err = _get_json_payload()
    if err:
        return err
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "").strip()
    if not username or not password:
        return jsonify({"success": False, "error": "username and password are required"}), 400
    try:
        item = create_account(payload)
    except sqlite3.IntegrityError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, "item": item}), 201


@app.put("/api/admin/accounts/<int:account_id>")
def admin_update_account(account_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    try:
        item = update_account(account_id, payload)
    except sqlite3.IntegrityError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not item:
        return jsonify({"success": False, "error": "account not found"}), 404
    return jsonify({"success": True, "item": item})


@app.delete("/api/admin/accounts/<int:account_id>")
def admin_delete_account(account_id: int):
    try:
        ok = delete_account(account_id)
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not ok:
        return jsonify({"success": False, "error": "account not found"}), 404
    return jsonify({"success": True})


@app.get("/api/admin/devices")
def admin_list_devices():
    return jsonify({"success": True, "items": list_devices()})


@app.post("/api/admin/devices")
def admin_create_device():
    payload, err = _get_json_payload()
    if err:
        return err
    name = str(payload.get("name") or "").strip()
    if not name:
        return jsonify({"success": False, "error": "name is required"}), 400
    item = create_device(payload)
    return jsonify({"success": True, "item": item}), 201


@app.put("/api/admin/devices/<int:device_id>")
def admin_update_device(device_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    item = update_device(device_id, payload)
    if not item:
        return jsonify({"success": False, "error": "device not found"}), 404
    return jsonify({"success": True, "item": item})


@app.delete("/api/admin/devices/<int:device_id>")
def admin_delete_device(device_id: int):
    try:
        ok = delete_device(device_id)
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not ok:
        return jsonify({"success": False, "error": "device not found"}), 404
    return jsonify({"success": True})


@app.get("/api/admin/task-templates")
def admin_list_task_templates():
    return jsonify({"success": True, "items": [_normalize_task_template_item(item) for item in list_task_templates()]})


@app.post("/api/admin/task-templates")
def admin_create_task_template():
    payload, err = _get_json_payload()
    if err:
        return err
    if not payload.get("account_id"):
        return jsonify({"success": False, "error": "account_id is required"}), 400
    item = create_task_template(payload)
    return jsonify({"success": True, "item": _normalize_task_template_item(item)}), 201


@app.put("/api/admin/task-templates/<int:template_id>")
def admin_update_task_template(template_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    item = update_task_template(template_id, payload)
    if not item:
        return jsonify({"success": False, "error": "task template not found"}), 404
    return jsonify({"success": True, "item": _normalize_task_template_item(item)})


@app.delete("/api/admin/task-templates/<int:template_id>")
def admin_delete_task_template(template_id: int):
    try:
        ok = delete_task_template(template_id)
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not ok:
        return jsonify({"success": False, "error": "task template not found"}), 404
    return jsonify({"success": True})


@app.get("/api/admin/task-batches")
def admin_list_task_batches():
    limit = request.args.get("limit", 200, type=int)
    items = [_enrich_task_batch(item, tasks=list_batch_task_instances(item["id"])) for item in list_task_batches(limit=limit)]
    return jsonify({"success": True, "items": items})


@app.post("/api/admin/task-batches")
def admin_create_task_batch():
    payload, err = _get_json_payload()
    if err:
        return err
    account_ids = _resolve_batch_account_ids(payload)
    if not account_ids:
        return jsonify({"success": False, "error": "no runnable accounts resolved for this batch"}), 400

    template_id = payload.get("template_id")
    template = get_task_template(int(template_id)) if template_id else None
    template_type = str(
        payload.get("template_type")
        or (template.get("template_type") if template else "")
        or payload.get("task_type")
        or "collect"
    ).strip() or "collect"
    batch_name = str(payload.get("batch_name") or "").strip()
    if not batch_name:
        batch_name = f"{template_type} x {len(account_ids)}"

    batch = create_task_batch(
        {
            "batch_name": batch_name,
            "template_id": template_id,
            "template_type": template_type,
            "target_scope": payload.get("target_scope") or ("single_account" if len(account_ids) == 1 else "selected_accounts"),
            "status": payload.get("status") or "queued",
            "requested_by": payload.get("requested_by") or "admin",
            "params": payload.get("params") or {},
            "summary": {"total": 0},
            "error_message": payload.get("error_message") or "",
        }
    )
    tasks = []
    skipped_accounts = []
    is_single = (payload.get("target_scope") or "") == "single_account" or len(account_ids) == 1
    task_type_for_instances = str(payload.get("task_type") or template_type).strip() or template_type
    requires_template = (
        task_type_for_instances in {"collect", "coupon_collect"}
        or task_type_for_instances.startswith("ipo_")
    )
    if is_single and template_id:
        tasks = create_task_instances_for_batch(
            batch["id"],
            account_ids,
            {
                "template_id": template_id,
                "template_type": template_type,
                "task_type": task_type_for_instances,
                "device_id": payload.get("device_id"),
                "status": payload.get("task_status") or "queued",
                "priority": payload.get("priority", 100),
                "params": payload.get("params") or {},
                "context": payload.get("context") or {},
                "result": payload.get("result") or {},
                "requested_by": payload.get("requested_by") or "admin",
            },
        )
    else:
        for account_id in account_ids:
            matched_template = _resolve_template_for_account(account_id, template_type, template_id=template_id)
            if requires_template and not matched_template:
                skipped_accounts.append(account_id)
                continue
            item = create_task_instance(
                {
                    "batch_id": batch["id"],
                    "task_type": task_type_for_instances,
                    "account_id": account_id,
                    "template_id": matched_template["id"] if matched_template else None,
                    "device_id": payload.get("device_id"),
                    "status": payload.get("task_status") or "queued",
                    "priority": payload.get("priority", 100),
                    "params": payload.get("params") or {},
                    "context": payload.get("context") or {},
                    "result": payload.get("result") or {},
                    "requested_by": payload.get("requested_by") or "admin",
                }
            )
            if item:
                tasks.append(item)
    refresh_task_batch_summary(batch["id"])
    batch = get_task_batch(batch["id"])
    batch_summary = dict((batch or {}).get("summary") or {})
    batch_summary.update(
        {
            "requested_total": len(account_ids),
            "created": len(tasks),
            "skipped": len(skipped_accounts),
            "skipped_account_ids": skipped_accounts,
        }
    )
    batch = update_task_batch(batch["id"], {"summary": batch_summary}) or batch
    return jsonify(
        {
            "success": True,
            "item": _enrich_task_batch(batch, tasks=tasks),
            "tasks": [_enrich_task_item(item, steps=[]) for item in tasks],
            "skipped_account_ids": skipped_accounts,
        }
    ), 201


@app.post("/api/admin/task-batches/create-and-start")
def admin_create_task_batch_and_start():
    payload, err = _get_json_payload()
    if err:
        return err
    response = admin_create_task_batch()
    if not isinstance(response, tuple):
        return response
    flask_response, status_code = response
    if status_code >= 400:
        return response
    body = flask_response.get_json(silent=True) or {}
    worker = _start_worker_process()
    body["worker"] = worker
    body["status"] = _get_launcher_status()
    return jsonify(body), status_code


@app.get("/api/admin/task-batches/<int:batch_id>")
def admin_get_task_batch(batch_id: int):
    item = get_task_batch(batch_id)
    if not item:
        return jsonify({"success": False, "error": "task batch not found"}), 404
    tasks = list_batch_task_instances(batch_id)
    enriched_tasks = []
    for task in tasks:
        steps = list_task_steps(task["id"])
        enriched_tasks.append(_enrich_task_item(task, steps))
    return jsonify(
        {
            "success": True,
            "item": _enrich_task_batch(item, tasks=tasks),
            "tasks": enriched_tasks,
        }
    )


@app.get("/api/admin/tasks")
def admin_list_tasks():
    limit = request.args.get("limit", 200, type=int)
    items = list_task_instances(limit=limit)
    enriched = []
    for item in items:
        steps = list_task_steps(item["id"])
        enriched.append(_enrich_task_item(item, steps))
    return jsonify({"success": True, "items": enriched})


@app.post("/api/admin/tasks")
def admin_create_task():
    payload, err = _get_json_payload()
    if err:
        return err
    if not payload.get("account_id"):
        return jsonify({"success": False, "error": "account_id is required"}), 400
    item = create_task_instance(payload)
    append_task_step(item["id"], "task_created", item["status"], payload={"task_type": item["task_type"]})
    return jsonify({"success": True, "item": _enrich_task_item(item, steps=[])}), 201


@app.post("/api/admin/tasks/create-and-start")
def admin_create_task_and_start():
    payload, err = _get_json_payload()
    if err:
        return err
    if not payload.get("account_id"):
        return jsonify({"success": False, "error": "account_id is required"}), 400

    item = create_task_instance(payload)
    append_task_step(item["id"], "task_created", item["status"], payload={"task_type": item["task_type"]})
    worker = _start_worker_process()
    return jsonify(
        {
            "success": True,
            "item": _enrich_task_item(item, steps=[]),
            "worker": worker,
            "status": _get_launcher_status(),
        }
    ), 201


@app.get("/api/admin/tasks/<int:task_id>")
def admin_get_task(task_id: int):
    item = get_task_instance(task_id)
    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404
    raw_steps = list_task_steps(task_id)
    steps = _enrich_task_steps(raw_steps)
    enriched_item = _enrich_task_item(item, raw_steps)
    return jsonify(
        {
            "success": True,
            "item": enriched_item,
            "steps": steps,
            "summary": enriched_item["summary"],
            "issue": enriched_item["issue"],
            "diagnostics": enriched_item["diagnostics"],
            "evidence": enriched_item["evidence"],
        }
    )


@app.put("/api/admin/tasks/<int:task_id>")
def admin_update_task(task_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    item = update_task_instance(task_id, payload)
    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404
    append_task_step(task_id, "task_updated", item["status"], payload=payload)
    return jsonify({"success": True, "item": _enrich_task_item(item)})


@app.post("/api/admin/tasks/<int:task_id>/command")
def admin_task_command(task_id: int):
    payload, err = _get_json_payload()
    if err:
        return err

    command = str(payload.get("command") or "").strip()
    result_payload = payload.get("result")
    error_message = str(payload.get("error_message") or "").strip()

    try:
        if command == "start":
            item = mark_task_running(task_id)
            step_name = "task_started"
            step_payload = {"source": "admin", "command": command}
        elif command == "saving_result":
            item = mark_task_saving_result(task_id, result=result_payload if isinstance(result_payload, dict) else None)
            step_name = "task_saving_result"
            step_payload = {"source": "admin", "command": command, "result": result_payload or {}}
        elif command == "finish_success":
            item = mark_task_finished(task_id, "success", result=result_payload if isinstance(result_payload, dict) else None)
            step_name = "task_completed"
            step_payload = {"source": "admin", "command": command, "result": result_payload or {}}
        elif command == "finish_failed":
            item = mark_task_finished(
                task_id,
                "failed",
                error_message=error_message or "manually marked as failed",
                result=result_payload if isinstance(result_payload, dict) else None,
            )
            step_name = "task_completed"
            step_payload = {
                "source": "admin",
                "command": command,
                "result": result_payload or {},
                "error_message": error_message or "manually marked as failed",
            }
        else:
            return jsonify({"success": False, "error": "unsupported task command"}), 400
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400

    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404

    append_task_step(
        task_id,
        step_name,
        item["status"],
        payload=step_payload,
        error_message=error_message if command == "finish_failed" else "",
    )
    return jsonify({"success": True, "item": _enrich_task_item(item)})


@app.post("/api/admin/tasks/<int:task_id>/cancel")
def admin_cancel_task(task_id: int):
    try:
        item = cancel_task_instance(task_id)
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404
    append_task_step(task_id, "task_cancelled", item["status"])
    return jsonify({"success": True, "item": _enrich_task_item(item)})


@app.post("/api/admin/tasks/<int:task_id>/retry")
def admin_retry_task(task_id: int):
    try:
        item = retry_task_instance(task_id)
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404
    append_task_step(task_id, "task_requeued", item["status"])
    return jsonify({"success": True, "item": _enrich_task_item(item)})


@app.post("/api/admin/tasks/<int:task_id>/assign")
def admin_assign_task(task_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    try:
        item = mark_task_assigned(task_id, payload.get("device_id"))
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404
    append_task_step(task_id, "task_assigned", item["status"], payload={"device_id": item.get("device_id")})
    return jsonify({"success": True, "item": _enrich_task_item(item)})


@app.post("/api/admin/tasks/batch-action")
def admin_batch_task_action():
    payload, err = _get_json_payload()
    if err:
        return err

    action = str(payload.get("action") or "").strip()
    task_ids = payload.get("task_ids") or []
    error_message = str(payload.get("error_message") or "").strip()
    if action not in {"retry", "cancel", "assign", "start", "saving_result", "finish_success", "finish_failed"}:
        return jsonify({"success": False, "error": "unsupported batch action"}), 400
    if not isinstance(task_ids, list) or not task_ids:
        return jsonify({"success": False, "error": "task_ids is required"}), 400
    device_id = payload.get("device_id")
    if action == "assign" and device_id is None:
        return jsonify({"success": False, "error": "device_id is required for assign"}), 400

    succeeded = []
    failed = []
    for raw_task_id in task_ids:
        try:
            task_id = int(raw_task_id)
        except Exception:
            failed.append({"task_id": raw_task_id, "error": "invalid task id"})
            continue

        try:
            if action == "retry":
                item = retry_task_instance(task_id)
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(task_id, "task_requeued", item["status"])
            elif action == "assign":
                item = mark_task_assigned(task_id, int(device_id))
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(task_id, "task_assigned", item["status"], payload={"device_id": item.get("device_id")})
            elif action == "start":
                item = mark_task_running(task_id)
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(task_id, "task_started", item["status"], payload={"source": "admin", "command": action})
            elif action == "saving_result":
                item = mark_task_saving_result(task_id, result=None)
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(
                    task_id,
                    "task_saving_result",
                    item["status"],
                    payload={"source": "admin", "command": action},
                )
            elif action == "finish_success":
                item = mark_task_finished(task_id, "success", result=None)
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(task_id, "task_completed", item["status"], payload={"source": "admin", "command": action})
            elif action == "finish_failed":
                item = mark_task_finished(
                    task_id,
                    "failed",
                    error_message=error_message or "manually marked as failed",
                    result=None,
                )
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(
                    task_id,
                    "task_completed",
                    item["status"],
                    payload={"source": "admin", "command": action},
                    error_message=error_message or "manually marked as failed",
                )
            else:
                item = cancel_task_instance(task_id)
                if not item:
                    failed.append({"task_id": task_id, "error": "task not found"})
                    continue
                append_task_step(task_id, "task_cancelled", item["status"])

            succeeded.append(_enrich_task_item(item))
        except ValueError as e:
            failed.append({"task_id": task_id, "error": str(e)})
        except Exception as e:
            failed.append({"task_id": task_id, "error": str(e)})

    return jsonify(
        {
            "success": True,
            "action": action,
            "succeeded": succeeded,
            "failed": failed,
        }
    )


@app.post("/api/admin/tasks/<int:task_id>/saving-result")
def admin_mark_task_saving_result(task_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    try:
        item = mark_task_saving_result(task_id, payload.get("result"))
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if not item:
        return jsonify({"success": False, "error": "task not found"}), 404
    append_task_step(task_id, "task_saving_result", item["status"], payload=payload.get("result") or {})
    return jsonify({"success": True, "item": _enrich_task_item(item)})


@app.get("/api/admin/tasks-summary")
def admin_tasks_summary():
    return jsonify(
        {
            "success": True,
            "queued": count_task_instances_by_status("queued"),
            "running": count_task_instances_by_status("running"),
            "success_count": count_task_instances_by_status("success"),
            "failed_count": count_task_instances_by_status("failed"),
            "cancelled_count": count_task_instances_by_status("cancelled"),
        }
    )


@app.post("/api/admin/devices/<int:device_id>/check")
def admin_check_device(device_id: int):
    device = next((item for item in list_devices() if int(item["id"]) == device_id), None)
    if not device:
        return jsonify({"success": False, "error": "device not found"}), 404

    metadata = _safe_json_loads(device.get("metadata_json"), {})

    checked_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    result = {
        "checked_at": checked_at,
        "mode": device.get("mode"),
        "device_type": device.get("device_type"),
        "serial": device.get("serial") or "",
        "emulator_index": device.get("emulator_index"),
    }

    try:
        check_result = _check_device_runtime(device)
        result.update(check_result)

        metadata["last_check"] = result
        item = update_device(
            device_id,
            {
                "status": "idle" if not device.get("current_task_id") else "busy",
                "last_seen_at": checked_at,
                "metadata": metadata,
            },
        )
        return jsonify({"success": True, "item": item, "result": result})
    except Exception as e:
        result.update({"ok": False, "message": str(e)})
        metadata["last_check"] = result
        item = update_device(
            device_id,
            {
                "status": "offline" if not device.get("current_task_id") else "error",
                "last_seen_at": checked_at,
                "metadata": metadata,
            },
        )
        return jsonify({"success": True, "error": str(e), "item": item, "result": result})


@app.post("/api/admin/devices/<int:device_id>/init")
def admin_init_device(device_id: int):
    device = next((item for item in list_devices() if int(item["id"]) == device_id), None)
    if not device:
        return jsonify({"success": False, "error": "device not found"}), 404

    metadata = _safe_json_loads(device.get("metadata_json"), {})
    init_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    result = {"started_at": init_at}
    init_result = _init_device_runtime(device)
    result.update(init_result)
    metadata["last_init"] = result

    next_status = "idle" if result.get("ok") and not device.get("current_task_id") else (
        "busy" if result.get("ok") else ("error" if device.get("current_task_id") else "offline")
    )
    item = update_device(
        device_id,
        {
            "status": next_status,
            "last_seen_at": init_at,
            "metadata": metadata,
        },
    )
    return jsonify({"success": True, "item": item, "result": result})


@app.post("/api/admin/devices/<int:device_id>/convert-mumu")
def admin_convert_device_to_mumu(device_id: int):
    devices = list_devices()
    device = next((item for item in devices if int(item["id"]) == device_id), None)
    if not device:
        return jsonify({"success": False, "error": "device not found"}), 404

    if device.get("current_task_id"):
        return jsonify({"success": False, "error": "device is busy with current task"}), 400

    used_indexes = {
        int(item["emulator_index"])
        for item in devices
        if item.get("id") != device_id and item.get("emulator_index") is not None
    }
    emulator_index = device.get("emulator_index")
    if emulator_index is None:
        emulator_index = 0
        while emulator_index in used_indexes:
            emulator_index += 1

    metadata = _safe_json_loads(device.get("metadata_json"), {})
    metadata["normalized_to_mumu"] = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "previous_device_type": device.get("device_type"),
        "previous_mode": device.get("mode"),
        "previous_serial": device.get("serial"),
    }
    item = update_device(
        device_id,
        {
            "device_type": "mumu",
            "mode": "local",
            "serial": "",
            "emulator_index": emulator_index,
            "status": "idle" if not device.get("current_task_id") else "busy",
            "metadata": metadata,
        },
    )
    return jsonify(
        {
            "success": True,
            "item": item,
            "result": {
                "ok": True,
                "message": "device converted to mumu/local",
                "emulator_index": emulator_index,
            },
        }
    )


@app.post("/api/admin/devices/<int:device_id>/assign-emulator-index")
def admin_assign_emulator_index(device_id: int):
    devices = list_devices()
    device = next((item for item in devices if int(item["id"]) == device_id), None)
    if not device:
        return jsonify({"success": False, "error": "device not found"}), 404

    if str(device.get("device_type") or "").strip().lower() != "mumu":
        return jsonify({"success": False, "error": "device is not mumu"}), 400

    used_indexes = {
        int(item["emulator_index"])
        for item in devices
        if item.get("id") != device_id and item.get("emulator_index") is not None
    }
    emulator_index = device.get("emulator_index")
    if emulator_index is None:
        emulator_index = 0
        while emulator_index in used_indexes:
            emulator_index += 1
    else:
        emulator_index = int(emulator_index)

    metadata = _safe_json_loads(device.get("metadata_json"), {})
    metadata["assigned_emulator_index"] = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "emulator_index": emulator_index,
    }
    item = update_device(
        device_id,
        {
            "emulator_index": emulator_index,
            "metadata": metadata,
        },
    )
    return jsonify(
        {
            "success": True,
            "item": item,
            "result": {
                "ok": True,
                "message": "emulator index assigned",
                "emulator_index": emulator_index,
            },
        }
    )


@app.post("/api/admin/devices/<int:device_id>/release")
def admin_release_device(device_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    auto_requeue = payload.get("auto_requeue", True)
    item, previous_task_id = force_reset_device_runtime(device_id, "idle")
    if not item:
        return jsonify({"success": False, "error": "device not found"}), 404
    requeued_task = None
    if previous_task_id:
        append_task_step(
            previous_task_id,
            "task_updated",
            "warning",
            payload={"manual_device_release": True, "device_id": device_id},
            error_message=f"设备 #{device_id} 被后台手动释放占用",
        )
        previous_task = get_task_instance(previous_task_id)
        if auto_requeue and _should_auto_requeue_task_after_device_reset(previous_task):
            requeued_task = requeue_task_instance(
                previous_task_id,
                reason=f"device #{device_id} was manually released",
                context_patch={"device_id": device_id, "source": "manual_device_release"},
            )
            append_task_step(
                previous_task_id,
                "task_requeued",
                "warning",
                payload={"device_id": device_id, "source": "manual_device_release"},
                error_message="device released manually, task requeued",
            )
    return jsonify(
        {
            "success": True,
            "item": item,
            "result": {
                "ok": True,
                "message": "device released",
                "previous_task_id": previous_task_id,
                "auto_requeued": bool(requeued_task),
                "requeued_task_id": requeued_task.get("id") if requeued_task else None,
            },
        }
    )


@app.post("/api/admin/devices/<int:device_id>/reset-idle")
def admin_reset_device_idle(device_id: int):
    payload, err = _get_json_payload()
    if err:
        return err
    auto_requeue = payload.get("auto_requeue", True)
    item, previous_task_id = force_reset_device_runtime(device_id, "idle")
    if not item:
        return jsonify({"success": False, "error": "device not found"}), 404
    requeued_task = None
    if previous_task_id:
        append_task_step(
            previous_task_id,
            "task_updated",
            "warning",
            payload={"manual_device_reset": True, "device_id": device_id},
            error_message=f"设备 #{device_id} 被后台手动重置为空闲",
        )
        previous_task = get_task_instance(previous_task_id)
        if auto_requeue and _should_auto_requeue_task_after_device_reset(previous_task):
            requeued_task = requeue_task_instance(
                previous_task_id,
                reason=f"device #{device_id} was manually reset to idle",
                context_patch={"device_id": device_id, "source": "manual_device_reset"},
            )
            append_task_step(
                previous_task_id,
                "task_requeued",
                "warning",
                payload={"device_id": device_id, "source": "manual_device_reset"},
                error_message="device reset manually, task requeued",
            )
    return jsonify(
        {
            "success": True,
            "item": item,
            "result": {
                "ok": True,
                "message": "device reset to idle",
                "previous_task_id": previous_task_id,
                "auto_requeued": bool(requeued_task),
                "requeued_task_id": requeued_task.get("id") if requeued_task else None,
            },
        }
    )


@app.get("/api/admin/preflight")
def admin_preflight():
    accounts = list_accounts()
    devices = list_devices()
    templates = list_task_templates()
    adb_path = _resolve_adb_path()
    uiautomator2_ready = importlib.util.find_spec("uiautomator2") is not None
    mumu_path = os.environ.get("MUMU_PATH", "")
    mumu_path_exists = bool(mumu_path) and os.path.exists(mumu_path)

    account_by_id = {item["id"]: item for item in accounts}
    ready_accounts = [
        item for item in accounts if bool(item.get("has_password")) and bool(item.get("device_id"))
    ]
    enabled_devices = [item for item in devices if bool(item.get("enabled", 1))]
    idle_devices = [item for item in enabled_devices if str(item.get("status") or "") == "idle"]

    ready_templates = []
    for template in templates:
        account = account_by_id.get(template.get("account_id"))
        has_actions = any(
            [
                bool(template.get("fetch_coupon")),
                bool(template.get("get_position")),
                bool(template.get("fetch_ipo")),
                bool(template.get("subscribe_ipo")),
                bool(template.get("cancel_ipo_codes")),
                bool(template.get("ipo_tasks")),
            ]
        )
        if account and account.get("device_id") and has_actions:
            ready_templates.append(template)

    warnings = []
    if not accounts:
        warnings.append("还没有配置账号")
    if not devices:
        warnings.append("还没有配置设备")
    if accounts and not ready_accounts:
        warnings.append("账号未达到可执行状态：请补充密码和默认设备")
    if templates and not ready_templates:
        warnings.append("模板未达到可执行状态：请绑定可用账号并至少启用一个动作")
    if not idle_devices and enabled_devices:
        warnings.append("当前没有空闲设备，排队任务会等待")
    if not templates:
        warnings.append("还没有配置任务模板")
    if not adb_path:
        warnings.append("未检测到 adb，自动化暂时无法连接 MuMu 里的 Android 设备")
    if not uiautomator2_ready:
        warnings.append("未安装 uiautomator2，Android UI 自动化还不能执行")
    if not mumu_path_exists:
        warnings.append("未配置有效的 MUMU_PATH，MuMu 模式可能无法自动启动")

    frontend_ready = os.path.exists(os.path.join(FRONTEND_DIST_DIR, "index.html"))
    env_summary = {
        "use_http_mode": os.environ.get("USE_HTTP_MODE", ""),
        "device_serial": bool(os.environ.get("DEVICE_SERIAL")),
        "mumu_path": mumu_path,
        "mumu_path_exists": mumu_path_exists,
        "data_api_url": bool(os.environ.get("DATA_API_URL")),
        "frontend_ready": frontend_ready,
        "config_db_exists": os.path.exists(os.path.join(BASE_DIR, "config.db")),
        "excel_fallback_present": os.path.exists(os.path.join(BASE_DIR, "user.xlsx"))
        or os.path.exists(os.path.join(BASE_DIR, "accounts.xlsx")),
        "adb_ready": bool(adb_path),
        "adb_path": adb_path,
        "uiautomator2_ready": uiautomator2_ready,
    }

    return jsonify(
        {
            "success": True,
            "ready": bool(ready_accounts and ready_templates and enabled_devices),
            "warnings": warnings,
            "counts": {
                "accounts_total": len(accounts),
                "accounts_ready": len(ready_accounts),
                "devices_total": len(devices),
                "devices_idle": len(idle_devices),
                "templates_total": len(templates),
                "templates_ready": len(ready_templates),
                "queued_tasks": count_task_instances_by_status("queued"),
                "running_tasks": count_task_instances_by_status("running"),
            },
            "env": env_summary,
        }
    )


@app.get("/api/admin/launcher/status")
def admin_launcher_status():
    return jsonify({"success": True, "item": _get_launcher_status()})


@app.post("/api/admin/launcher/start-worker")
def admin_launcher_start_worker():
    item = _start_worker_process()
    return jsonify({"success": True, "item": item})


@app.post("/api/admin/launcher/stop-worker")
def admin_launcher_stop_worker():
    item = _stop_worker_process()
    return jsonify({"success": True, "item": item})


@app.post("/api/admin/launcher/restart-worker")
def admin_launcher_restart_worker():
    _stop_worker_process()
    item = _start_worker_process()
    return jsonify({"success": True, "item": item})


@app.post("/api/admin/launcher/start-stack")
def admin_launcher_start_stack():
    worker = _start_worker_process()
    return jsonify({"success": True, "item": {"worker": worker, "status": _get_launcher_status()}})


@app.get("/api/admin/setup/env")
def admin_setup_env():
    return jsonify({"success": True, "item": _read_env_setup_summary()})


@app.post("/api/admin/setup/env")
def admin_update_setup_env():
    payload, err = _get_json_payload()
    if err:
        return err
    try:
        item = _save_env_setup(payload)
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    return jsonify({"success": True, "item": item})


@app.post("/api/admin/setup/import-excel")
def admin_import_excel():
    item = _import_excel_to_db()
    return jsonify({"success": True, "item": item})


@app.get("/api/admin/artifacts/<path:filename>")
def admin_artifact(filename: str):
    safe_name = os.path.basename(filename)
    file_path = os.path.join(LOG_DIR, safe_name)
    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        return jsonify({"success": False, "error": "artifact not found"}), 404
    return send_file(file_path)


@app.get("/")
def index():
    return send_file(os.path.join(BASE_DIR, "index.html"))


def _serve_admin_entry():
    dist_index = os.path.join(FRONTEND_DIST_DIR, "index.html")
    if os.path.exists(dist_index):
        return send_file(dist_index)
    return send_file(os.path.join(BASE_DIR, "admin.html"))


@app.get("/admin")
def admin_page():
    return _serve_admin_entry()


@app.get("/admin.html")
def admin_page_file():
    return _serve_admin_entry()


@app.get("/admin-static/<path:filename>")
def admin_static(filename: str):
    file_path = os.path.join(FRONTEND_DIST_DIR, filename)
    if os.path.exists(file_path):
        return send_file(file_path)
    return jsonify({"success": False, "error": "admin static asset not found"}), 404


def start_server():
    init_db()
    load_latest_from_db()
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5002"))
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logger.info("Data Server")
    logger.info("GET  /                  page")
    logger.info("GET  /admin             admin")
    logger.info("POST /api/data          report data")
    logger.info("GET  /api/data          latest data")
    logger.info("GET  /api/history/<id>  history")
    logger.info("GET  /api/admin/*       config center")
    start_server()
