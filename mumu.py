"""
MuMu 模拟器管理
===============
通过 MuMuManager.exe 命令行自动创建、配置、启动模拟器实例，
并返回 ADB 连接地址供 uiautomator2 使用。
"""

import json
import logging
import os
import re
import subprocess
import time

logger = logging.getLogger(__name__)

# 默认模拟器配置
DEFAULT_CONFIG = {
    "renderer_mode": "dx",
    "renderer_strategy": "perf",
    "force_discrete_graphics": "true",
    "screen_brightness": "50",
    "max_frame_rate": "60",
    "dynamic_adjust_frame_rate": "false",
    "dynamic_low_frame_rate_limit": "15",
    "show_frame_rate": "true",
    "vertical_sync": "false",
    "window_auto_rotate": "true",
    "window_save_rect": "true",
    "window_size_fixed": "false",
    "system_disk_readonly": "true",
    "system_volume_close": "true",
    "app_keptlive": "false",
    "root_permission": "false",
    "mini_disk": "false",
    "mouse_style": "true",
    "joystick_auto_connect": "true",
    "apk_asscciation": "true",
    "quit_confirm": "true",
    "phone_number": "",
    "net_bridge_open": "false",
    "net_bridge_ip_mode": "dhcp",
    "net_bridge_ip_addr": "",
    "net_bridge_gateway": "",
    "net_bridge_subnet_mask": "",
    "net_bridge_dns1": "",
    "net_bridge_dns2": "",
    "net_bridge_card": "",
    "performance_mode": "custom",
    "performance_cpu.custom": "2",
    "performance_mem.custom": "2.000000",
    "gpu_mode": "middle",
    "gpu_model.custom": "Adreno (TM) 640",
    "resolution_mode": "phone.0",
    "resolution_width.custom": "1080.000000",
    "resolution_height.custom": "1920.000000",
    "resolution_dpi.custom": "480.000000",
}


# 从 .env 读取配置
MAX_CONCURRENT = int(os.getenv("MUMU_MAX_CONCURRENT", "2"))


