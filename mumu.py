"""
MuMu simulator manager.

Handles create/configure/launch and returns an ADB serial for uiautomator2.
"""

import json
import logging
import os
import re
import subprocess
import time

logger = logging.getLogger(__name__)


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


MAX_CONCURRENT = int(os.getenv("MUMU_MAX_CONCURRENT", "2"))


class MuMu:
    def __init__(self, mumu_path: str):
        self.path = mumu_path
        self.manager = os.path.join(mumu_path, "MuMuManager.exe")
        if not os.path.exists(self.manager):
            raise FileNotFoundError(f"MuMuManager.exe not found: {self.manager}")
        logger.info("[MuMu] manager: %s", self.manager)

    def _run(self, *args, timeout=60, quiet=False) -> str:
        cmd = [self.manager] + [str(a) for a in args]
        if not quiet:
            logger.debug("[MuMu] > %s", " ".join(cmd))
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        out = completed.stdout.strip()
        err = completed.stderr.strip()
        if not quiet and out:
            display = out[:200] + ("..." if len(out) > 200 else "")
            logger.debug("[MuMu]   %s", display)
        if completed.returncode != 0 and err and not quiet:
            logger.warning("[MuMu] error: %s", err[:200])
        return out

    def _adb_binary(self) -> str:
        candidate = os.path.join(self.path, "adb.exe")
        return candidate if os.path.exists(candidate) else "adb"

    def _parse_json(self, output: str) -> dict:
        try:
            return json.loads(output)
        except (json.JSONDecodeError, ValueError):
            return {}

    def create(self, index: int):
        logger.info("[MuMu] create emulator #%d...", index)
        out = self._run("create", "-v", index, quiet=True)
        data = self._parse_json(out)
        info = data.get(str(index), {})
        if info.get("errcode") == 0:
            logger.info("[MuMu] created ok")
            return
        if info.get("errcode") == -206:
            logger.info("[MuMu] emulator #%d already exists, reuse", index)
            return
        raise RuntimeError(f"failed to create MuMu #{index}: {info.get('errmsg', out)}")

    def is_running(self, index: int = 0) -> bool:
        try:
            out = self._run("control", "-v", index, "player_state", quiet=True)
            data = self._parse_json(out)
            if data.get("errcode") == 0:
                state = data.get("state", data.get("result", ""))
                if isinstance(state, str) and "running" in state.lower():
                    return True
                if isinstance(state, int) and state > 0:
                    return True
        except Exception:
            return False
        return False

    def get_config(self, index: int) -> dict:
        out = self._run("setting", "-v", index, "-aw", quiet=True)
        return self._parse_json(out)

    def configure(self, index: int = 0, config: dict = None):
        config = config or DEFAULT_CONFIG
        current = self.get_config(index)
        diff = {}
        for key, value in config.items():
            if str(current.get(key, "")) != str(value):
                diff[key] = value

        if not diff:
            logger.info("[MuMu] config unchanged, skip")
            return

        errors = 0
        logger.info(
            "[MuMu] writing %d config item(s) (%d total, %d unchanged)...",
            len(diff),
            len(config),
            len(config) - len(diff),
        )
        for key, value in diff.items():
            out = self._run("setting", "-v", index, "-k", key, "-val", value, quiet=True)
            data = self._parse_json(out)
            if "errcode" in data and data["errcode"] != 0:
                errors += 1
                logger.warning("[MuMu] config failed: %s=%s -> %s", key, value, data.get("errmsg", ""))
        if errors:
            logger.warning("[MuMu] config finished with %d failure(s)", errors)
        else:
            logger.info("[MuMu] config applied")

    def launch(self, index: int = 0, adb_timeout: int = 120):
        if self.is_running(index):
            logger.info("[MuMu] emulator #%d already running, skip launch", index)
            return
        logger.info("[MuMu] launch emulator #%d...", index)
        self._run("control", "-v", index, "launch")
        if not self.wait_for_adb(index, timeout=adb_timeout):
            raise TimeoutError(f"MuMu #{index} adb not ready within {adb_timeout}s")
        logger.info("[MuMu] emulator ready")

    def rename(self, index: int, name: str):
        self._run("rename", "-v", index, "-n", name, quiet=True)

    def shutdown(self, index: int = 0):
        logger.info("[MuMu] shutdown emulator #%d...", index)
        self._run("control", "-v", index, "shutdown")

    def adb_exec(self, index: int, command: str, timeout: int = 30) -> str:
        return self._run("adb", "-v", index, "-c", command, timeout=timeout, quiet=True)

    def wait_for_adb(self, index: int, timeout: int = 120) -> bool:
        start = time.time()
        deadline = start + timeout
        serial = self.get_adb_serial(index)
        adb_exe = self._adb_binary()
        last_state = ""

        while time.time() < deadline:
            try:
                out = self.adb_exec(index, "get-state", timeout=5)
                if "device" in out.lower():
                    elapsed = int(time.time() - start)
                    logger.info("[MuMu] emulator ready via proxy (%ds)", elapsed)
                    return True
                if out.strip():
                    last_state = out.strip()
            except Exception as exc:
                last_state = str(exc).splitlines()[0].strip()
                logger.debug("[MuMu] ADB proxy get-state failed: %s", last_state)

            try:
                subprocess.run(
                    [adb_exe, "connect", serial],
                    timeout=5,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                probe = subprocess.run(
                    [adb_exe, "-s", serial, "get-state"],
                    timeout=5,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                direct_out = (probe.stdout or probe.stderr or "").strip()
                if "device" in direct_out.lower():
                    elapsed = int(time.time() - start)
                    logger.info("[MuMu] emulator ready via direct adb (%ds)", elapsed)
                    return True
                if direct_out:
                    last_state = direct_out
            except Exception as exc:
                last_state = str(exc).splitlines()[0].strip()
                logger.debug("[MuMu] direct adb get-state failed: %s", last_state)

            time.sleep(3)

        logger.warning("[MuMu] wait for adb timed out after %ss, last=%s", timeout, last_state or "unknown")
        return False

    def get_adb_serial(self, index: int = 0) -> str:
        output = self._run("adb", "-v", index)
        data = self._parse_json(output)
        port_str = str(data.get("adb_port", data.get("result", "")))
        match = re.search(r"(\d{4,5})", port_str or output)
        if match:
            port = match.group(1)
            serial = f"127.0.0.1:{port}"
        else:
            port = 16384 + index * 32
            serial = f"127.0.0.1:{port}"
        logger.debug("[MuMu] adb serial: %s", serial)
        return serial

    def setup(self, index: int, account_names: list = None) -> str:
        if account_names:
            self.rename(index, ",".join(account_names))

        if self.is_running(index):
            logger.info("[MuMu] emulator #%d already running", index)
        else:
            self.create(index)
            self.configure(index)
            self.launch(index)

        return self.get_adb_serial(index)
