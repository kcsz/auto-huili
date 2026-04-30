"""
采集流程模块 - 账户数据采集编排
"""

import json
import os
import time
import threading
from collections import deque
from datetime import datetime

from config_store import (
    acquire_device_for_task,
    append_task_step,
    defer_task_instance,
    get_runtime_account,
    list_task_instances_by_status,
    mark_task_assigned,
    mark_task_finished,
    mark_task_running,
    mark_task_saving_result,
    requeue_task_instance,
)

from .config import (
    bind_log_context,
    get_logger,
    global_login_lock,
    parse_accounts,
    parse_serials,
    reset_log_context,
    DEBUG_KEEP_ALIVE,
    LOG_DIR,
    MUMU_PATH,
    USE_HTTP_MODE,
)
from .elements import PKG
from .device import connect_emu, connect_direct
from .login import login
from .position import navigate_to_position, get_data
from .data import save_data
from .watcher import setup_watchers
from .coupon import fetch_coupons
from .ipo import (
    fetch_ipo_orders,
    fetch_ipo_snapshot,
    subscribe_ipo,
    cancel_ipo_orders,
    parse_order_list,
    preview_ipo_subscription,
    preview_ipo_cancellation,
)

# 登录锁超时：最多等待多少秒抢锁（超时则报错跳过，防止一个账户卡死拖垮所有线程）
LOGIN_LOCK_TIMEOUT = int(os.getenv("LOGIN_LOCK_TIMEOUT", "300"))
AUTO_RETRY_LIMITS = {
    "device": max(int(os.getenv("TASK_AUTO_RETRY_DEVICE_LIMIT", "2")), 0),
    "ui": max(int(os.getenv("TASK_AUTO_RETRY_UI_LIMIT", "1")), 0),
    "report": max(int(os.getenv("TASK_AUTO_RETRY_REPORT_LIMIT", "2")), 0),
    "unknown": max(int(os.getenv("TASK_AUTO_RETRY_UNKNOWN_LIMIT", "1")), 0),
}

logger = get_logger("collector")
task_logger = get_logger("task")


def _emit_task_phase(phase_callback, step_name: str, status: str, payload: dict | None = None, error_message: str = ""):
    if callable(phase_callback):
        phase_callback(step_name, status, payload=payload, error_message=error_message)


class FlowTracker:
    """Emit concise progress snapshots so logs show done/current/pending at a glance."""

    def __init__(self, logger_instance, flow_name: str, steps: list[tuple[str, str]]):
        self.logger = logger_instance
        self.flow_name = flow_name
        self.labels = {step_id: label for step_id, label in steps}
        self.order = [step_id for step_id, _ in steps]
        self.state = {step_id: "pending" for step_id in self.order}

    def _snapshot(self, current_step: str | None = None) -> tuple[int, str, str, str]:
        total = max(len(self.order), 1)
        done_steps = [self.labels[step_id] for step_id in self.order if self.state.get(step_id) in {"success", "skipped"}]
        pending_steps = [self.labels[step_id] for step_id in self.order if self.state.get(step_id) == "pending"]
        current_label = self.labels.get(current_step or "", "-")
        progress = int(round(len(done_steps) * 100 / total))
        return progress, ",".join(done_steps) or "-", current_label, ",".join(pending_steps) or "-"

    def mark(self, step_id: str, status: str, note: str = "", level: str = "info"):
        if step_id not in self.state:
            return
        self.state[step_id] = status
        progress, done_text, current_text, pending_text = self._snapshot(None if status in {"success", "skipped"} else step_id)
        log_method = getattr(self.logger, level, self.logger.info)
        log_method(
            "[进度] %s %s%% | done=%s | current=%s | pending=%s%s",
            self.flow_name,
            progress,
            done_text,
            current_text,
            pending_text,
            f" | note={note}" if note else "",
            extra={"step": step_id},
        )

    def start(self, step_id: str, note: str = ""):
        self.mark(step_id, "running", note=note)

    def success(self, step_id: str, note: str = ""):
        self.mark(step_id, "success", note=note)

    def skip(self, step_id: str, note: str = ""):
        self.mark(step_id, "skipped", note=note)

    def fail(self, step_id: str, note: str = ""):
        self.mark(step_id, "failed", note=note, level="error")


def _resolve_wait_seconds(cfg_flags: dict | None) -> float:
    if not isinstance(cfg_flags, dict):
        return 0.0
    try:
        return float(cfg_flags.get("wait_seconds") or 0)
    except Exception:
        return 0.0


def _should_keep_alive(cfg_flags: dict | None) -> bool:
    return DEBUG_KEEP_ALIVE or _resolve_wait_seconds(cfg_flags) < 0