class MuMu:

    def __init__(self, mumu_path: str):
        self.path = mumu_path
        self.manager = os.path.join(mumu_path, "MuMuManager.exe")
        if not os.path.exists(self.manager):
            raise FileNotFoundError(f"MuMuManager.exe 不存在: {self.manager}")
        logger.info("[MuMu] 管理器: %s", self.manager)

    def _run(self, *args, timeout=60, quiet=False) -> str:
        """执行 MuMuManager 命令并返回 stdout。"""
        cmd = [self.manager] + [str(a) for a in args]
        if not quiet:
            logger.debug("[MuMu] > %s", " ".join(cmd))
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        out = r.stdout.strip()
        err = r.stderr.strip()
        if not quiet and out:
            display = out[:200] + ("..." if len(out) > 200 else "")
            logger.debug("[MuMu]   %s", display)
        if r.returncode != 0 and err and not quiet:
            logger.warning("[MuMu]   错误: %s", err[:200])
        return out

    def _parse_json(self, output: str) -> dict:
        """解析 MuMuManager 的 JSON 返回。"""
        try:
            return json.loads(output)
        except (json.JSONDecodeError, ValueError):
            return {}

    # ─── 实例管理 ──────────────────────────────────────────

    def create(self, index: int):
        """创建指定索引的模拟器实例，已存在则跳过。"""
        logger.info("[MuMu] 创建模拟器 #%d...", index)
        out = self._run("create", "-v", index, quiet=True)
        data = self._parse_json(out)
        key = str(index)
        info = data.get(key, {})
        if info.get("errcode") == 0:
            logger.info("[MuMu] 创建成功 ✓")
        elif info.get("errcode") == -206:
            logger.info("[MuMu] 模拟器 #%d 已存在，复用", index)
        else:
            raise RuntimeError(f"创建模拟器 #{index} 失败: {info.get('errmsg', out)}")

    def is_running(self, index: int = 0) -> bool:
        """通过 control player_state 检查模拟器状态。"""
        try:
            out = self._run("control", "-v", index, "player_state", quiet=True)
            data = self._parse_json(out)
            # errcode=0 且有 state 字段表示正在运行
            if data.get("errcode") == 0:
                state = data.get("state", data.get("result", ""))
                # state 含 "running" 或数值 > 0 表示运行中
                if isinstance(state, str) and "running" in state.lower():
                    return True
                if isinstance(state, int) and state > 0:
                    return True
            return False
        except Exception:
            return False

    # ─── 配置 ─────────────────────────────────────────────

    def get_config(self, index: int) -> dict:
        """读取模拟器当前全部配置。"""
        out = self._run("setting", "-v", index, "-aw", quiet=True)
        return self._parse_json(out)

    def configure(self, index: int = 0, config: dict = None):
        """比对当前配置，只写入差异项。"""
        config = config or DEFAULT_CONFIG
        current = self.get_config(index)

        # 找出需要修改的项
        diff = {}
        for key, value in config.items():
            if str(current.get(key, "")) != str(value):
                diff[key] = value

        if not diff:
            logger.info("[MuMu] 配置无变化，跳过")
            return

        errors = 0
        logger.info("[MuMu] 写入 %d 项配置（共 %d 项，%d 项无需修改）...",
                    len(diff), len(config), len(config) - len(diff))
        for key, value in diff.items():
            out = self._run("setting", "-v", index, "-k", key, "-val", value, quiet=True)
            data = self._parse_json(out)
            if "errcode" in data and data["errcode"] != 0:
                errors += 1
                logger.warning("[MuMu] ✗ 配置失败: %s = %s  →  %s",
                               key, value, data.get("errmsg", ""))
        if errors:
            logger.warning("[MuMu] 配置完成（%d 项失败）", errors)
        else:
            logger.info("[MuMu] 配置完成 ✓")

    # ─── 启动 / 关闭 ──────────────────────────────────────

    def launch(self, index: int = 0, adb_timeout: int = 120):
        """启动模拟器，通过 MuMuManager ADB 代理轮询直到就绪。"""
        if self.is_running(index):
            logger.info("[MuMu] 模拟器 #%d 已在运行，跳过启动", index)
            return
        logger.info("[MuMu] 启动模拟器 #%d...", index)
        self._run("control", "-v", index, "launch")
        self.wait_for_adb(index, timeout=adb_timeout)
        logger.info("[MuMu] 模拟器已就绪 ✓")

    def rename(self, index: int, name: str):
        """重命名模拟器实例。"""
        self._run("rename", "-v", index, "-n", name, quiet=True)

    def shutdown(self, index: int = 0):
        logger.info("[MuMu] 关闭模拟器 #%d...", index)
        self._run("control", "-v", index, "shutdown")

    # ─── MuMuManager ADB 代理 ───────────────────────────────────────

    def adb_exec(self, index: int, command: str, timeout: int = 30) -> str:
        """
        通过 MuMuManager 代理执行 ADB 命令。
        等价于: MuMuManager.exe adb -v <index> -c "<command>"
        """
        return self._run("adb", "-v", index, "-c", command,
                         timeout=timeout, quiet=True)

    def wait_for_adb(self, index: int, timeout: int = 120) -> bool:
        """
        轮询 MuMuManager ADB 代理直到设备就绪。
        """
        start = time.time()
        deadline = start + timeout
        while time.time() < deadline:
            try:
                # 轮询获取 get-state，如果是就绪（device），就不再报错
                out = self.adb_exec(index, "get-state", timeout=5)
                if "device" in out.lower():
                    elapsed = int(time.time() - start)
                    logger.info("[MuMu] 模拟器已就绪 ✓（耗时 %ds）", elapsed)
                    return True
            except Exception:
                pass
            time.sleep(3)
        logger.warning("[MuMu] 等待模拟器就绪超时（%ds）", timeout)
        return False

    # ─── ADB 连接 ─────────────────────────────────────────

    def get_adb_serial(self, index: int = 0) -> str:
        """获取模拟器 ADB 地址（127.0.0.1:端口）。"""
        output = self._run("adb", "-v", index)
        # 尝试从 JSON 或文本中解析端口号
        data = self._parse_json(output)
        port_str = str(data.get("adb_port", data.get("result", "")))
        match = re.search(r"(\d{4,5})", port_str or output)
        if match:
            port = match.group(1)
            serial = f"127.0.0.1:{port}"
        else:
            # 回退：MuMu 12 默认端口 = 16384 + index * 32
            port = 16384 + index * 32
            serial = f"127.0.0.1:{port}"
        logger.debug("[MuMu] ADB 地址: %s", serial)
        return serial

    # ─── 一键设置 ──────────────────────────────────────────

    def setup(self, index: int, account_names: list = None) -> str:
        """
        完整流程：创建 → 配置 → 重命名 → 启动 → 返回 ADB 地址。
        """
        if account_names:
            self.rename(index, ",".join(account_names))

        if self.is_running(index):
            logger.info("[MuMu] 模拟器 #%d 已在运行", index)
        else:
            self.create(index)
            self.configure(index)
            self.launch(index)

        return self.get_adb_serial(index)

