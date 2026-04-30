"""
登录模块 - App 登录流程 (新版本 v2)
"""

import time
from .config import get_logger, random_sleep
from .elements import (
    ID_USERNAME,
    ID_LOGIN_BTN,
    ID_PASSWORD_CONTAINER,
    ID_PASSWORD_CLASS,
    ID_PASSWORD_BOUNDS,
    ID_AGREE_TERMS,
    ID_REDIRECT_BTN,
    ID_2FA_ERROR_OK,
    ID_AGREE_BTN,
    ID_POSITION_BTN,
    ID_NAV_TITLE_ITEM,
    ID_NAV_TRADE_TEXT,
    ID_HOME_SCREEN,
    PKG,
    ID_AD_CLOSE_BTN,
    ID_AD_CLOSE_BTN_OLD,
    ID_ACCEPT_BTN,
)
from .utils import wait_for, safe_click

logger = get_logger("login")


def _dismiss_post_login_overlays(d) -> bool:
    """登录后兜底清理广告/遮罩，避免挡住底部导航。"""
    handled_any = False
    for _ in range(2):
        xml = d.dump_hierarchy()
        handled = False
        if ID_AD_CLOSE_BTN in xml or ID_AD_CLOSE_BTN_OLD in xml:
            logger.info("[登录] 检测到登录后广告遮罩，尝试关闭...")
            handled = safe_click(d, resource_id=ID_AD_CLOSE_BTN, timeout=1) or safe_click(d, resource_id=ID_AD_CLOSE_BTN_OLD, timeout=1)
        if not handled:
            handled = (
                safe_click(d, text="跳过", timeout=0.6)
                or safe_click(d, text="跳過", timeout=0.6)
                or safe_click(d, text="以后再说", timeout=0.6)
                or safe_click(d, text="以後再說", timeout=0.6)
                or safe_click(d, text="稍后", timeout=0.6)
                or safe_click(d, text="稍後", timeout=0.6)
                or safe_click(d, text="关闭", timeout=0.6)
                or safe_click(d, text="關閉", timeout=0.6)
            )
        if not handled:
            break
        handled_any = True
        time.sleep(0.25)
    return handled_any


def _dismiss_login_confirm_dialog(d) -> bool:
    """处理登录前后可能弹出的确认弹窗。"""
    handled = False
    if d(resourceId=ID_ACCEPT_BTN, text="确认").exists(timeout=0.5):
        logger.info("[登录] 发现确认弹窗，先关闭")
        d(resourceId=ID_ACCEPT_BTN, text="确认").click()
        handled = True
    elif d(resourceId=ID_ACCEPT_BTN).exists(timeout=0.5):
        logger.info("[登录] 发现通用确认弹窗，先关闭")
        d(resourceId=ID_ACCEPT_BTN).click()
        handled = True
    if handled:
        time.sleep(0.4)
    return handled


def _is_home_ready(xml: str) -> bool:
    """识别是否已进入主界面：优先精确识别底部「交易」元素，兼容旧版仓底按钮。"""
    return (
        f'resource-id="{ID_NAV_TITLE_ITEM}"' in xml and f'text="{ID_NAV_TRADE_TEXT}"' in xml
    ) or (ID_POSITION_BTN in xml)