def _parse_task_context(task: dict) -> dict:
    raw_context = task.get("context_json")
    if isinstance(raw_context, dict):
        return dict(raw_context)
    try:
        parsed = json.loads(raw_context or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _classify_retry_category(error_message: str) -> str:
    text = str(error_message or "").lower()
    if any(keyword in text for keyword in ["password", "login", "otp", "2fa", "验证码"]):
        return "login"
    if any(keyword in text for keyword in ["not installed", "path", "module named", "环境", "缺少"]):
        return "environment"
    if any(keyword in text for keyword in ["device", "adb", "mumu", "serial", "uiautomator2"]):
        return "device"
    if any(keyword in text for keyword in ["xml", "element", "ui", "页面", "控件", "识别"]):
        return "ui"
    if any(keyword in text for keyword in ["data", "save", "report", "api", "db", "result"]):
        return "report"
    return "unknown"


def _resolve_auto_retry_state(task: dict, error_message: str) -> tuple[bool, str, int, int]:
    category = _classify_retry_category(error_message)
    limit = AUTO_RETRY_LIMITS.get(category, 0)
    if category in {"login", "environment"} or limit <= 0:
        return False, category, 0, limit

    context = _parse_task_context(task)
    auto_retry = context.get("auto_retry") if isinstance(context.get("auto_retry"), dict) else {}
    count = int(auto_retry.get("count") or 0)
    return count < limit, category, count, limit


def _normalize_ipo_code(value) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _is_effective_ipo_order(order: dict) -> bool:
    status_text = str(order.get("状态") or "").strip()
    if not status_text:
        return True
    inactive_keywords = ("取消", "撤", "失败", "拒绝", "作废", "无效")
    return not any(keyword in status_text for keyword in inactive_keywords)


def _find_effective_ipo_order(orders: list[dict], stock_code: str) -> dict | None:
    target_code = _normalize_ipo_code(stock_code)
    if not target_code:
        return None
    for order in orders or []:
        if _normalize_ipo_code(order.get("代码")) == target_code and _is_effective_ipo_order(order):
            return order
    return None


def _find_ipo_order(orders: list[dict], stock_code: str) -> dict | None:
    target_code = _normalize_ipo_code(stock_code)
    if not target_code:
        return None
    for order in orders or []:
        if _normalize_ipo_code(order.get("代码")) == target_code:
            return order
    return None


def _is_cancelled_ipo_order(order: dict | None) -> bool:
    if not isinstance(order, dict):
        return False
    status_text = str(order.get("状态") or "").strip()
    return any(keyword in status_text for keyword in ("取消", "撤", "已撤"))


def _reconcile_ipo_subscribe_results(results: list[dict], orders: list[dict]) -> dict:
    """Use broker records as final evidence when submit confirmation timed out."""
    success_count = 0
    confirmed_count = 0
    for row in results:
        stock_code = str(row.get("stock_code") or "").strip()
        outcome = row.get("result")
        outcome_items = list(outcome) if isinstance(outcome, (list, tuple)) else []
        while len(outcome_items) < 8:
            outcome_items.append("" if len(outcome_items) != 7 else False)

        raw_ok = bool(outcome_items[7])
        matched_order = _find_effective_ipo_order(orders, stock_code)
        confirmed_by_record = matched_order is not None
        final_ok = raw_ok or confirmed_by_record
        raw_message = str(outcome_items[6] or "").strip()

        if confirmed_by_record:
            confirmed_count += 1
            row["matched_order"] = matched_order
            row["confirmed_by_record"] = True
            if not raw_ok:
                row["raw_result"] = outcome
                outcome_items[0] = matched_order.get("名称") or outcome_items[0]
                outcome_items[1] = matched_order.get("代码") or outcome_items[1] or stock_code
                outcome_items[2] = matched_order.get("数量") or outcome_items[2]
                outcome_items[3] = matched_order.get("价格") or outcome_items[3]
                outcome_items[4] = matched_order.get("总额") or outcome_items[4]
                outcome_items[5] = matched_order.get("手续费") or outcome_items[5]
                outcome_items[6] = f"申购记录确认成功（原始结果：{raw_message or '未确认'}）"
                outcome_items[7] = True
                row["result"] = outcome_items
        else:
            row["confirmed_by_record"] = False

        row["success"] = final_ok
        row["message"] = str(outcome_items[6] or raw_message or ("认购成功" if final_ok else "未确认成功"))
        if final_ok:
            success_count += 1

    return {
        "success_count": success_count,
        "failed_count": max(len(results) - success_count, 0),
        "confirmed_count": confirmed_count,
    }


def _reconcile_ipo_cancel_results(
    target_codes: list[str],
    raw_results: list[dict],
    orders: list[dict],
    post_check_available: bool,
) -> tuple[list[dict], dict]:
    """Collapse duplicate cancel rows and use broker records as final evidence."""
    reconciled = []
    success_count = 0
    cancelled_count = 0
    noop_count = 0
    confirmed_count = 0
    raw_by_code: dict[str, list[dict]] = {}
    for item in raw_results or []:
        code = _normalize_ipo_code(item.get("代码"))
        if code:
            raw_by_code.setdefault(code, []).append(item)

    normalized_targets = []
    for code in target_codes:
        normalized = _normalize_ipo_code(code)
        if normalized and normalized not in normalized_targets:
            normalized_targets.append(normalized)

    for code in normalized_targets:
        code_results = raw_by_code.get(code, [])
        raw_success = any(bool(item.get("成功")) for item in code_results)
        raw_status = "；".join(str(item.get("状态") or "").strip() for item in code_results if str(item.get("状态") or "").strip())
        matched_order = _find_ipo_order(orders, code)
        active_order = _find_effective_ipo_order(orders, code)
        cancelled_by_record = _is_cancelled_ipo_order(matched_order)
        absent_after_check = post_check_available and active_order is None
        confirmed_by_record = cancelled_by_record or absent_after_check
        final_ok = raw_success or confirmed_by_record

        no_action_needed = False
        if cancelled_by_record:
            final_status = "撤销记录确认成功"
        elif absent_after_check:
            final_status = "无需撤销：未找到有效申购记录"
            no_action_needed = not raw_success
        elif raw_success:
            final_status = "已取消"
        else:
            final_status = raw_status or "未确认撤销"

        row = {
            "代码": code,
            "状态": final_status,
            "成功": final_ok,
            "confirmed_by_record": confirmed_by_record,
            "no_action_needed": no_action_needed,
            "matched_order": matched_order or {},
            "raw_results": code_results,
        }
        if raw_status and raw_status != final_status:
            row["原始状态"] = raw_status
        reconciled.append(row)
        if final_ok:
            success_count += 1
        if raw_success or cancelled_by_record:
            cancelled_count += 1
        if no_action_needed:
            noop_count += 1
        if confirmed_by_record:
            confirmed_count += 1

    return reconciled, {
        "success_count": success_count,
        "cancelled_count": cancelled_count,
        "noop_count": noop_count,
        "failed_count": max(len(reconciled) - success_count, 0),
        "confirmed_count": confirmed_count,
    }


def _task_result_overall_success(result) -> bool:
    if isinstance(result, dict) and result.get("overall_success") is False:
        return False
    return True


def collect_account(
    d,
    username: str,
    password: str,
    real_name: str = "",
    ipo_tasks: list = None,
    cfg_flags: dict = None,
    phase_callback=None,
):
    """在已连接的设备上采集单个账户数据，并根据配置执行任务。"""
    account_label = real_name or username
    context_token = bind_log_context(account=username)
    wait_seconds = _resolve_wait_seconds(cfg_flags)

    def resolve(key, env_var):
        val = cfg_flags.get(key) if cfg_flags else None
        if val is not None:
            return val
        s = os.getenv(env_var, "false").lower()
        return s in ["1", "true"]

    def resolve_cancel(key, env_var):
        val = cfg_flags.get(key) if cfg_flags else None
        if val is not None:
            return val
        s = os.getenv(env_var, "").replace("，", ",").lower()
        if not s or s in ["0", "false"]:
            return None
        return [x.strip() for x in s.split(",") if x.strip()]

    def normalize_qty(value):
        s = str(value or "").replace(",", "").strip().lower()
        return s if s.isdigit() else None

    def parse_money(value) -> float:
        s = str(value or "0").replace(",", "").replace("$", "").strip()
        try:
            return float(s) if s else 0.0
        except Exception:
            return 0.0

    def is_inactive_ipo_status(status_text: str) -> bool:
        status_text = str(status_text or "").strip()
        return any(flag in status_text for flag in ["已取消", "取消", "撤回", "失败"])

    def calc_reserved_cash(orders: list) -> tuple[float, int]:
        reserved = 0.0
        count = 0
        for order in orders or []:
            status_text = str(order.get("状态", "")).strip()
            if is_inactive_ipo_status(status_text) or "成功申请" in status_text:
                continue
            amount = parse_money(order.get("总额"))
            if amount <= 0:
                continue
            reserved += amount * 0.1 + 88
            count += 1
        return reserved, count

    try:
        logger.info("[采集] === 账户 %s ===", account_label)

        cancel_targets = resolve_cancel("cancel_ipo", "ENABLE_CANCEL_IPO")
        do_cancel = bool(cancel_targets)
        do_coupon = resolve("fetch_coupon", "ENABLE_FETCH_COUPON")
        do_pos = resolve("get_position", "ENABLE_GET_POSITION")
        do_fetch = resolve("fetch_ipo", "ENABLE_FETCH_IPO")
        do_sub = resolve("subscribe_ipo", "ENABLE_SUBSCRIBE_IPO")
        tasks = ipo_tasks if ipo_tasks else []
        forced_cancel_targets = []

        if do_sub and tasks and not do_pos:
            logger.info("[配置] 检测到申购任务，强制开启「查仓底」流程以获取现金余额")
            do_pos = True

        progress_steps = [("login", "登录")]
        if do_coupon:
            progress_steps.append(("coupon", "查优惠券"))
        if do_pos:
            progress_steps.append(("position", "查仓底"))
        if do_sub and tasks:
            progress_steps.extend([
                ("ipo_precheck", "IPO预检"),
                ("ipo_cancel", "取消申购"),
                ("ipo_subscribe", "IPO申购"),
                ("ipo_fetch", "查询记录"),
                ("ipo_reconcile", "补申购校验"),
            ])
        elif do_fetch or do_cancel:
            progress_steps.extend([
                ("ipo_cancel", "取消申购"),
                ("ipo_fetch", "查询记录"),
            ])
        progress_steps.extend([("save_result", "保存结果"), ("cleanup", "清理退出")])
        progress = FlowTracker(task_logger, "collect_account", progress_steps)

        display_name = f"{real_name} {username}".strip() if real_name else username
        data = {
            "账户": username,
            "登录账号": username,
            "账户编号": username,
            "配置账户": username,
            "姓名": real_name,
            "展示名称": display_name,
            "采集时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "数据状态": "正常",
            "优惠券": [],
            "昨日结存": "未采集",
            "资产净值": "未采集",
            "可用现金": "未采集",
            "证券市值": "未采集",
            "支票及转账": "未采集",
            "即时收支": "未采集",
        }

        d.app_stop(PKG)

        from .device import start_app

        progress.start("login", "启动并登录 App")
        app_ready = start_app(d)
        if not app_ready:
            progress.fail("login", "检测到新安装 App，按要求停止后续流程")
            logger.info("[采集] 检测到 App 为本次新安装，按要求结束当前账户后续流程")
            return {
                "账户": username,
                "登录账号": username,
                "账户编号": username,
                "姓名": real_name,
                "展示名称": display_name,
                "采集时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "数据状态": "已安装 App，停止后续流程",
            }

        _emit_task_phase(phase_callback, "task_login_started", "running", {"account": username})
        login(d, username, password)
        setup_watchers(d)
        _emit_task_phase(phase_callback, "task_login_completed", "success", {"account": username})
        progress.success("login", "已进入 App 主流程")

        _emit_task_phase(
            phase_callback,
            "task_collect_started",
            "running",
            {
                "account": username,
                "has_ipo_tasks": bool(tasks),
                "fetch_coupon": bool(do_coupon),
                "get_position": bool(do_pos),
                "fetch_ipo": bool(do_fetch),
                "subscribe_ipo": bool(do_sub),
            },
        )

        if do_coupon:
            progress.start("coupon")
            coupons = fetch_coupons(d)
            data["优惠券"] = coupons
            save_data(data)
            progress.success("coupon", f"优惠券 {len(coupons)} 条")
        else:
            progress.skip("coupon", "未启用优惠券采集")
            logger.info("[流程] 根据配置跳过「查优惠券」")

        if do_pos:
            progress.start("position")
            navigate_to_position(d)
            pos_data = get_data(d)
            data.update(pos_data)
            progress.success("position", f"可用现金={data.get('可用现金')}")
        else:
            skip_msg = "已跳过"
            data.update({
                "数据状态": "已跳过仓底采集",
                "昨日结存": skip_msg,
                "资产净值": skip_msg,
                "可用现金": skip_msg,
                "证券市值": skip_msg,
                "支票及转账": skip_msg,
                "即时收支": skip_msg,
            })
            progress.skip("position", "未启用仓底采集")
            logger.info("[流程] 根据配置跳过「查仓底」")

        existing_orders = []
        filtered_cancel_targets = cancel_targets.copy() if isinstance(cancel_targets, list) else []
        filtered_tasks = tasks.copy()
        display_cash = parse_money(data.get("可用现金"))
        effective_cash = display_cash
        precheck_required = do_sub and bool(filtered_tasks)

        if precheck_required:
            progress.start("ipo_precheck")
            try:
                existing_orders = fetch_ipo_orders(d, include_skipped=True)
                reserved_cash, reserved_count = calc_reserved_cash(existing_orders)
                effective_cash = max(display_cash - reserved_cash, 0.0)
                logger.info("[IPO额度] 页面可用 %.2f - 已占用 %.2f（%d条）= 可申购 %.2f", display_cash, reserved_cash, reserved_count, effective_cash)
                progress.success("ipo_precheck", f"可申购={effective_cash:.2f}")
            except Exception as e:
                logger.warning("[IPO预查询] 申购前查询认购记录失败，按原流程继续: %s", e)
                existing_orders = []
                progress.fail("ipo_precheck", str(e))

            existing_pairs = set()
            existing_code_to_qtys = {}
            cancelled_codes = set()
            active_codes = set()
            for order in existing_orders:
                order_code = str(order.get("代码", "")).strip()
                order_qty = normalize_qty(order.get("数量"))
                status_text = str(order.get("状态", "")).strip()
                is_cancelled = is_inactive_ipo_status(status_text)
                if order_code and order_qty and not is_cancelled:
                    existing_pairs.add((order_code, order_qty))
                    existing_code_to_qtys.setdefault(order_code, set()).add(order_qty)
                if not order_code:
                    continue
                if is_cancelled:
                    cancelled_codes.add(order_code)
                else:
                    active_codes.add(order_code)

            skipped_cancel_codes = cancelled_codes - active_codes
            matched_pairs = set()
            changed_qty_codes = set()

            for stock_code, target_qty in filtered_tasks:
                code = str(stock_code).strip()
                norm_qty = normalize_qty(target_qty)
                pair = (code, norm_qty)
                existing_qtys = existing_code_to_qtys.get(code, set())
                if norm_qty and pair in existing_pairs:
                    matched_pairs.add(pair)
                elif norm_qty and existing_qtys and norm_qty not in existing_qtys:
                    changed_qty_codes.add(code)
                elif norm_qty is None and existing_qtys:
                    changed_qty_codes.add(code)

            if skipped_cancel_codes:
                filtered_cancel_targets = [
                    code for code in filtered_cancel_targets
                    if str(code).strip() not in skipped_cancel_codes
                ]
                logger.info("[IPO对冲] 预查询已确认 %d 只股票仅存在取消类记录，跳过取消流程: %s", len(skipped_cancel_codes), sorted(skipped_cancel_codes))

            if matched_pairs:
                filtered_tasks = [
                    item for item in filtered_tasks
                    if (str(item[0]).strip(), normalize_qty(item[1])) not in matched_pairs
                ]
                logger.info("[IPO对冲] 已按代码+数量跳过 %d 组重复申购项", len(matched_pairs))

            if changed_qty_codes:
                for code in sorted(changed_qty_codes):
                    if code not in filtered_cancel_targets:
                        filtered_cancel_targets.append(code)
                    if code not in forced_cancel_targets:
                        forced_cancel_targets.append(code)
                logger.info("[IPO对冲] 检测到 %d 只股票已有有效记录但本次需重新申购，将先取消后再申购: %s", len(changed_qty_codes), sorted(changed_qty_codes))

        cancel_results = []
        should_cancel = do_cancel or bool(forced_cancel_targets)
        if should_cancel:
            progress.start("ipo_cancel")
            logger.warning("[流程] 触发「取消认购新股」，在查仓底后执行，不中断后续流程。")
            data["数据状态"] = "执行取消认购"
            if filtered_cancel_targets:
                try:
                    cancel_results = cancel_ipo_orders(d, filtered_cancel_targets.copy())
                    progress.success("ipo_cancel", f"目标={','.join(filtered_cancel_targets)}")
                except Exception as e:
                    logger.warning("[IPO取消] 执行取消流程异常，继续后续流程: %s", e)
                    cancel_results = []
                    progress.fail("ipo_cancel", str(e))
            else:
                logger.info("[IPO取消] 没有需要执行取消的股票代码（可能已被对冲过滤或无需取消）。")
                progress.skip("ipo_cancel", "没有可取消代码")
        elif any(step_id == "ipo_cancel" for step_id, _ in progress_steps):
            progress.skip("ipo_cancel", "未触发取消流程")

        if should_cancel and do_sub and filtered_tasks:
            try:
                time.sleep(1)
                existing_orders = parse_order_list(d, mode="subscription", include_skipped=True, allow_swipe=True, verbose=False)
                reserved_cash, reserved_count = calc_reserved_cash(existing_orders)
                effective_cash = max(display_cash - reserved_cash, 0.0)
                logger.info("[IPO额度] 取消后重算：页面可用 %.2f - 已占用 %.2f（%d条）= 可申购 %.2f", display_cash, reserved_cash, reserved_count, effective_cash)
            except Exception as e:
                logger.warning("[IPO额度] 取消后读取认购记录失败，沿用可申购 %.2f: %s", effective_cash, e)

        successful_sub_codes = set()
        if do_sub and filtered_tasks:
            progress.start("ipo_subscribe", f"共 {len(filtered_tasks)} 只股票")
            for stock_code, target_qty in filtered_tasks:
                try:
                    s_name, s_code, s_qty, s_price, s_amount, s_fee, s_msg, s_ok = subscribe_ipo(
                        d, stock_code, effective_cash, target_qty
                    )
                    if not s_ok:
                        logger.warning("[IPO] %s 认购失败: %s", stock_code, s_msg)
                    if s_ok:
                        successful_sub_codes.add(str(s_code or stock_code).strip())
                        used_cash = parse_money(s_amount) * 0.1 + 88 if parse_money(s_amount) > 0 else 0.0
                        effective_cash = max(effective_cash - used_cash, 0.0)
                        logger.info("[IPO额度] %s 成功，占用 %.2f，剩余 %.2f", stock_code, used_cash, effective_cash)
                        time.sleep(3)
                except Exception as e:
                    logger.error("[IPO] %s 认购异常: %s", stock_code, e)
            progress.success("ipo_subscribe", f"成功={len(successful_sub_codes)} 剩余可申购={effective_cash:.2f}")
        elif do_sub:
            logger.info("[IPO] 无有效申购任务")
            progress.skip("ipo_subscribe", "无有效申购任务")
        elif any(step_id == "ipo_subscribe" for step_id, _ in progress_steps):
            progress.skip("ipo_subscribe", "未启用新股认购")

        if do_fetch:
            from .utils import safe_click as _sc
            from .elements import ID_BACK_BTN

            logger.info("[流程] 返回主页面，准备查询认购记录...")
            _sc(d, resource_id=ID_BACK_BTN, timeout=5)
            time.sleep(2)

        if do_fetch or should_cancel:
            progress.start("ipo_fetch")
            try:
                ipo_snapshot = fetch_ipo_snapshot(d)
                existing_orders = ipo_snapshot.get("subscriptions", [])
                data["新股认购记录"] = existing_orders
                data["中签记录"] = ipo_snapshot.get("allotments", [])
                logger.info("[IPO查询] 已读到 %d 条认购记录，%d 条中签记录", len(existing_orders), len(data["中签记录"]))
                progress.success("ipo_fetch", f"认购记录={len(existing_orders)}")
            except Exception as e:
                logger.warning("[IPO查询] 失败: %s", e)
                data["新股认购记录"] = []
                data["中签记录"] = []
                existing_orders = []
                progress.fail("ipo_fetch", str(e))
        elif any(step_id == "ipo_fetch" for step_id, _ in progress_steps):
            existing_orders = []
            logger.info("[流程] 根据配置跳过「查询记录」")
            progress.skip("ipo_fetch", "未启用记录查询")

        if do_sub and filtered_tasks and existing_orders is not None:
            progress.start("ipo_reconcile")
            confirmed_codes = set()
            for order in existing_orders:
                code = str(order.get("代码", "")).strip()
                status_text = str(order.get("状态", "")).strip()
                if code and not is_inactive_ipo_status(status_text):
                    confirmed_codes.add(code)

            missing_tasks = []
            for stock_code, target_qty in filtered_tasks:
                sc = str(stock_code).strip()
                if sc not in confirmed_codes and sc not in successful_sub_codes:
                    missing_tasks.append((stock_code, target_qty))

            if missing_tasks:
                logger.warning("[补申购] 检测到 %d 只股票在认购记录中未找到，开始补申购: %s", len(missing_tasks), [t[0] for t in missing_tasks])
                for stock_code, target_qty in missing_tasks:
                    try:
                        s_name, s_code, s_qty, s_price, s_amount, s_fee, s_msg, s_ok = subscribe_ipo(
                            d, stock_code, effective_cash, target_qty
                        )
                        if s_ok:
                            successful_sub_codes.add(str(s_code or stock_code).strip())
                            used_cash = parse_money(s_amount) * 0.1 + 88 if parse_money(s_amount) > 0 else 0.0
                            effective_cash = max(effective_cash - used_cash, 0.0)
                            logger.info("[IPO额度] %s 补购成功，占用 %.2f，剩余 %.2f", stock_code, used_cash, effective_cash)
                            time.sleep(3)
                        else:
                            logger.warning("[补申购] %s 补认购失败: %s", stock_code, s_msg)
                    except Exception as e:
                        logger.error("[补申购] %s 异常: %s", stock_code, e)

                if do_fetch or should_cancel:
                    try:
                        existing_orders = fetch_ipo_orders(d)
                        data["新股认购记录"] = existing_orders
                        logger.info("[IPO查询-补后] 已读到 %d 条认购记录", len(existing_orders))
                    except Exception as e:
                        logger.warning("[IPO查询-补后] 失败: %s", e)
                progress.success("ipo_reconcile", f"补申购={len(missing_tasks)}")
            else:
                logger.info("[补申购] 所有申购股票均已在认购记录中确认存在，无需补购")
                progress.success("ipo_reconcile", "无需补申购")
        elif any(step_id == "ipo_reconcile" for step_id, _ in progress_steps):
            progress.skip("ipo_reconcile", "无申购任务或查询记录为空")

        _emit_task_phase(
            phase_callback,
            "task_collect_completed",
            "success",
            {
                "account": username,
                "data_status": data.get("数据状态"),
            },
        )

        progress.start("save_result")
        save_data(data)
        progress.success("save_result", f"状态={data.get('数据状态')}")

        progress.start("cleanup")
        if wait_seconds > 0:
            logger.info("[wait] account %s completed; keeping app open for %.0fs before cleanup", account_label, wait_seconds)
            time.sleep(wait_seconds)

        if not _should_keep_alive(cfg_flags):
            d.app_stop(PKG)
            try:
                d.watcher.stop()
            except Exception:
                pass
            logger.info("[采集] 账户 %s 完成并关闭 [ok]", account_label)
            progress.success("cleanup", "已退出 App 并停止 watcher")
        else:
            reason = "negative wait_seconds" if wait_seconds < 0 else "DEBUG_KEEP_ALIVE enabled"
            logger.info("[debug] %s; keeping app state for account %s [ok]", reason, account_label)
            progress.success("cleanup", reason)
    finally:
        reset_log_context(context_token)


def report_failed_data(username: str, error_msg: str, real_name: str = ""):
    """当账户彻底失败后，上报一份全 0 数据，确保网页端能感知到今日的异常状态。"""
    clean_msg = str(error_msg).split('\n')[0][:30]    # 精简错误信息
    logger.warning("[兜底] 账户 %s 采集彻底失败 (%s)，正在上报异常状态...", username, clean_msg)
    
    # 构造一份带有异常描述的"失败"数据
    err_label = f"失败({clean_msg})"
    display_name = f"{real_name} {username}".strip() if real_name else username
    fail_data = {
        "账户": username,
        "登录账号": username,
        "账户编号": username,
        "配置账户": username,
        "姓名": real_name,
        "展示名称": display_name,
        "数据状态": f"⚠ {clean_msg}",
        "采集时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "昨日结存": err_label,
        "资产净值": err_label,
        "可用现金": err_label,
        "证券市值": err_label,
        "支票及转账": err_label,
        "即时收支": err_label,
        "持仓": [],
        "暗盘持仓": [],
        "新股认购": {"状态": "采集失败", "成功": False}
    }
    save_data(fail_data)


# ─── 单模拟器批量采集 ────────────────────────────────────
def collect_batch(emu_index: int, accounts: list):
    """在一个模拟器上顺序采集多个账户，支持错误重试入队。"""
    import os
    from .config import DEVICE_SERIAL

    mumu = None
    name_list = [(a[2] if len(a) > 2 and a[2] else a[0]) for a in accounts]
    logger.info("[批次] 模拟器 #%d 启动，共 %d 个账户: %s",
                emu_index, len(name_list), ", ".join(name_list))
    
    # 初始化任务队列和重试计数器
    task_queue = deque(accounts)
    retry_counts = {a[0]: 0 for a in accounts}
    
    try:
        if MUMU_PATH and not USE_HTTP_MODE:
            d, mumu = connect_emu(emu_index, name_list)
        else:
            # HTTP 模式或纯直连模式：按索引从设备池中取对应的 IP/Serial
            serials = parse_serials()
            from .config import DEVICE_SERIAL
            target_device = serials[emu_index % len(serials)] if serials else DEVICE_SERIAL
            d = connect_direct(target_device)

        while task_queue:
            item = task_queue.popleft()
            # 兼容旧版本：若 Excel 数据不足 5 项，则使用默认值
            username, password = item[0], item[1]
            real_name = item[2] if len(item) > 2 else ""
            ipo_tasks = item[3] if len(item) > 3 else []
            cfg_flags = item[4] if len(item) > 4 else {}
            account_label = real_name or username
            
            try:
                collect_account(d, username, password, real_name, ipo_tasks, cfg_flags)
            except Exception as e:
                retry_counts[username] += 1
                curr_cnt = retry_counts[username]
                
                logger.error("[采集] 账户 %s 环节出错 (第 %d 次): %s", account_label, curr_cnt, e)
                
                # 出错后立即关闭守卫，防止干扰下一次登录
                try: d.watcher.stop()
                except: pass
                
                # 保存截图记录现场
                try:
                    safe_label = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in account_label)
                    pic_name = os.path.join(LOG_DIR, f"error_{safe_label}_try{curr_cnt}.png")
                    d.screenshot(pic_name)
                    logger.info("[采集] 错误截图已保存: %s", pic_name)
                except: pass
                
                if curr_cnt < 2:
                    logger.warning("[采集] 账户 %s 失败，准备重试...", account_label)
                    report_failed_data(username, f"重试中({curr_cnt}/2): {str(e)}", real_name)
                    task_queue.append(item)
                else:
                    logger.error("[采集] 账户 %s 已失败 2 次，放弃采集", account_label)
                    report_failed_data(username, f"最终失败: {str(e)}", real_name)
                    
    finally:
        try:
            if 'd' in locals():
                d.watcher.stop()
        except: pass
        
        # 只有非调试模式才关闭模拟器
        if mumu and not DEBUG_KEEP_ALIVE:
            mumu.shutdown(emu_index)
        elif mumu and DEBUG_KEEP_ALIVE:
            logger.info("[调试] DEBUG_KEEP_ALIVE 开启，跳过关闭模拟器 #%d", emu_index)


