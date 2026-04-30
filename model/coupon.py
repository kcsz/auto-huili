"""
优惠券模块 - 导航到「我的」并读取电子优惠券列表
"""

import re
import time
import xml.etree.ElementTree as ET

from .config import get_logger
from .elements import (
    ID_NAV_TITLE_ITEM,
    ID_NAV_MY_TEXT,
    ID_NAV_TRADE_TEXT,
    ID_PROFILE_ITEM,
    ID_COUPON_ENTRY_TEXT,
    ID_COUPON_PAGE_TITLE,
    ID_COUPON_TAB_MY,
    ID_COUPON_TAB_USED,
    ID_COUPON_CONTAINER,
    ID_BACK_BTN,
)
from .utils import safe_click, wait_for

logger = get_logger("coupon")


def _current_xml(d) -> str:
    try:
        return d.dump_hierarchy()
    except Exception:
        return ""


def _get_bounds_from_xml(xml: str, resource_id: str):
    try:
        root = ET.fromstring(xml)
        for node in root.iter():
            if node.attrib.get("resource-id") != resource_id:
                continue
            bounds_text = node.attrib.get("bounds", "")
            vals = bounds_text.replace("[", "").replace("]", ",").split(",")
            if len(vals) < 4:
                continue
            return [int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])]
    except Exception:
        pass
    return None


def _swipe_coupon_list(d) -> None:
    xml = _current_xml(d)
    bounds = _get_bounds_from_xml(xml, ID_COUPON_CONTAINER)
    if bounds:
        left, top, right, bottom = bounds
        cx = (left + right) // 2
        start_y = bottom - max(120, (bottom - top) // 5)
        end_y = top + max(180, (bottom - top) // 4)
        d.swipe(cx, start_y, cx, end_y, duration=0.3)
        return
    d.swipe(540, 1500, 540, 700, duration=0.3)


def _has_coupon_title(xml: str) -> bool:
    return ID_COUPON_PAGE_TITLE in xml and ID_COUPON_ENTRY_TEXT in xml


def _wait_coupon_content_ready(d, timeout: int = 22) -> bool:
    deadline = time.time() + timeout
    stable_rounds = 0
    while time.time() < deadline:
        xml = _current_xml(d)
        if ID_COUPON_CONTAINER in xml:
            try:
                root = ET.fromstring(xml)
            except Exception:
                time.sleep(0.6)
                continue

            content_texts = []
            for node in root.iter():
                text = (node.attrib.get("text") or "").strip()
                if not text:
                    continue
                bounds_text = node.attrib.get("bounds", "")
                vals = bounds_text.replace("[", "").replace("]", ",").split(",")
                if len(vals) < 4:
                    continue
                try:
                    center_y = (int(vals[1]) + int(vals[3])) // 2
                except Exception:
                    continue
                if center_y >= 240:
                    content_texts.append(text)

            if content_texts:
                stable_rounds += 1
                if stable_rounds >= 2:
                    return True
            else:
                stable_rounds = 0
        time.sleep(0.6)
    return False


def _leave_coupon_page(d) -> None:
    for _ in range(4):
        xml = _current_xml(d)
        if wait_for(d, timeout=1, resourceId=ID_NAV_TITLE_ITEM, text=ID_NAV_TRADE_TEXT):
            return

        if _has_coupon_title(xml):
            if not safe_click(d, resource_id=ID_COUPON_PAGE_TITLE, text=ID_COUPON_ENTRY_TEXT, timeout=2):
                try:
                    d.press("back")
                except Exception:
                    pass
            time.sleep(1)
            continue

        if ID_BACK_BTN in xml:
            if not safe_click(d, resource_id=ID_BACK_BTN, timeout=2):
                try:
                    d.press("back")
                except Exception:
                    pass
            time.sleep(1)
            continue

        try:
            d.press("back")
        except Exception:
            break
        time.sleep(1)


def navigate_to_coupon_page(d) -> None:
    logger.info("[优惠券] 导航到「我的」页面...")
    if not safe_click(d, resource_id=ID_NAV_TITLE_ITEM, text=ID_NAV_MY_TEXT, timeout=8):
        raise RuntimeError("无法找到底部「我的」导航")
    time.sleep(1)

    logger.info("[优惠券] 点击「电子优惠券」入口...")
    if not safe_click(d, resource_id=ID_PROFILE_ITEM, text=ID_COUPON_ENTRY_TEXT, timeout=8):
        if not safe_click(d, resource_id=ID_COUPON_PAGE_TITLE, text=ID_COUPON_ENTRY_TEXT, timeout=4):
            if not safe_click(d, text=ID_COUPON_ENTRY_TEXT, timeout=4):
                raise RuntimeError("无法找到「电子优惠券」入口")

    logger.info("[优惠券] 等待优惠券页面加载...")
    loaded = wait_for(d, timeout=10, resourceId=ID_COUPON_PAGE_TITLE, text=ID_COUPON_ENTRY_TEXT)
    if not loaded:
        loaded = wait_for(d, timeout=6, text=ID_COUPON_ENTRY_TEXT)
    if not loaded:
        raise RuntimeError("进入优惠券页超时")

    if not _wait_coupon_content_ready(d, timeout=30):
        raise RuntimeError("优惠券页面内容加载超时")


def _extract_coupon_pairs(xml: str, date_pattern) -> tuple[list, tuple]:
    if ID_COUPON_CONTAINER not in xml:
        return [], tuple()

    container_bounds = _get_bounds_from_xml(xml, ID_COUPON_CONTAINER)
    if not container_bounds:
        return [], tuple()
    c_left, c_top, c_right, c_bottom = container_bounds

    try:
        root = ET.fromstring(xml)
    except Exception:
        return [], tuple()

    text_nodes = []
    for node in root.iter():
        text = (node.attrib.get("text") or "").strip()
        if not text:
            continue
        bounds_text = node.attrib.get("bounds", "")
        vals = bounds_text.replace("[", "").replace("]", ",").split(",")
        if len(vals) < 4:
            continue
        try:
            bounds = [int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])]
        except Exception:
            continue
        center_x = (bounds[0] + bounds[2]) // 2
        center_y = (bounds[1] + bounds[3]) // 2
        if not (c_left <= center_x <= c_right and c_top <= center_y <= c_bottom):
            continue
        text_nodes.append({"text": text, "bounds": bounds, "center_x": center_x, "center_y": center_y})

    if not text_nodes:
        return [], tuple()

    page_signature = tuple(sorted(f"{n['text']}@{n['center_x']}@{n['center_y']}" for n in text_nodes))
    sorted_nodes = sorted(text_nodes, key=lambda item: (item["center_y"], item["center_x"]))

    pairs = []
    used_dates = set()
    for idx, node in enumerate(sorted_nodes):
        title = node["text"]
        if title.startswith("我的优惠券") or title.startswith("我的優惠券") or title == ID_COUPON_ENTRY_TEXT or date_pattern.fullmatch(title):
            continue
        if len(title) < 4:
            continue

        match_idx = None
        for next_idx in range(idx + 1, min(idx + 6, len(sorted_nodes))):
            candidate = sorted_nodes[next_idx]
            date_text = candidate["text"]
            if not date_pattern.fullmatch(date_text):
                continue
            if next_idx in used_dates:
                continue
            same_column = abs(candidate["bounds"][0] - node["bounds"][0]) <= 40
            vertical_gap = candidate["bounds"][1] - node["bounds"][3]
            if same_column and -10 <= vertical_gap <= 120:
                match_idx = next_idx
                break

        if match_idx is None:
            continue

        used_dates.add(match_idx)
        pairs.append((title, sorted_nodes[match_idx]["text"]))

    return pairs, page_signature


