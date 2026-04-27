"""
初始化脚本
==========
自动从 .env 读取 DEVICE_SERIAL，完成设备初始化和启动 UI 检查工具。

用法：
  python init.py          # 初始化设备 + 启动 weditor
  python init.py --init   # 只初始化设备
  python init.py --ui     # 只启动 weditor
"""

import logging
import os
import subprocess
import sys

from dotenv import load_dotenv

load_dotenv()

# init.py 独立运行，需自行配置 logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

DEVICE_SERIAL = os.getenv("DEVICE_SERIAL", "")

if not DEVICE_SERIAL:
    logger.error("[错误] .env 中 DEVICE_SERIAL 未配置，请先填写设备序列号")
    sys.exit(1)

logger.info("[配置] 目标设备: %s", DEVICE_SERIAL)


def init_device():
    """初始化 uiautomator2 设备 agent。"""
    logger.info("[初始化] 正在初始化设备 %s...", DEVICE_SERIAL)
    result = subprocess.run(
        [sys.executable, "-m", "uiautomator2", "init", "--serial", DEVICE_SERIAL],
        text=True,
    )
    if result.returncode == 0:
        logger.info("[初始化] 完成 ✓")
    else:
        logger.error("[初始化] 失败，请检查设备连接")
        sys.exit(1)


def start_weditor():
    """启动 uiautodev UI 检查工具（本地离线模式）。"""
    logger.info("[uiautodev] 正在启动本地服务...")
    logger.info("[uiautodev] 启动后请在浏览器打开: http://localhost:20242")
    logger.info("[uiautodev] 在页面输入框中填入设备序列号: %s", DEVICE_SERIAL)
    logger.info("[uiautodev] 按 Ctrl+C 退出")
    subprocess.run([sys.executable, "-m", "uiautodev", "server", "--offline"])


if __name__ == "__main__":
    args = sys.argv[1:]

    if "--init" in args:
        init_device()
    elif "--ui" in args:
        start_weditor()
    else:
        # 默认：先初始化，再启动 weditor
        init_device()
        start_weditor()