def _prepare_runtime_environment():
    """确保 MuMu ADB 路径可被识别。"""
    if MUMU_PATH and os.path.exists(MUMU_PATH):
        if MUMU_PATH not in os.environ.get("PATH", ""):
            os.environ["PATH"] = MUMU_PATH + os.pathsep + os.environ.get("PATH", "")
            logger.debug("[环境] 已注入 MuMu ADB 路径到系统 PATH: %s", MUMU_PATH)


def _collect_single_runtime_account(item, phase_callback=None):
    username, password = item[0], item[1]
    real_name = item[2] if len(item) > 2 else ""
    ipo_tasks = item[3] if len(item) > 3 else []
    cfg_flags = item[4] if len(item) > 4 else {}
    emu_index = item[5] if len(item) > 5 else 0
    account_label = real_name or username

    d = None
    mumu = None
    try:
        if MUMU_PATH and not USE_HTTP_MODE:
            if emu_index is None:
                raise RuntimeError(f"账户 {username} 未绑定模拟器编号")
            d, mumu = connect_emu(emu_index, [account_label])
        else:
            serials = parse_serials()
            from .config import DEVICE_SERIAL
            serial_index = int(emu_index or 0)
            target_device = serials[serial_index % len(serials)] if serials else DEVICE_SERIAL
            d = connect_direct(target_device)

        collect_account(d, username, password, real_name, ipo_tasks, cfg_flags, phase_callback=phase_callback)
    finally:
        try:
            if d is not None:
                d.watcher.stop()
        except Exception:
            pass
        if mumu and not _should_keep_alive(cfg_flags):
            try:
                mumu.shutdown(emu_index)
            except Exception:
                pass