def login(d, username: str, password: str):
    """登录流程 (新版本 v2)"""
    logger.info("[登录] 开始登录 %s...", username)

    logger.info("[登录] 等待登录界面...")
    if not wait_for(d, resourceId=ID_USERNAME, timeout=15):
        raise RuntimeError("登录界面未加载")

    # 先处理可能覆盖登录页的确认弹窗，否则会挡住后续输入与点击
    _dismiss_login_confirm_dialog(d)

    # 【核心防御】开启 u2 协议级输入法，隔绝联想空格与纠错
    d.set_fastinput_ime(True)

    logger.info("[登录] 勾选同意条款...")
    random_sleep()
    # 新版本：先勾选同意条款
    if not d(resourceId=ID_AGREE_TERMS).exists:
        logger.warning("[登录] 未找到条款复选框，跳过")
    else:
        d(resourceId=ID_AGREE_TERMS).click()
        time.sleep(0.3)

    logger.info("[登录] 跳过账号输入，直接输入密码...")
    random_sleep()

    logger.info("[登录] 填入密码...")
    random_sleep()
    left, top, right, bottom = ID_PASSWORD_BOUNDS
    center_x = (left + right) // 2
    center_y = (top + bottom) // 2

    # 账号输入后额外等待；优先点击密码容器，找不到再回退到坐标
    time.sleep(1)
    if d(resourceId=ID_PASSWORD_CONTAINER).exists:
        d(resourceId=ID_PASSWORD_CONTAINER).click()
        time.sleep(0.2)
        d(resourceId=ID_PASSWORD_CONTAINER).click()
    else:
        logger.warning("[登录] 未找到密码框容器，回退到坐标点击")
        d.click(center_x, center_y)
        time.sleep(0.2)
        d.click(center_x, center_y)
    time.sleep(0.3)

    # 清理可能存在的旧内容
    d.press("a", meta="ctrl")
    d.press("delete")
    time.sleep(0.2)

    # 输入密码
    d.set_fastinput_ime(True)
    d.send_keys(password)
    time.sleep(0.5)

    logger.info("[登录] 点击登录按钮...")
    safe_click(d, resource_id=ID_LOGIN_BTN)

    # 5. 处理登录后的反馈（跳转弹窗、密码错误、或直接进入 2FA）
    logger.info("[登录] 检查登录反馈 (跳转/错误/主界面)...")
    deadline = time.time() + 2
    found_redirect = False
    reached_home = False
    while time.time() < deadline:
        xml = d.dump_hierarchy()

        # 状况 0: 广告弹窗（优先处理）
        if ID_AD_CLOSE_BTN in xml:
            logger.info("[登录] 发现新版广告，立即尝试关闭...")
            if not safe_click(d, resource_id=ID_AD_CLOSE_BTN, timeout=1.2):
                safe_click(d, resource_id=ID_AD_CLOSE_BTN, timeout=0.8)
            time.sleep(0.3)
            continue
        elif ID_AD_CLOSE_BTN_OLD in xml:
            logger.info("[登录] 发现旧版广告，立即尝试关闭...")
            if not safe_click(d, resource_id=ID_AD_CLOSE_BTN_OLD, timeout=1.2):
                safe_click(d, resource_id=ID_AD_CLOSE_BTN_OLD, timeout=0.8)
            time.sleep(0.3)
            continue

        # 状况 A: 密码错误或系统错误弹窗
        if ID_2FA_ERROR_OK in xml:
            logger.warning("[登录] ⚠ 发现错误弹窗 (可能是密码错误)，点击确定并中止")
            random_sleep()
            d(resourceId=ID_2FA_ERROR_OK).click()
            raise RuntimeError(f"账号 {username} 登录失败：密码错误或受到系统拦截")

        # 状况 B: 跳转第三方 App 确认（部分版本存在）
        if ID_REDIRECT_BTN in xml:
            found_redirect = True
            break

        # 状况 C: 已进入新版主界面/底部导航页
        if _is_home_ready(xml):
            logger.info("[登录] 已进入主界面")
            reached_home = True
            break

        time.sleep(0.25)

    if found_redirect:
        logger.info("[登录] 确认提交跳转...")
        random_sleep()
        d(resourceId=ID_REDIRECT_BTN).click()
        time.sleep(1)
        logger.info("[登录] 将目标 App 拉回前台...")
        d.app_start(PKG)
        time.sleep(1)

    # 6. 处理条款细则弹窗
    if wait_for(d, resourceId=ID_AGREE_BTN, timeout=1.5):
        logger.info("[登录] 接受条款细则...")
        safe_click(d, resource_id=ID_AGREE_BTN, timeout=1)
        time.sleep(0.4)

    # 7. 登录成功前再兜底清一次广告/遮罩，避免挡住底部导航
    _dismiss_post_login_overlays(d)
    if not reached_home:
        xml = d.dump_hierarchy()
        if _is_home_ready(xml):
            reached_home = True
            logger.info("[登录] 关闭遮罩后已识别到底部“交易”元素")

    # 8. 若前面尚未识别到主界面，则只兜底轮询底部“交易”元素，期间持续清理遮罩
    if not reached_home:
        logger.info("[登录] 正在识别底部“交易”元素（最长等待 12 秒）...")
        deadline = time.time() + 12
        while time.time() < deadline:
            _dismiss_login_confirm_dialog(d)
            if _dismiss_post_login_overlays(d):
                xml = d.dump_hierarchy()
                if _is_home_ready(xml):
                    reached_home = True
                    logger.info("[登录] 关闭遮罩后已识别到底部“交易”元素")
                    break
            else:
                xml = d.dump_hierarchy()
                if _is_home_ready(xml):
                    reached_home = True
                    logger.info("[登录] 已识别到底部“交易”元素")
                    break
            time.sleep(0.25)
        if not reached_home:
            raise RuntimeError("由于网络或设备性能原因，登录后未在 12 秒内检测到底部“交易”元素")

    logger.info("[登录] 登录成功 [ok]")
