"""
设备连接模块 - 模拟器/设备连接和管理
"""

import sys
import time
import os
import uiautomator2 as u2

from .config import (
    DEVICE_SERIAL,
    MUMU_PATH,
    USE_HTTP_MODE,
    LOG_DIR,
    get_logger,
    PKG,
    APK_PATH,
)

EMU_BOOT_WAIT_SECONDS = float(os.getenv("EMU_BOOT_WAIT_SECONDS", "1.5"))
EMU_CONNECT_TIMEOUT_SECONDS = int(os.getenv("EMU_CONNECT_TIMEOUT_SECONDS", "20"))

logger = get_logger("device")


def connect_emu(emu_index: int, account_names: list = None):
    """创建/启动模拟器并连接，返回 (device, mumu实例)。"""
    from mumu import MuMu
    mumu = MuMu(MUMU_PATH)
    serial = mumu.setup(emu_index, account_names)
    
    alias = "{}/{}".format(emu_index, ",".join(account_names)) if account_names else str(emu_index)
    logger.info("[连接] 正在初始化模拟器 Agent: %s", alias)
    
    # Give MuMu a short boot grace period before agent probing.
    time.sleep(max(EMU_BOOT_WAIT_SECONDS, 0))
    
    last_err = ""
    attempt = 0
    deadline = time.time() + max(EMU_CONNECT_TIMEOUT_SECONDS, 5)
    while time.time() < deadline:
        attempt += 1
        try:
            if attempt > 1:
                logger.info("[连接] 第 %d 次尝试初始化 Agent... (错误: %s)", attempt, last_err)
            
            d = u2.connect(serial)
            # info 会触发一次实际的 RPC 调用，成功即代表 Agent 就绪
            info = d.info
            logger.info("[连接] 已就绪 | %s | %dx%d",
                        info["productName"], info["displayWidth"], info["displayHeight"])
            return d, mumu
        except Exception as e:
            # 捕获并清洗报错信息，只取核心原因
            last_err = str(e).split('\n')[0].strip()
            time.sleep(2)

    raise RuntimeError(f"模拟器 Agent 初始化超时 ({alias})，最后一次错误: {last_err}")


def auto_init_device(serial: str):
    """尝试通过 ADB 重新激活远程或本地设备环境。"""
    logger.warning("[自愈] 探测到设备环境失效，正在执行环境修复: %s", serial)
    try:
        import subprocess
        # 首先强制执行层面的 adb connect (针对远程域名非常有用)
        subprocess.run(["adb", "connect", serial], timeout=10, capture_output=True)
        
        # 然后执行 u2 初始化
        cmd = [sys.executable, "-m", "uiautomator2", "init", "--serial", serial]
        subprocess.run(cmd, timeout=40, capture_output=True)
        
        logger.info("[自愈] 初始化指令已送达，等待 8s 建立连接...")
        time.sleep(8)
    except Exception as e:
        logger.error("[自愈] 恢复操作异常: %s", e)


def connect_direct(serial: str = ""):
    """直连设备（支持远程，带自动隧道重连）。"""
    target = serial or DEVICE_SERIAL
    logger.info("[连接] 正在探测连接通路: %s", target)
    
    last_err = None
    # 给予最多 3 轮机会进行自愈探测
    for round_idx in range(1, 3):
        try:
            # 无论如何先点一下 adb connect，确保底层链路通畅
            import subprocess
            subprocess.run(["adb", "connect", target], timeout=5, capture_output=True)
            
            d = u2.connect(target)
            d.info # 尝试触发获取信息，确认 Agent 在线
            logger.info("[连接] 成功 [ok]")
            return d
        except Exception as e:
            last_err = e
            logger.warning("[连接] 第 %d 轮握手失败: %s", round_idx, e)
            if round_idx < 2:
                auto_init_device(target)
            
    raise RuntimeError(f"无法连接到设备 {target} (最后报错: {last_err})")


def start_app(d):
    """启动 App；若本次为新安装，则安装后直接返回，不再继续启动。"""
    installed_now = False

    # 检测是否已安装，未安装则自动安装
    try:
        d.app_info(PKG)
    except Exception:
        logger.info("[安装] App 未安装，正在安装 %s...", APK_PATH)
        if not os.path.exists(APK_PATH):
            raise FileNotFoundError(f"APK 文件不存在: {APK_PATH}")
        d.app_install(APK_PATH)
        installed_now = True
        logger.info("[安装] 安装完成 [ok]")

    if installed_now:
        logger.info("[安装] 本次为新安装，按要求结束后续流程")
        return False

    logger.info("[启动] 正在启动 App...")
    d.app_start(PKG, stop=True)
    time.sleep(3)
    return True