def _run_task_collect(runtime_account, phase_callback=None):
    _collect_single_runtime_account(runtime_account, phase_callback=phase_callback)
    return {
        "account": runtime_account[0],
        "task_type": "collect",
    }


def _with_collect_overrides(runtime_account, overrides: dict):
    username, password = runtime_account[0], runtime_account[1]
    real_name = runtime_account[2] if len(runtime_account) > 2 else ""
    ipo_tasks = runtime_account[3] if len(runtime_account) > 3 else []
    cfg_flags = dict(runtime_account[4] if len(runtime_account) > 4 and runtime_account[4] else {})
    emu_index = runtime_account[5] if len(runtime_account) > 5 else 0
    cfg_flags.update(overrides)
    return (username, password, real_name, ipo_tasks, cfg_flags, emu_index)


def _run_task_coupon_collect(runtime_account, phase_callback=None):
    coupon_runtime_account = _with_collect_overrides(
        runtime_account,
        {
            "fetch_coupon": True,
            "get_position": False,
            "fetch_ipo": False,
            "subscribe_ipo": False,
            "cancel_ipo": [],
        },
    )
    _collect_single_runtime_account(coupon_runtime_account, phase_callback=phase_callback)
    return {
        "account": runtime_account[0],
        "task_type": "coupon_collect",
    }


