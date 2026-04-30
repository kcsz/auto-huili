"""
数据上报模块 - 数据保存和上报
"""

import requests
from .config import DATA_API_URL, get_logger

logger = get_logger("server")


def save_data(data: dict):
    """保存采集到的数据：HTTP 接口优先 (更新网页缓存)，失败时直连数据库。"""
    # 1. 尝试通过 API 上报 (首选：能通知 Web 端更新内存缓存)
    api_success = False
    try:
        resp = requests.post(DATA_API_URL, json=data, timeout=5)
        resp.raise_for_status()
        logger.info("[上报] 数据已通过数据接口发送成功 [ok]")
        api_success = True
    except Exception as e:
        logger.warning("[上报] 接口上报失败 (Web 可能未启动): %s", e)

    # 2. 如果接口失败，直接写库 (保底)
    if not api_success:
        try:
            from server import save_to_db
            save_to_db(data)
            logger.info("[持久化] 数据已直接保存至本地数据库 [ok]")
        except Exception as e:
            logger.error("[持久化] 直接写库也失败了: %s", e)
