"""
弹窗处理模块 - Watcher 全局弹窗处理
"""

import time
from .config import get_logger, random_sleep
from .elements import ID_ACCEPT_BTN, ID_CONFIRM_BTN

logger = get_logger("watcher")


def setup_watchers(d):
    """注册全局 watcher，自动点击常见弹窗，带拟人化随机延迟。"""
    d.watcher.reset()

    def _click_if_exists(target_d, **kwargs):
        if target_d(**kwargs).exists(timeout=1):
            target_d(**kwargs).click()
            return True
        return False

    # 包含拟人化停顿的点击回调
    def watcher_handler(dev=None, txt=""):
        # 兼容处理：优先使用 u2 传入的 dev，兜底使用外部定义的 d
        target_d = dev if dev is not None else d
        logger.info("[Watcher] 发现弹窗「%s」，模拟人工思考后处理...", txt)

        # 针对"接受"、"确定"等关键阻断按钮，缩短拟人化等待时间，确保优先于主流程点击
        fast_keys = ["接受", "确定", "确认", "確定", "確認", "OK", "Agree", "Accept"]
        if any(f in txt for f in fast_keys):
            time.sleep(0.5)
        else:
            random_sleep()

        try:
            # 先按已知 resource-id 精确点击，避免同名按钮误点或漏点
            if txt in ["接受", "同意", "Agree", "AGREE", "Accept", "I Agree"]:
                if _click_if_exists(target_d, resourceId=ID_ACCEPT_BTN, text=txt):
                    return True
                if _click_if_exists(target_d, resourceId=ID_ACCEPT_BTN):
                    return True

            if txt in ["确定", "确认", "確定", "確認", "OK", "ok"]:
                if _click_if_exists(target_d, resourceId=ID_ACCEPT_BTN, text=txt):
                    return True
                if _click_if_exists(target_d, resourceId=ID_CONFIRM_BTN, text=txt):
                    return True
                if _click_if_exists(target_d, resourceId=ID_ACCEPT_BTN):
                    return True
                if _click_if_exists(target_d, resourceId=ID_CONFIRM_BTN):
                    return True

            # 再按文本兜底
            if _click_if_exists(target_d, text=txt):
                return True
        except Exception as e:
            logger.warning("[Watcher] 点击「%s」失败: %s", txt, e)
        return False

    # 注册所有需要自动点击的关键词
    keywords = [
        "允许", "始终允许", "允許", "始終允許", "Allow", "ALLOW",
        "确定", "确认", "確定", "確認", "OK", "ok",
        "同意", "同意并继续", "同意並繼續", "接受", "我已阅读并同意", "我已閱讀並同意", "Agree", "AGREE", "Accept", "I Agree",
        "以后再说", "以後再說", "稍后", "稍後", "跳过", "跳過", "Skip", "Skip",
        "关闭应用", "關閉應用", "Close app", "等待", "Wait"
    ]

    for kw in keywords:
        # 使用可选参数形式，彻底解决 u2 内部调用时可能丢失 dev 参数导致的 exception
        d.watcher.when(kw).call(lambda dev=None, t=kw: watcher_handler(dev, t))

    d.watcher.start(interval=2.0)
    logger.info("[Watcher] 已启用随机拟人化观测器")
