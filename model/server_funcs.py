"""
服务模块 - 后台 Flask 数据服务
"""

from .config import get_logger

logger = get_logger("server")


def start_server():
    """在后台线程中启动 Flask 数据服务。"""
    from server import app, init_db, load_latest_from_db
    init_db()
    load_latest_from_db()
    app.run(host="0.0.0.0", port=5002, debug=False, use_reloader=False)
