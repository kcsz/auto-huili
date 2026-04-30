"""
配置模块 - 环境变量、配置解析、日志设置
"""

import logging
import os
import random
import sys
import threading
import time
from contextvars import ContextVar
from datetime import datetime
from logging.handlers import RotatingFileHandler

from dotenv import load_dotenv

from config_store import fetch_runtime_accounts

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

load_dotenv(override=True)  # override=True 让 .env 覆盖系统环境变量

# ─── 环境变量配置 ─────────────────────────────────────────────
DEVICE_SERIAL = os.getenv("DEVICE_SERIAL", "")
APP_PACKAGE   = os.getenv("APP_PACKAGE", "com.tdt.pmobile3.phk")
CODE_API_URL  = os.getenv("CODE_API_URL", "http://127.0.0.1:5000/api/code")
DATA_API_URL  = os.getenv("DATA_API_URL", "http://127.0.0.1:5002/api/data")
MUMU_PATH     = os.getenv("MUMU_PATH", "")
LOG_DIR = os.path.join(BASE_DIR, "log")

# ─── 拟人化配置 ───────────────────────────────────────────
DELAY_RANGE = os.getenv("RANDOM_DELAY_RANGE", "0,2").split(",")
DELAY_MIN = float(DELAY_RANGE[0]) if len(DELAY_RANGE) >= 1 else 0.0
DELAY_MAX = float(DELAY_RANGE[1]) if len(DELAY_RANGE) >= 2 else 2.0

# 是否开启纯 HTTP 远程连接模式（开启后将禁用本地模拟器启动逻辑，直接连接 DEVICE_SERIAL 列表）
USE_HTTP_MODE = os.getenv("USE_HTTP_MODE", "false").lower() == "true"
EXCEL_FALLBACK_ENABLED = os.getenv("ENABLE_EXCEL_FALLBACK", "false").lower() == "true"

# 调试配置
DEBUG_KEEP_ALIVE = os.getenv("DEBUG_KEEP_ALIVE", "false").lower() == "true"

# PKG 是 APP_PACKAGE 的别名，在多处使用
PKG = APP_PACKAGE

# APK 路径
APK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", f"{PKG}.apk")


def random_sleep():
    """根据配置执行拟人化随机休眠。"""
    if DELAY_MAX > 0:
        sec = random.uniform(DELAY_MIN, DELAY_MAX)
        if sec > 0:
            time.sleep(sec)


# ─── 日志配置 ─────────────────────────────────────────────
class ColorFormatter(logging.Formatter):
    """自定义日志格式化器，为控制台输出添加颜色。"""
    # ANSI 颜色码
    GREY = "\x1b[38;20m"
    CYAN = "\x1b[36;20m"
    YELLOW = "\x1b[33;20m"
    RED = "\x1b[31;20m"
    BOLD_RED = "\x1b[31;1m"
    RESET = "\x1b[0m"
    
    FORMAT = "%(asctime)s [%(threadName)s] %(levelname)s %(message)s"

    LEVEL_COLORS = {
        logging.DEBUG: GREY,
        logging.INFO: CYAN,
        logging.WARNING: YELLOW,
        logging.ERROR: RED,
        logging.CRITICAL: BOLD_RED
    }

    def format(self, record):
        fmt = getattr(self, "_style", None)._fmt if getattr(self, "_style", None) else self.FORMAT
        log_fmt = self.LEVEL_COLORS.get(record.levelno) + fmt + self.RESET
        formatter = logging.Formatter(log_fmt, datefmt=self.datefmt or "%Y-%m-%d %H:%M:%S")
        return formatter.format(record)


LOG_CONTEXT: ContextVar[dict] = ContextVar("auto_huili_log_context", default={})
DEFAULT_LOG_FIELDS = {
    "log_category": "general",
    "task_id": "-",
    "account": "-",
    "device": "-",
    "step": "-",
}
FILE_FORMAT = (
    "%(asctime)s [%(threadName)s] %(levelname)s [%(log_category)s] %(message)s"
    " | task=%(task_id)s account=%(account)s device=%(device)s step=%(step)s"
)
CONSOLE_FORMAT = "%(asctime)s [%(threadName)s] %(levelname)s [%(log_category)s] %(message)s%(context_suffix)s"