def _reload_coupon_tabs(d) -> bool:
    logger.info("[优惠券] 切到「已使用」后再切回「我的优惠券」重试加载...")
    switched_used = safe_click(d, resource_id=ID_COUPON_TAB_USED, timeout=4)
    if not switched_used:
        return False
    time.sleep(1.5)
    switched_my = safe_click(d, resource_id=ID_COUPON_TAB_MY, timeout=4)
    if not switched_my:
        return False
    time.sleep(2)
    return _wait_coupon_content_ready(d, timeout=10)


def parse_coupon_list(d) -> list:
    logger.info("[优惠券] 开始读取电子优惠券列表...")
    coupons = []
    seen = set()
    page_signatures = set()
    date_pattern = re.compile(r"\d{4}-\d{2}-\d{2}\s*-\s*\d{4}-\d{2}-\d{2}")

    for page in range(1, 10):
        logger.info("[优惠券] 读取第 %d 页...", page)
        pairs = []
        page_signature = tuple()

        for attempt in range(3 if page == 1 else 1):
            xml = _current_xml(d)
            if ID_COUPON_CONTAINER not in xml:
                if page == 1:
                    logger.info("[优惠券] 当前页面未识别到优惠券容器")
                break

            pairs, page_signature = _extract_coupon_pairs(xml, date_pattern)
            if pairs:
                break

            if page == 1 and attempt < 2:
                logger.info("[优惠券] 首屏内容疑似未完全加载，等待后重试(%d/3)...", attempt + 1)
                if not _reload_coupon_tabs(d):
                    time.sleep(5)

        if not page_signature:
            break

        if page_signature in page_signatures:
            logger.info("[优惠券] 检测到页面内容未变化，停止继续翻页")
            break
        page_signatures.add(page_signature)

        found_new = False
        for title, date_text in pairs:
            key = (title, date_text)
            if key in seen:
                continue
            seen.add(key)
            found_new = True
            coupons.append({"名称": title, "有效期": date_text})
            logger.info("[优惠券] 券: %s | 有效期: %s", title, date_text)

        if not found_new:
            if page == 1:
                logger.info("[优惠券] 首屏暂无可识别优惠券，按空列表处理")
            else:
                logger.info("[优惠券] 本页无新增优惠券，停止继续翻页")
            break

        _swipe_coupon_list(d)
        time.sleep(1.5)

    logger.info("[优惠券] 共读取 %d 张优惠券", len(coupons))
    return coupons


def fetch_coupons(d) -> list:
    try:
        navigate_to_coupon_page(d)
        coupons = parse_coupon_list(d)
        return coupons
    except Exception as e:
        logger.error("[优惠券] 查询失败: %s", e)
        return []
    finally:
        _leave_coupon_page(d)