def _run_task_ipo(runtime_account, task_type: str, phase_callback=None):
    username, password = runtime_account[0], runtime_account[1]
    real_name = runtime_account[2] if len(runtime_account) > 2 else ""
    ipo_tasks = runtime_account[3] if len(runtime_account) > 3 else []
    cfg_flags = runtime_account[4] if len(runtime_account) > 4 else {}
    emu_index = runtime_account[5] if len(runtime_account) > 5 else 0
    account_label = real_name or username

    if not ipo_tasks:
        raise RuntimeError(f"任务 {task_type} 未配置 IPO 股票")

    d = None
    mumu = None
    try:
        if MUMU_PATH and not USE_HTTP_MODE:
            if emu_index is None:
                raise RuntimeError(f"账户 {username} 未绑定模拟器编号")
            d, mumu = connect_emu(emu_index, [account_label])
        else:
            serials = parse_serials()
            from .config import DEVICE_SERIAL
            serial_index = int(emu_index or 0)
            target_device = serials[serial_index % len(serials)] if serials else DEVICE_SERIAL
            d = connect_direct(target_device)

        from .device import start_app

        app_ready = start_app(d)
        if not app_ready:
            raise RuntimeError("app installed just now, task stopped for safety")

        _emit_task_phase(phase_callback, "task_login_started", "running", {"account": username})
        login(d, username, password)
        setup_watchers(d)
        _emit_task_phase(phase_callback, "task_login_completed", "success", {"account": username})

        _emit_task_phase(
            phase_callback,
            "task_collect_started",
            "running",
            {
                "account": username,
                "task_type": task_type,
                "ipo_task_count": len(ipo_tasks),
            },
        )

        if task_type == "ipo_cancel":
            target_codes = [str(item[0]).strip() for item in ipo_tasks if str(item[0]).strip()]
            raw_result = cancel_ipo_orders(d, target_codes)
            post_check_orders = []
            post_check_error = ""
            try:
                post_check_orders = fetch_ipo_orders(d, include_skipped=True)
                result, reconcile_summary = _reconcile_ipo_cancel_results(
                    target_codes,
                    raw_result,
                    post_check_orders,
                    post_check_available=True,
                )
                logger.info(
                    "[IPO撤销复核] 撤销记录复核完成：完成=%d，真实撤销=%d，无需撤销=%d，记录确认=%d，未确认=%d",
                    reconcile_summary["success_count"],
                    reconcile_summary["cancelled_count"],
                    reconcile_summary["noop_count"],
                    reconcile_summary["confirmed_count"],
                    reconcile_summary["failed_count"],
                )
            except Exception as exc:
                post_check_error = str(exc)
                result, reconcile_summary = _reconcile_ipo_cancel_results(
                    target_codes,
                    raw_result,
                    [],
                    post_check_available=False,
                )
                logger.warning("[IPO撤销复核] 撤销后读取认购记录失败: %s", exc)
            _emit_task_phase(
                phase_callback,
                "task_collect_completed",
                "success" if reconcile_summary["failed_count"] == 0 else "warning",
                {
                    "account": username,
                    "task_type": task_type,
                    "cancelled_count": reconcile_summary["cancelled_count"],
                    "noop_count": reconcile_summary["noop_count"],
                    "failed_count": reconcile_summary["failed_count"],
                    "confirmed_count": reconcile_summary["confirmed_count"],
                },
            )
            return {
                "account": username,
                "task_type": task_type,
                "cancelled_codes": target_codes,
                "result": result,
                "raw_result": raw_result,
                "post_check_orders": post_check_orders,
                "post_check_error": post_check_error,
                "success_count": reconcile_summary["success_count"],
                "cancelled_count": reconcile_summary["cancelled_count"],
                "noop_count": reconcile_summary["noop_count"],
                "failed_count": reconcile_summary["failed_count"],
                "confirmed_count": reconcile_summary["confirmed_count"],
                "overall_success": reconcile_summary["failed_count"] == 0,
            }

        if task_type == "ipo_cancel_preview":
            target_codes = [str(item[0]).strip() for item in ipo_tasks if str(item[0]).strip()]
            preview = preview_ipo_cancellation(d, target_codes)
            _emit_task_phase(
                phase_callback,
                "task_collect_completed",
                "success",
                {"account": username, "task_type": task_type, "result_count": len(preview.get("results") or [])},
            )
            return {
                "account": username,
                "task_type": task_type,
                "cancelled_codes": target_codes,
                "preview": preview,
                "submitted": False,
            }

        if task_type == "ipo_subscribe":
            navigate_to_position(d)
            position_data = get_data(d)
            cash_text = position_data.get("可用现金") or position_data.get("总现金结余") or "0"
            try:
                cash = float(str(cash_text).replace(",", "").replace("$", "").strip() or "0")
            except Exception:
                cash = 0.0

            results = []
            effective_cash = cash
            for stock_code, target_qty in ipo_tasks:
                outcome = subscribe_ipo(d, stock_code, effective_cash, target_qty)
                results.append(
                    {
                        "stock_code": stock_code,
                        "target_qty": target_qty,
                        "result": outcome,
                    }
                )
            post_check_orders = []
            post_check_error = ""
            try:
                post_check_orders = fetch_ipo_orders(d, include_skipped=True)
                reconcile_summary = _reconcile_ipo_subscribe_results(results, post_check_orders)
                logger.info(
                    "[IPO复核] 批量申购记录复核完成：成功=%d，记录确认=%d，未确认=%d",
                    reconcile_summary["success_count"],
                    reconcile_summary["confirmed_count"],
                    reconcile_summary["failed_count"],
                )
            except Exception as exc:
                post_check_error = str(exc)
                reconcile_summary = _reconcile_ipo_subscribe_results(results, [])
                logger.warning("[IPO复核] 批量申购后读取认购记录失败: %s", exc)
            _emit_task_phase(
                phase_callback,
                "task_collect_completed",
                "success" if reconcile_summary["failed_count"] == 0 else "warning",
                {
                    "account": username,
                    "task_type": task_type,
                    "result_count": len(results),
                    "success_count": reconcile_summary["success_count"],
                    "failed_count": reconcile_summary["failed_count"],
                    "confirmed_count": reconcile_summary["confirmed_count"],
                },
            )
            return {
                "account": username,
                "task_type": task_type,
                "cash": cash,
                "results": results,
                "post_check_orders": post_check_orders,
                "post_check_error": post_check_error,
                "success_count": reconcile_summary["success_count"],
                "failed_count": reconcile_summary["failed_count"],
                "confirmed_count": reconcile_summary["confirmed_count"],
                "overall_success": reconcile_summary["failed_count"] == 0,
            }

        if task_type == "ipo_preview":
            navigate_to_position(d)
            position_data = get_data(d)
            cash_text = position_data.get("可用现金") or position_data.get("总现金结余") or "0"
            try:
                cash = float(str(cash_text).replace(",", "").replace("$", "").strip() or "0")
            except Exception:
                cash = 0.0

            results = []
            for stock_code, target_qty in ipo_tasks:
                preview = preview_ipo_subscription(d, stock_code, cash, target_qty)
                results.append(
                    {
                        "stock_code": stock_code,
                        "target_qty": target_qty,
                        "preview": preview,
                    }
                )
            _emit_task_phase(
                phase_callback,
                "task_collect_completed",
                "success",
                {"account": username, "task_type": task_type, "result_count": len(results)},
            )
            return {
                "account": username,
                "task_type": task_type,
                "cash": cash,
                "results": results,
                "submitted": False,
            }

        if task_type == "ipo_test_chain":
            target_codes = [str(item[0]).strip() for item in ipo_tasks if str(item[0]).strip()]
            navigate_to_position(d)
            position_data = get_data(d)
            cash_text = position_data.get("可用现金") or position_data.get("总现金结余") or "0"
            try:
                cash = float(str(cash_text).replace(",", "").replace("$", "").strip() or "0")
            except Exception:
                cash = 0.0

            cancel_before = preview_ipo_cancellation(d, target_codes)

            subscribe_preview_results = []
            projected_orders = list(cancel_before.get("orders") or [])
            for stock_code, target_qty in ipo_tasks:
                preview = preview_ipo_subscription(d, stock_code, cash, target_qty)
                subscribe_preview_results.append(
                    {
                        "stock_code": stock_code,
                        "target_qty": target_qty,
                        "preview": preview,
                    }
                )
                if preview.get("ok") and int(preview.get("calculated_qty") or 0) > 0:
                    projected_orders.append(
                        {
                            "代码": stock_code,
                            "数量": str(preview.get("calculated_qty") or 0),
                            "总额": str(round(float(preview.get("price") or 0) * int(preview.get("calculated_qty") or 0), 2)),
                            "状态": "预演可申购",
                            "成功": False,
                            "来源": "链路预演",
                        }
                    )

            cancel_after_results = []
            for stock_code in target_codes:
                matches = [
                    order for order in projected_orders
                    if str(order.get("代码", "")).strip() == str(stock_code).strip()
                ]
                active_matches = [
                    order for order in matches
                    if not any(flag in str(order.get("状态", "")).strip() for flag in ["已取消", "取消", "撤回", "失败"])
                ]
                cancel_after_results.append(
                    {
                        "stock_code": stock_code,
                        "cancelable": bool(active_matches),
                        "projected_status": str(active_matches[0].get("状态", "未找到")) if active_matches else "未找到",
                        "projected_qty": str(active_matches[0].get("数量", "-")) if active_matches else "-",
                        "message": "链路预演：若执行真实申购，下一步可继续发起撤单。"
                        if active_matches
                        else "链路预演：若当前结果成立，下一步无可撤单记录。",
                    }
                )

            _emit_task_phase(
                phase_callback,
                "task_collect_completed",
                "success",
                {"account": username, "task_type": task_type, "result_count": len(subscribe_preview_results)},
            )
            return {
                "account": username,
                "task_type": task_type,
                "cash": cash,
                "submitted": False,
                "chain_preview": {
                    "cancel_before": cancel_before,
                    "subscribe_preview": subscribe_preview_results,
                    "cancel_after": {
                        "ok": all(item["cancelable"] for item in cancel_after_results) if cancel_after_results else False,
                        "submitted": False,
                        "results": cancel_after_results,
                    },
                },
            }

        raise RuntimeError(f"unsupported task type: {task_type}")
    finally:
        try:
            if d is not None:
                d.watcher.stop()
        except Exception:
            pass
        if mumu and not _should_keep_alive(cfg_flags):
            try:
                mumu.shutdown(emu_index)
            except Exception:
                pass