class ContextLoggerAdapter(logging.LoggerAdapter):
    """Merge adapter extras with per-call extras so category/context do not get overwritten."""

    def process(self, msg, kwargs):
        merged_extra = dict(self.extra or {})
        if isinstance(kwargs.get("extra"), dict):
            merged_extra.update(kwargs["extra"])
        kwargs["extra"] = merged_extra
        return msg, kwargs


class LogContextFilter(logging.Filter):
    """Populate every record with stable filterable fields."""

    def filter(self, record):
        context = dict(LOG_CONTEXT.get({}) or {})
        log_context = getattr(record, "log_context", None)
        if isinstance(log_context, dict):
            context.update(log_context)

        for field_name, default_value in DEFAULT_LOG_FIELDS.items():
            context_value = context.get(field_name)
            record_value = getattr(record, field_name, None)
            final_value = record_value if record_value not in (None, "") else context_value
            if final_value in (None, ""):
                final_value = default_value
            setattr(record, field_name, str(final_value))

        context_items = []
        if record.task_id != "-":
            context_items.append(f"task={record.task_id}")
        if record.account != "-":
            context_items.append(f"account={record.account}")
        if record.device != "-":
            context_items.append(f"device={record.device}")
        if record.step != "-":
            context_items.append(f"step={record.step}")
        record.context_suffix = f" | {' '.join(context_items)}" if context_items else ""
        return True


class CategoryFilter(logging.Filter):
    """Route records into dedicated category log files."""

    def __init__(self, *categories: str):
        super().__init__()
        self.categories = {str(item).strip().lower() for item in categories if str(item).strip()}

    def filter(self, record):
        if not self.categories:
            return True
        return str(getattr(record, "log_category", "")).strip().lower() in self.categories


def bind_log_context(**kwargs):
    current = dict(LOG_CONTEXT.get({}) or {})
    normalized = {key: value for key, value in kwargs.items() if value not in (None, "")}
    current.update(normalized)
    return LOG_CONTEXT.set(current)


def reset_log_context(token):
    if token is not None:
        LOG_CONTEXT.reset(token)


def clear_log_context():
    LOG_CONTEXT.set({})


def get_logger(category: str = "general", **extra):
    payload = {"log_category": category}
    payload.update({key: value for key, value in extra.items() if value not in (None, "")})
    return ContextLoggerAdapter(logging.getLogger("auto_huili"), payload)


def _build_file_handler(filename: str, level: int, *categories: str):
    handler = RotatingFileHandler(
        os.path.join(LOG_DIR, filename),
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(FILE_FORMAT, datefmt="%Y-%m-%d %H:%M:%S"))
    handler.addFilter(LogContextFilter())
    if categories:
        handler.addFilter(CategoryFilter(*categories))
    return handler


def setup_logging():
    """配置全局日志，控制台带颜色，文件不带颜色。"""
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    # 清除旧的 Handler (防止重复)
    if root.hasHandlers():
        root.handlers.clear()

    # 确保目录存在
    os.makedirs(LOG_DIR, exist_ok=True)

    context_filter = LogContextFilter()

    # 控制台 Handler (彩色)
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(ColorFormatter(CONSOLE_FORMAT, datefmt="%Y-%m-%d %H:%M:%S"))
    console.addFilter(context_filter)

    root.addHandler(console)
    root.addHandler(_build_file_handler("run.log", logging.DEBUG))
    root.addHandler(_build_file_handler("task.log", logging.INFO, "task", "worker", "collector"))
    root.addHandler(_build_file_handler("ipo.log", logging.INFO, "ipo"))
    root.addHandler(_build_file_handler("server.log", logging.INFO, "server"))
    root.addHandler(_build_file_handler("device.log", logging.INFO, "device", "login", "position", "watcher", "coupon"))
    root.addHandler(_build_file_handler("error.log", logging.WARNING))

    # 屏蔽第三方库干扰
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


logger = get_logger("config")
# 全局登录锁：确保并发时，全系统同一时间只有一个设备在执行输入和 2FA 敏感操作
global_login_lock = threading.Lock()


# ─── 配置解析函数 ─────────────────────────────────────────
def parse_accounts() -> list:
    """
    从 user.xlsx 读取账号密码/模拟器编号，从 accounts.xlsx 读取认购任务。
    返回 [(u, p, real_name, [(stock,qty),...], cfg_flags, emu_index), ...]
    """
    try:
        db_results = fetch_runtime_accounts()
        if db_results:
            logger.info("[配置] 已从数据库读取 %d 个有效账户任务", len(db_results))
            return db_results
        logger.info("[配置] 数据库中暂无有效账户任务，回退为 Excel 配置")
    except Exception as e:
        logger.warning("[配置] 读取数据库配置失败，回退为 Excel: %s", e)

    from openpyxl import load_workbook, Workbook
    base = os.path.dirname(os.path.abspath(__file__))
    # 回到项目根目录
    base = os.path.dirname(base)
    cred_path = os.path.join(base, "user.xlsx")
    task_path = os.path.join(base, "accounts.xlsx")

    # --- 1. 自动创建模板 ---
    if not os.path.exists(cred_path):
        wb = Workbook(); ws = wb.active
        ws.append(["账户", "密码", "模拟器编号"])
        wb.save(cred_path); wb.close()
        logger.warning("[配置] 已自动创建 user.xlsx 模板，请填写账号密码和模拟器编号后重新运行")
        return []
    if not os.path.exists(task_path):
        ws.append(["备注", "姓名", "账户", "查仓底", "查新股", "申购", "取消申购", "申购1", "数量1", "申购2", "数量2"])
        wb.save(task_path); wb.close()
        logger.warning("[配置] 已自动创建 accounts.xlsx 模板，请填写后重新运行")
        return []

    def cell_str(v):
        """将 Excel 单元格值安全转为字符串，处理数字、隐藏字符及不可见字符。"""
        s = str(v or "").strip()
        if s.endswith(".0"): s = s[:-2]
        # 1. 清理 Excel 内部转义的回车/换行
        s = s.replace("_x000d_", "").replace("_x000a_", "").replace("\r", "").replace("\n", "")
        # 2. 清理不可见字符：零宽空格 (\u200b)、零宽断句符 (\ufeff)、Tab (\t) 等
        s = s.replace("\u200b", "").replace("\ufeff", "").replace("\t", "")
        return s.strip()

    try:
        # --- 2. 读取密码表 ---
        wb = load_workbook(cred_path, read_only=True, data_only=True)
        ws = wb.active
        cred_map = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or len(row) < 2: continue
            u = cell_str(row[0])
            p = cell_str(row[1])
            emu_raw = cell_str(row[2] if len(row) > 2 else "")
            emu_index = int(emu_raw) if emu_raw.isdigit() else None
            if u:
                cred_map[u] = {
                    "password": p,
                    "emu_index": emu_index,
                }
        wb.close()
        logger.info("[配置] user.xlsx 读取完成，共 %d 个账户: %s", len(cred_map), list(cred_map.keys()))

        # --- 3. 读取任务表 ---
        # 第一步：需要写权限打开，检查表头并原地升级
        wb = load_workbook(task_path)
        ws = wb.active
        headers = list(next(ws.iter_rows(min_row=1, max_row=1, values_only=True)))
        
        # 兼容性升级：补齐账户级流程开关列
        expected_headers = ["备注", "姓名", "账户", "查优惠券", "查仓底", "查新股", "申购", "取消申购"]
        upgraded = False
        for idx, header in enumerate(expected_headers, start=1):
            current = str(headers[idx - 1]).strip() if len(headers) >= idx and headers[idx - 1] is not None else ""
            if current == header:
                continue
            logger.info("[配置] 检测到旧版 accounts.xlsx，正在自动升级加入「%s」列...", header)
            ws.insert_cols(idx)
            ws.cell(row=1, column=idx, value=header)
            headers.insert(idx - 1, header)
            upgraded = True
        if upgraded:
            wb.save(task_path)
            logger.info("[配置] accounts.xlsx 已成功自动升级！")
            
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        wb.close()
        results = []
        for row in rows:
            if len(row) < 3: continue
            real_name = cell_str(row[1] if len(row) > 1 else "")
            u = cell_str(row[2])  # 第3列=账户
            if not u: continue
            cred = cred_map.get(u) or {}
            p = cred.get("password", "")
            emu_index = cred.get("emu_index")
            if not p:
                logger.warning("[配置] 账户 [%s] 在 user.xlsx 中未找到密码（可用: %s），跳过", u, list(cred_map.keys()))
                continue
            if MUMU_PATH and not USE_HTTP_MODE and emu_index is None:
                logger.info("[配置] 账户 [%s] 未在 user.xlsx 指定模拟器编号，跳过", u)
                continue
            
            # 读取账户级流程开关 (第4,5,6,7列)
            def parse_flag(val):
                s = cell_str(val).lower()
                if s in ["1", "true"]: return True
                if s in ["0", "false"]: return False
                return None # 留空代表跟全局
                
            def parse_cancel(val):
                s = cell_str(val).replace("，", ",").lower()
                if not s or s in ["0", "false"]: return None
                return [x.strip() for x in s.split(",") if x.strip()]
            
            cfg_flags = {
                "fetch_coupon": parse_flag(row[3] if len(row) > 3 else None),
                "get_position":  parse_flag(row[4] if len(row) > 4 else None),
                "fetch_ipo":     parse_flag(row[5] if len(row) > 5 else None),
                "subscribe_ipo": parse_flag(row[6] if len(row) > 6 else None),
                "cancel_ipo":    parse_cancel(row[7] if len(row) > 7 else None),
            }

            # ── 先解析申购任务（第9列起），任务列表影响后面的跳过判断 ──
            tasks = []
            col = 8
            while col + 1 < len(row):
                stock = str(row[col] or "").strip()
                if not stock:
                    break
                qty = str(row[col + 1] or "").strip().lower()
                if qty:
                    tasks.append((stock, qty))
                col += 2

            # ── 判断是否跳过：所有流程均已禁用则跳过 ──
            def _resolves_off(flag_key, env_var):
                v = cfg_flags.get(flag_key)
                if v is True:  return False
                if v is False: return True
                return os.getenv(env_var, "false").lower() not in ["1", "true"]

            _cancel_global = os.getenv("ENABLE_CANCEL_IPO", "").strip()
            _cancel_globally_on = bool(_cancel_global and _cancel_global.lower() not in ["0", "false"])

            # subscribe_ipo "有效开启" = 开关为 on 且有实际股票任务
            # 如果开关开启但没填任何股票代码，视为无效（不启动模拟器）
            subscribe_effectively_off = _resolves_off("subscribe_ipo", "ENABLE_SUBSCRIBE_IPO") or (not tasks)

            if (_resolves_off("fetch_coupon", "ENABLE_FETCH_COUPON") and
                    _resolves_off("get_position", "ENABLE_GET_POSITION") and
                    _resolves_off("fetch_ipo", "ENABLE_FETCH_IPO") and
                    subscribe_effectively_off and
                    cfg_flags.get("cancel_ipo") is None and not _cancel_globally_on):
                logger.info("[配置] 账户 [%s] 所有流程均已禁用或无有效任务，跳过", u)
                continue

            results.append((u, p, real_name, tasks, cfg_flags, emu_index))
        logger.info("[配置] accounts.xlsx 解析完成，共 %d 个有效任务", len(results))
        return results
    except Exception as e:
        logger.error("[配置] 解析 Excel 失败: %s", e)
        return []