def _execute_task_by_type(task: dict, runtime_account, phase_callback=None):
    task_type = str(task.get("task_type") or "collect").strip() or "collect"
    if task_type == "collect":
        return _run_task_collect(runtime_account, phase_callback=phase_callback)
    if task_type == "coupon_collect":
        return _run_task_coupon_collect(runtime_account, phase_callback=phase_callback)
    if task_type in {"ipo_subscribe", "ipo_cancel", "ipo_preview", "ipo_cancel_preview", "ipo_test_chain"}:
        return _run_task_ipo(runtime_account, task_type, phase_callback=phase_callback)
    raise RuntimeError(f"unsupported task type: {task_type}")


def _with_task_params_runtime_overrides(task: dict, runtime_account):
    task_type = str(task.get("task_type") or "").strip()
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    if not params and isinstance(task.get("params_json"), str):
        try:
            parsed_params = json.loads(task.get("params_json") or "{}")
            params = parsed_params if isinstance(parsed_params, dict) else {}
        except json.JSONDecodeError:
            params = {}
    if task_type not in {"ipo_subscribe", "ipo_cancel", "ipo_preview", "ipo_cancel_preview", "ipo_test_chain"}:
        return runtime_account

    stock_code = str(params.get("stock_code") or "").strip()
    if not stock_code:
        return runtime_account

    target_qty = params.get("target_qty")
    if target_qty is None:
        target_qty = "max"
    ipo_tasks = [(stock_code, str(target_qty).strip() or "max")]
    runtime_list = list(runtime_account)
    while len(runtime_list) < 4:
        runtime_list.append(None)
    runtime_list[3] = ipo_tasks
    return tuple(runtime_list)