_parse_accounts_excel_fallback = parse_accounts


def parse_accounts() -> list:
    """
    DB-first account loader.
    Excel is treated as an import/fallback source only when ENABLE_EXCEL_FALLBACK=true.
    """
    try:
      db_results = fetch_runtime_accounts()
      if db_results:
          logger.info("[config] loaded %d runnable account task(s) from config.db", len(db_results))
          return db_results
      if not EXCEL_FALLBACK_ENABLED:
          logger.info("[config] no runnable accounts in config.db; manage accounts/templates/tasks in http://127.0.0.1:5004/admin")
          logger.info("[config] Excel fallback disabled; set ENABLE_EXCEL_FALLBACK=true only for compatibility/import scenarios")
          return []
      logger.info("[config] no runnable accounts in config.db; falling back to Excel compatibility mode")
    except Exception as e:
      if not EXCEL_FALLBACK_ENABLED:
          logger.warning("[config] failed to read config.db; use /admin to repair config data, Excel fallback is disabled: %s", e)
          return []
      logger.warning("[config] failed to read config.db, falling back to Excel compatibility mode: %s", e)
    return _parse_accounts_excel_fallback()


def parse_serials() -> list:
    """解析 DEVICE_SERIAL，支持逗号分隔的多设备。"""
    raw = os.getenv("DEVICE_SERIAL", "")
    if not raw: return []
    return [s.strip() for s in raw.split(",") if s.strip()]