def collect_queued_tasks(limit: int = 20) -> int:
    """消费后台已创建的 queued 任务。"""
    _prepare_runtime_environment()
    queued_tasks = list_task_instances_by_status("queued", limit=limit)
    if not queued_tasks:
        return 0

    logger.info("[任务] 检测到 %d 个待执行任务，开始任务模式采集", len(queued_tasks))
    handled = 0
    for task in queued_tasks:
        task_id = task["id"]
        task_token = bind_log_context(task_id=task_id)
        account_token = None
        device_token = None
        try:
            def phase_callback(step_name, status, payload=None, error_message=""):
                append_task_step(
                    task_id,
                    step_name,
                    status,
                    payload=payload,
                    error_message=error_message,
                )
                note = error_message or ""
                if isinstance(payload, dict) and payload:
                    compact_payload = ", ".join(f"{key}={value}" for key, value in list(payload.items())[:4])
                    note = f"{note} | {compact_payload}".strip(" |")
                log_level = "error" if status == "failed" else "warning" if status == "warning" else "info"
                getattr(task_logger, log_level)(
                    "[阶段] %s -> %s%s",
                    step_name,
                    status,
                    f" | {note}" if note else "",
                    extra={"step": step_name},
                )

            append_task_step(
                task_id,
                "task_prepare",
                "running",
                payload={
                    "task_type": task.get("task_type"),
                    "account_id": task.get("account_id"),
                    "template_id": task.get("template_id"),
                },
            )
            runtime_account = get_runtime_account(task["account_id"], task.get("template_id"))
            if not runtime_account:
                append_task_step(task_id, "task_prepare", "failed", error_message="runtime account not found")
                mark_task_finished(task_id, "failed", error_message="runtime account not found")
                logger.warning(
                    "[task] task #%d skipped because runtime account was not found (account_id=%s, template_id=%s)",
                    task_id,
                    task.get("account_id"),
                    task.get("template_id"),
                )
                handled += 1
                continue
            append_task_step(task_id, "task_prepare_completed", "success", payload={"account_id": task.get("account_id")})
            runtime_account = _with_task_params_runtime_overrides(task, runtime_account)

            account_label = runtime_account[2] or runtime_account[0]
            account_token = bind_log_context(account=runtime_account[0])
            logger.info("[任务] 开始执行任务 #%d -> %s", task_id, account_label)
            assigned_device = acquire_device_for_task(
                task_id,
                preferred_device_id=task.get("device_id"),
                account_id=task.get("account_id"),
            )
            if not assigned_device:
                append_task_step(
                    task_id,
                    "task_requeued",
                    "warning",
                    payload={
                        "preferred_device_id": task.get("device_id"),
                        "account_id": task.get("account_id"),
                        "reason": "no available device",
                    },
                    error_message="no available device",
                )
                defer_task_instance(
                    task_id,
                    "no available device",
                    context_patch={
                        "preferred_device_id": task.get("device_id"),
                        "account_id": task.get("account_id"),
                    },
                )
                logger.warning(
                    "[task] task #%d kept queued because no device was available (preferred_device_id=%s, account_id=%s)",
                    task_id,
                    task.get("device_id"),
                    task.get("account_id"),
                )
                continue

            device_token = bind_log_context(device=assigned_device.get("id"))
            mark_task_assigned(task_id, assigned_device.get("id"))
            append_task_step(task_id, "task_assigned", "assigned", payload={"device_id": assigned_device.get("id")})
            append_task_step(
                task_id,
                "task_device_ready",
                "success",
                payload={"device_id": assigned_device.get("id"), "device_name": assigned_device.get("name")},
            )
            mark_task_running(task_id)
            append_task_step(task_id, "task_started", "running", payload={"account": runtime_account[0]})
            try:
                result = _execute_task_by_type(task, runtime_account, phase_callback=phase_callback)
                append_task_step(task_id, "task_report_started", "running", payload={"task_type": task.get("task_type")})
                mark_task_saving_result(task_id, result=result)
                append_task_step(task_id, "task_saving_result", "saving_result", payload=result)
                if _task_result_overall_success(result):
                    append_task_step(task_id, "task_report_completed", "success", payload={"task_type": task.get("task_type")})
                    append_task_step(task_id, "task_completed", "success", payload=result)
                    mark_task_finished(task_id, "success", result=result)
                else:
                    error_message = "任务结果未通过记录复核"
                    append_task_step(
                        task_id,
                        "task_report_completed",
                        "failed",
                        payload={"task_type": task.get("task_type")},
                        error_message=error_message,
                    )
                    append_task_step(task_id, "task_completed", "failed", payload=result, error_message=error_message)
                    mark_task_finished(task_id, "failed", error_message=error_message, result=result)
                handled += 1
            except Exception as e:
                error_message = str(e)
                should_auto_retry, retry_category, retry_count, retry_limit = _resolve_auto_retry_state(task, error_message)
                if should_auto_retry:
                    next_retry_count = retry_count + 1
                    append_task_step(
                        task_id,
                        "task_requeued",
                        "warning",
                        payload={
                            "account": runtime_account[0],
                            "reason": "auto_retry",
                            "retry_category": retry_category,
                            "retry_count": next_retry_count,
                            "retry_limit": retry_limit,
                        },
                        error_message=error_message,
                    )
                    requeue_task_instance(
                        task_id,
                        reason=error_message,
                        context_patch={
                            "auto_retry": {
                                "category": retry_category,
                                "count": next_retry_count,
                                "limit": retry_limit,
                                "last_error": error_message,
                                "last_requeued_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            }
                        },
                    )
                    logger.warning(
                        "[task] task #%d auto requeued after %s failure (%d/%d): %s",
                        task_id,
                        retry_category,
                        next_retry_count,
                        retry_limit,
                        error_message,
                    )
                    handled += 1
                    continue

                append_task_step(task_id, "task_completed", "failed", error_message=error_message)
                mark_task_finished(task_id, "failed", error_message=error_message, result={"account": runtime_account[0]})
                handled += 1
                logger.error("[任务] 任务 #%d 执行失败: %s", task_id, e, exc_info=True)
        finally:
            reset_log_context(device_token)
            reset_log_context(account_token)
            reset_log_context(task_token)


# ─── 全量采集编排 ────────────────────────────────────────
def collect():
    """采集所有账户：根据配置分配物理设备或模拟器。"""
    import os
    from .config import MUMU_PATH

    handled_tasks = collect_queued_tasks()
    if handled_tasks:
        logger.info("[任务] 已完成 %d 个 queued 任务，本轮不再执行全量采集", handled_tasks)
        return

    # 1. 环境变量自愈：如果配了 MuMu 路径，确保其下的 adb.exe 优先被系统识别
    if MUMU_PATH and os.path.exists(MUMU_PATH):
        if MUMU_PATH not in os.environ.get("PATH", ""):
            os.environ["PATH"] = MUMU_PATH + os.pathsep + os.environ.get("PATH", "")
            logger.debug("[环境] 已注入 MuMu ADB 路径到系统 PATH: %s", MUMU_PATH)

    # 2. 动态获取配置（若变量不存在给出友好报错）
    try:
        max_concurrent = int(os.getenv("MUMU_MAX_CONCURRENT", "1"))
    except (TypeError, ValueError) as e:
        logger.error("[采集] .env 配置项解析失败: %s", e)
        return

    accounts = parse_accounts()
    if not accounts:
        logger.warning("[collect] no runnable accounts found; check admin console data in config.db, or enable Excel import/fallback explicitly")
        return

    logger.info("[采集] 开始采集，有效账户数: %d，最大并发: %d",
                len(accounts), max_concurrent)

    if MUMU_PATH and not USE_HTTP_MODE:
        grouped = {}
        for account in accounts:
            emu_index = account[5] if len(account) > 5 else None
            if emu_index is None:
                continue
            grouped.setdefault(emu_index, []).append(account)
        batches = list(grouped.items())
    else:
        batches = [(idx, [account]) for idx, account in enumerate(accounts)]

    # 逻辑分流：根据模式决定并发池
    serials = parse_serials()
    pool_size = max_concurrent

    if USE_HTTP_MODE and serials:
        # HTTP 模式：并发由物理设备数与配置上限共同决定
        pool_size = min(len(serials), max_concurrent)
        logger.info("[采集] 启用 HTTP 远程集群: 设备数[%d], 并发[%d]", len(serials), pool_size)
    else:
        logger.info("[采集] 启用模拟器/单机模式，并发上限: %d", pool_size)

    logger.info("[采集] 共需 %d 台模拟器（%d 个批次），每轮最多并行 %d 台",
                len(batches), len(batches), pool_size)

    # ── 线程池调度：任意一台模拟器完成即立刻接入下一个 batch ──────
    sem = threading.Semaphore(pool_size)
    all_threads = []

    for batch_pos, (batch_key, batch) in enumerate(batches):
        emu_index = batch_key if (MUMU_PATH and not USE_HTTP_MODE) else batch_pos

        sem.acquire()
        logger.info("[采集] 启动模拟器 #%d，账户: %s",
                    emu_index, ", ".join((a[2] if len(a) > 2 and a[2] else a[0]) for a in batch))

        def _run(ei=emu_index, b=batch):
            try:
                collect_batch(ei, b)
            finally:
                sem.release()

        t = threading.Thread(
            target=_run,
            name="dev-{}/{}".format(emu_index, ",".join((a[2] if len(a) > 2 and a[2] else a[0]) for a in batch)),
            daemon=True,
        )
        all_threads.append(t)
        t.start()

    # 等待全部任务完成
    for t in all_threads:
        t.join()

    logger.info("[采集] 所有账户采集完成 [ok]")
