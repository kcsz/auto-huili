"""
IPO 模块 - 新股认购和状态查询（新版 App）
"""

import re
import time
import xml.etree.ElementTree as ET
from .config import get_logger, random_sleep
from .elements import (
    PKG,
    ID_NAV_MARKET_TEXT,
    ID_NAV_TITLE_ITEM,
    ID_IPo_TAB_NEW,
    ID_SUBSCRIBE_TAB,
    ID_ORDER_RECORD,
    ID_STOCK_NAME,
    ID_STOCK_SYMBOL,
    ID_STOCK_ITEM,
    ID_ISSUE_PRICE,
    ID_OFFER_PRICE,
    ID_SUBSCRIBING_CONTAINER,
    ID_IPO_DETAIL_SCROLL,
    ID_TRADE_BTN,
    ID_QTY_SELECTOR,
    ID_QTY_LOTS,
    ID_QTY_QUANTITY,
    ID_QTY_AMOUNT,
    ID_QTY_SHEET,
    ID_QTY_LIST,
    ID_PLAN_SELECTOR,
    ID_PLAN_MARGIN,
    ID_FEE_TEXT,
    ID_TOTAL_AMOUNT,
    ID_DEPOSIT_REQ,
    ID_ACCEPT_BTN,
    ID_CONFIRM_BTN,
    ID_BACK_BTN,
    ID_RECORDS_TAB,
    ID_ALLOT_RESULT_TAB,
    ID_ORDER_SUBS_LIST,
    ID_ALLOT_RESULT_LIST,
    ID_IPO_ITEM_NAME,
    ID_IPO_ITEM_CODE,
    ID_IPO_ITEM_QTY,
    ID_IPO_ITEM_AMOUNT,
    ID_IPO_ITEM_STATUS,
    ID_ALLOT_ITEM_NAME,
    ID_ALLOT_ITEM_CODE,
    ID_ALLOT_ITEM_PRICE,
    ID_ALLOT_ITEM_SUB_QTY,
    ID_ALLOT_ITEM_QTY,
    ID_WITHDRAW_BTN,
    ID_WITHDRAW_CONFIRM,
)
from .utils import wait_for, safe_click, xml_get_text

logger = get_logger("ipo")


def _current_xml(d) -> str:
    try:
        return d.dump_hierarchy()
    except Exception:
        return ""


def _is_in_subscription_record_list(xml: str) -> bool:
    return ID_ORDER_SUBS_LIST in xml or ID_IPO_ITEM_CODE in xml or ID_IPO_ITEM_STATUS in xml


def _is_in_subscribing_list(xml: str) -> bool:
    return ID_SUBSCRIBING_CONTAINER in xml


def navigate_to_market(d):
    """导航到市场页面"""
    logger.info("[IPO] 导航到市场页面...")

    # 认购记录/详情等子页面通常没有底部导航，先返回上一级再点市场
    for _ in range(4):
        xml = _current_xml(d)
        has_bottom_nav = ID_NAV_TITLE_ITEM in xml or ID_NAV_MARKET_TEXT in xml
        has_back_btn = ID_BACK_BTN in xml
        if has_bottom_nav:
            break
        if not has_back_btn:
            break
        logger.info("[IPO] 当前不在带底部导航页面，先返回上一级...")
        safe_click(d, resource_id=ID_BACK_BTN, timeout=3)
        time.sleep(1.5)

    for _ in range(3):
        if safe_click(d, resource_id=ID_NAV_TITLE_ITEM, text=ID_NAV_MARKET_TEXT, timeout=5):
            time.sleep(2)
            return
        xml = _current_xml(d)
        has_bottom_nav = ID_NAV_TITLE_ITEM in xml or ID_NAV_MARKET_TEXT in xml
        if not has_bottom_nav and ID_BACK_BTN in xml:
            logger.info("[IPO] 点击市场前仍未看到底部导航，再返回上一级...")
            safe_click(d, resource_id=ID_BACK_BTN, timeout=3)
            time.sleep(1.5)
            continue
        if safe_click(d, text=ID_NAV_MARKET_TEXT, timeout=3):
            time.sleep(2)
            return

    raise RuntimeError("无法找到底部「市场」导航")


def navigate_to_ipo_tab(d):
    """在市场页面点击新股 Tab"""
    logger.info("[IPO] 点击新股 Tab...")
    if safe_click(d, text=ID_IPo_TAB_NEW, timeout=10):
        time.sleep(2)
        return

    logger.warning("[IPO] 首次未点到「新股」Tab，重试点击「市场」后再试一次...")
    if safe_click(d, resource_id=ID_NAV_TITLE_ITEM, text=ID_NAV_MARKET_TEXT, timeout=5) or safe_click(d, text=ID_NAV_MARKET_TEXT, timeout=3):
        time.sleep(2)
        if safe_click(d, text=ID_IPo_TAB_NEW, timeout=8):
            time.sleep(2)
            return

    raise RuntimeError("无法找到「新股」Tab")


def _click_text_node_center(d, resource_id: str, text_prefix: str, timeout: int = 5) -> bool:
    import xml.etree.ElementTree as ET

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)
            for node in root.iter():
                if node.attrib.get("resource-id", "") != resource_id:
                    continue
                node_text = (node.attrib.get("text") or "").strip()
                if text_prefix not in node_text:
                    continue
                bounds = node.attrib.get("bounds", "")
                if not bounds:
                    continue
                b = bounds.replace("[", "").replace("]", ",").split(",")
                if len(b) < 4:
                    continue
                x = (int(b[0]) + int(b[2])) // 2
                y = (int(b[1]) + int(b[3])) // 2
                d.click(x, y)
                return True
        except Exception:
            pass
        time.sleep(0.8)
    return False


def _merge_ipo_rows(*lists: list) -> list:
    merged = []
    seen = set()
    for rows in lists:
        for row in rows or []:
            key = (
                str(row.get("名称", "")).strip(),
                str(row.get("代码", "")).strip(),
                str(row.get("状态", "")).strip(),
                str(row.get("数量", row.get("中签数量", ""))).strip(),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(row)
    return merged


def fetch_ipo_snapshot(d, include_skipped: bool = False) -> dict:
    """
    获取新股认购记录快照，分别返回「认购」与「中签」，并对认购页读取两次取更完整结果。
    """
    logger.info("[IPO查询] 开始获取认购记录...")
    snapshot = {"subscriptions": [], "allotments": [], "all": []}

    try:
        navigate_to_market(d)
        navigate_to_ipo_tab(d)

        if not safe_click(d, resource_id=ID_ORDER_RECORD, text="认购记录", timeout=10):
            logger.warning("[IPO查询] 未找到认购记录 Tab")
            return snapshot
        time.sleep(2)

        xml = _current_xml(d)
        if not _is_in_subscription_record_list(xml):
            if not safe_click(d, resource_id=ID_RECORDS_TAB, text="认购", timeout=10):
                logger.warning("[IPO查询] 未找到认购Tab")
            else:
                time.sleep(2)
                xml = _current_xml(d)

        if _is_in_subscription_record_list(xml):
            sub_first = parse_order_list(d, mode="subscription", include_skipped=include_skipped, allow_swipe=True, verbose=True)
            time.sleep(1)
            sub_second = parse_order_list(d, mode="subscription", include_skipped=include_skipped, allow_swipe=True, verbose=False)
            _restore_list_to_top(d, ID_ORDER_SUBS_LIST)
            snapshot["subscriptions"] = sub_second if len(sub_second) >= len(sub_first) else sub_first
            logger.info(
                "[IPO查询] 认购记录读取完成：首次 %d 条，二次校验 %d 条，采用 %d 条",
                len(sub_first), len(sub_second), len(snapshot["subscriptions"])
            )
        else:
            logger.warning("[IPO查询] 当前未切到认购列表，跳过认购记录读取")

        if safe_click(d, resource_id=ID_ALLOT_RESULT_TAB, text="中签", timeout=8):
            time.sleep(2)
            allot_first = parse_order_list(d, mode="allotment", include_skipped=True, allow_swipe=False, verbose=True)
            time.sleep(1)
            allot_second = parse_order_list(d, mode="allotment", include_skipped=True, allow_swipe=False, verbose=False)
            snapshot["allotments"] = allot_second if len(allot_second) >= len(allot_first) else allot_first
            logger.info(
                "[IPO查询] 中签记录读取完成：首次 %d 条，二次校验 %d 条，采用 %d 条",
                len(allot_first), len(allot_second), len(snapshot["allotments"])
            )

        snapshot["all"] = _merge_ipo_rows(snapshot["subscriptions"], snapshot["allotments"])
    except Exception as e:
        logger.error("[IPO查询] 获取记录失败: %s", e)

    logger.info("[IPO查询] 共获取 %d 条记录（认购 %d / 中签 %d）",
                len(snapshot["all"]), len(snapshot["subscriptions"]), len(snapshot["allotments"]))
    return snapshot


def fetch_ipo_orders(d, include_skipped: bool = False) -> list:
    """仅获取认购记录，不读取中签记录。用于申购预检/补检。"""
    logger.info("[IPO查询] 开始获取认购记录（仅认购）...")
    subscriptions = []

    try:
        navigate_to_market(d)
        navigate_to_ipo_tab(d)

        if not safe_click(d, resource_id=ID_ORDER_RECORD, text="认购记录", timeout=10):
            logger.warning("[IPO查询] 未找到认购记录 Tab")
            return subscriptions
        time.sleep(2)

        xml = _current_xml(d)
        if not _is_in_subscription_record_list(xml):
            if not safe_click(d, resource_id=ID_RECORDS_TAB, text="认购", timeout=10):
                logger.warning("[IPO查询] 未找到认购Tab，重试点击市场并重新进入新股页...")
                navigate_to_market(d)
                navigate_to_ipo_tab(d)
                if not safe_click(d, resource_id=ID_ORDER_RECORD, text="认购记录", timeout=10):
                    return subscriptions
                time.sleep(2)
                xml = _current_xml(d)
                if not _is_in_subscription_record_list(xml):
                    if not safe_click(d, resource_id=ID_RECORDS_TAB, text="认购", timeout=10):
                        return subscriptions
                    time.sleep(2)
                    xml = _current_xml(d)
            else:
                time.sleep(2)
                xml = _current_xml(d)

        if not _is_in_subscription_record_list(xml):
            logger.warning("[IPO查询] 当前未切到认购列表，跳过认购记录读取")
            return subscriptions

        sub_first = parse_order_list(d, mode="subscription", include_skipped=include_skipped, allow_swipe=True)
        time.sleep(1)
        sub_second = parse_order_list(d, mode="subscription", include_skipped=include_skipped, allow_swipe=True)
        subscriptions = sub_second if len(sub_second) >= len(sub_first) else sub_first
        logger.info(
            "[IPO查询] 认购记录读取完成：首次 %d 条，二次校验 %d 条，采用 %d 条",
            len(sub_first), len(sub_second), len(subscriptions)
        )
    except Exception as e:
        logger.error("[IPO查询] 获取认购记录失败: %s", e)

    logger.info("[IPO查询] 共获取 %d 条认购记录（仅认购）", len(subscriptions))
    return subscriptions


def preview_ipo_cancellation(d, target_stocks: list[str]) -> dict:
    """安全预演撤单，只读取当前认购记录，不点击取消确认。"""
    logger.info("[IPO撤单预演] 目标股票: %s", target_stocks)
    orders = fetch_ipo_orders(d, include_skipped=True)
    normalized_targets = [_normalize_stock_code(code) for code in target_stocks if _normalize_stock_code(code)]
    results = []

    for raw_code, code_norm in zip(target_stocks, normalized_targets):
        matched_orders = [
            order for order in orders
            if _normalize_stock_code(order.get("代码", "")) == code_norm
        ]
        active_orders = [
            order for order in matched_orders
            if not any(flag in str(order.get("状态", "")).strip() for flag in _SKIP_STATUSES)
        ]

        if active_orders:
            first_order = active_orders[0]
            results.append(
                {
                    "stock_code": str(raw_code).strip(),
                    "found": True,
                    "cancelable": True,
                    "current_status": str(first_order.get("状态", "")).strip() or "未知",
                    "current_qty": str(first_order.get("数量", "")).strip() or "-",
                    "current_amount": str(first_order.get("总额", "")).strip() or "-",
                    "message": "检测到可撤销认购记录，预演通过，未执行真实撤单。",
                }
            )
            continue

        if matched_orders:
            first_order = matched_orders[0]
            results.append(
                {
                    "stock_code": str(raw_code).strip(),
                    "found": True,
                    "cancelable": False,
                    "current_status": str(first_order.get("状态", "")).strip() or "已取消",
                    "current_qty": str(first_order.get("数量", "")).strip() or "-",
                    "current_amount": str(first_order.get("总额", "")).strip() or "-",
                    "message": "检测到历史记录，但当前状态不可撤销，预演未执行真实撤单。",
                }
            )
            continue

        results.append(
            {
                "stock_code": str(raw_code).strip(),
                "found": False,
                "cancelable": False,
                "current_status": "未找到",
                "current_qty": "-",
                "current_amount": "-",
                "message": "当前未找到可匹配认购记录，预演未执行真实撤单。",
            }
        )

    return {
        "ok": all(item["cancelable"] or not item["found"] for item in results),
        "submitted": False,
        "orders": orders,
        "results": results,
    }



# 需要跳过的状态
_SKIP_STATUSES = {"已取消", "取消", "撤回", "失败"}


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


def _swipe_with_container_bounds(d, container_id: str, fallback: tuple[int, int, int, int], duration: float = 0.3, reverse: bool = False) -> None:
    xml = d.dump_hierarchy()
    bounds = _get_bounds_from_xml(xml, container_id)
    if bounds:
        left, top, right, bottom = bounds
        cx = (left + right) // 2
        start_y = bottom - max(80, (bottom - top) // 5)
        end_y = top + max(120, (bottom - top) // 4)
        if reverse:
            start_y, end_y = end_y, start_y
        d.swipe(cx, start_y, cx, end_y, duration=duration)
        return
    d.swipe(*fallback, duration=duration)


def _restore_list_to_top(d, container_id: str, steps: int = 4) -> None:
    """列表查询后回滑到顶部，避免后续操作从中下部位置开始。"""
    for _ in range(max(1, steps)):
        _swipe_with_container_bounds(d, container_id, (540, 700, 540, 1200), duration=0.25, reverse=True)
        time.sleep(0.4)


def _reset_subscribing_list_view(d) -> None:
    """认购中列表仅做一次轻量回顶，避免连续多次上滑影响后续向下搜索。"""
    _restore_list_to_top(d, ID_SUBSCRIBING_CONTAINER, steps=1)


def parse_order_list(d, mode: str = "subscription", include_skipped: bool = False, allow_swipe: bool = True, verbose: bool = True) -> list:
    """
    解析当前页面的认购记录列表。
    mode=subscription 解析认购，mode=allotment 解析中签。
    verbose=False 时用于二次校验，避免重复输出逐页逐条日志。
    """
    orders = []
    seen_keys = set()
    seen_page_signatures = set()

    def parse_bounds(bounds_text: str):
        vals = bounds_text.replace("[", "").replace("]", ",").split(",")
        if len(vals) < 4:
            return None
        try:
            return [int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])]
        except Exception:
            return None

    def collect_nodes(root_node, target_ids: set[str]) -> list[dict]:
        nodes = []
        for node in root_node.iter():
            rid = node.attrib.get("resource-id", "")
            if rid not in target_ids:
                continue
            text = (node.attrib.get("text") or "").strip()
            bounds = parse_bounds(node.attrib.get("bounds", ""))
            if not text or not bounds:
                continue
            center_y = (bounds[1] + bounds[3]) // 2
            nodes.append({"rid": rid, "text": text, "bounds": bounds, "center_y": center_y})
        return nodes

    def build_rows(nodes: list[dict], required_ids: set[str]) -> list[dict]:
        if not nodes:
            return []
        nodes = sorted(nodes, key=lambda item: item["center_y"])
        rows = []
        tolerance = 80
        for item in nodes:
            target_row = None
            for row in rows:
                if abs(row["center_y"] - item["center_y"]) <= tolerance:
                    target_row = row
                    break
            if target_row is None:
                target_row = {"center_y": item["center_y"], "items": {}}
                rows.append(target_row)
            else:
                target_row["center_y"] = int((target_row["center_y"] + item["center_y"]) / 2)
            target_row["items"][item["rid"]] = item["text"]
        return [row["items"] for row in rows if required_ids.issubset(set(row["items"].keys()))]

    subscribing_ids = {
        ID_IPO_ITEM_NAME,
        ID_IPO_ITEM_CODE,
        ID_IPO_ITEM_QTY,
        ID_IPO_ITEM_AMOUNT,
        ID_IPO_ITEM_STATUS,
    }
    allot_ids = {
        ID_ALLOT_ITEM_NAME,
        ID_ALLOT_ITEM_CODE,
        ID_ALLOT_ITEM_PRICE,
        ID_ALLOT_ITEM_SUB_QTY,
        ID_ALLOT_ITEM_QTY,
    }

    current_is_allot = (mode == "allotment")

    for page in range(1, 10):
        if verbose:
            logger.info("[IPO查询] 读取第 %d 页...", page)

        xml = d.dump_hierarchy()
        root = ET.fromstring(xml)

        if current_is_allot:
            rows = build_rows(collect_nodes(root, allot_ids), {ID_ALLOT_ITEM_NAME, ID_ALLOT_ITEM_QTY})
        else:
            rows = build_rows(collect_nodes(root, subscribing_ids), {ID_IPO_ITEM_NAME, ID_IPO_ITEM_STATUS})

        if not rows:
            if verbose:
                logger.info("[IPO查询] 本页无记录")
            break

        current_page_signature = tuple(
            sorted(
                "|".join(str(row.get(k, "")).strip() for k in sorted(row.keys()))
                for row in rows
            )
        )
        if current_page_signature in seen_page_signatures:
            if verbose:
                logger.info("[IPO查询] 检测到页面内容未变化，停止继续翻页")
            break
        seen_page_signatures.add(current_page_signature)

        found_new = False
        for row in rows:
            if current_is_allot:
                stock_name = row.get(ID_ALLOT_ITEM_NAME, "").strip()
                raw_code = row.get(ID_ALLOT_ITEM_CODE, "").strip()
                parsed_qty = row.get(ID_ALLOT_ITEM_QTY, "").replace(",", "").strip() or "0"
                sub_qty = row.get(ID_ALLOT_ITEM_SUB_QTY, "").replace(",", "").strip() or "0"
                price_text = row.get(ID_ALLOT_ITEM_PRICE, "").strip() or "0.00"
                status_text = "中签"
                dedupe_key = (stock_name, raw_code, parsed_qty)
            else:
                stock_name = row.get(ID_IPO_ITEM_NAME, "").strip()
                raw_code = row.get(ID_IPO_ITEM_CODE, "").strip()
                parsed_qty = row.get(ID_IPO_ITEM_QTY, "").replace(",", "").strip() or "0"
                price_text = "0.00"
                sub_qty = parsed_qty
                status_text = row.get(ID_IPO_ITEM_STATUS, "").strip()
                dedupe_key = (stock_name, raw_code, status_text)
                if status_text in _SKIP_STATUSES and not include_skipped:
                    logger.debug("[IPO查询] 跳过: %s (状态: %s)", stock_name, status_text)
                    seen_keys.add(dedupe_key)
                    found_new = True
                    continue

            if not stock_name or dedupe_key in seen_keys:
                continue

            parsed_code = ""
            if raw_code:
                m = re.search(r"\b(\d{3,6})\b", raw_code)
                parsed_code = m.group(1) if m else raw_code
            if (not parsed_code) and stock_name:
                m2 = re.search(r"\b(\d{3,6})\b", stock_name)
                if m2:
                    parsed_code = m2.group(1)
            if not parsed_code:
                parsed_code = "未知"

            seen_keys.add(dedupe_key)
            found_new = True

            order = {
                "名称": stock_name,
                "代码": parsed_code,
                "数量": parsed_qty,
                "价格": price_text.replace("$", "").replace(",", ""),
                "手续费": "0.00",
                "总额": row.get(ID_IPO_ITEM_AMOUNT, "").replace("$", "").replace(",", "") if not current_is_allot else "0.00",
                "状态": status_text or "未知",
                "成功": current_is_allot,
                "来源": "查询"
            }
            if current_is_allot:
                order["认购数量"] = sub_qty
            orders.append(order)
            if verbose:
                logger.info("[IPO查询] 记录: %s (%s) 数量:%s 状态:%s",
                            stock_name, parsed_code, parsed_qty, status_text)

        if not found_new:
            break

        if allow_swipe:
            order_list_container = ID_ALLOT_RESULT_LIST if current_is_allot else ID_ORDER_SUBS_LIST
            _swipe_with_container_bounds(d, order_list_container, (540, 1200, 540, 700), duration=0.4)
            time.sleep(2)
        else:
            if verbose:
                logger.info("[IPO查询] 当前模式禁用翻页，结束本次读取")
            break

    return orders


def subscribe_ipo(d, stock_code: str, cash: float, target_qty_limit: str = "max") -> tuple:
    """
    新股认购流程（实际 App 路径）:
      市场 → 新股 → 「认购中」Tab → 列表找目标股票 → 点击进入详情
      → 确认有「立即认购」按钮 → 往上滑看到认购数量/付款方式
      → 选数量 → 选付款方式(90%孖展) → 滑动看费用数据 → 点立即认购 → 接受条款 → 确认
      → 返回认购中列表（可继续下一只）
    """
    logger.info("[IPO认购] 开始认购 %s，余额 %.2f，目标 %s", stock_code, cash, target_qty_limit)

    def ensure_subscribing_list(force_reenter: bool = False) -> bool:
        xml = _current_xml(d)
        if _is_in_subscribing_list(xml):
            _reset_subscribing_list_view(d)
            return True

        if force_reenter:
            logger.info("[IPO认购] 重新进入认购中列表...")
            if ID_BACK_BTN in xml:
                safe_click(d, resource_id=ID_BACK_BTN, timeout=3)
                time.sleep(1.5)
            navigate_to_market(d)
            navigate_to_ipo_tab(d)
            xml = _current_xml(d)

        for attempt in range(1, 3):
            logger.info("[IPO认购] 点击认购中Tab (第%d次尝试)...", attempt)
            clicked = safe_click(d, resource_id=ID_SUBSCRIBE_TAB, text="认购中", timeout=5)
            if not clicked:
                clicked = _click_text_node_center(d, ID_SUBSCRIBE_TAB, "认购中", timeout=3)
            if not clicked:
                logger.error("[IPO认购] 未找到认购中Tab")
                return False
            time.sleep(2.5)

            xml = _current_xml(d)
            if _is_in_subscribing_list(xml):
                _reset_subscribing_list_view(d)
                return True

        logger.error("[IPO认购] 已点击认购中Tab，但未成功切到认购中列表")
        return False

    try:
        # ═══ 步骤1: 导航到 市场 → 新股 → 认购中 列表 ═══
        current_xml = _current_xml(d)
        if _is_in_subscribing_list(current_xml):
            logger.info("[IPO认购] 当前已在认购中列表，直接继续...")
            _reset_subscribing_list_view(d)
        else:
            navigate_to_market(d)
            navigate_to_ipo_tab(d)
            if not ensure_subscribing_list(force_reenter=False):
                return "未知股票", stock_code, 0, 0.0, "0.00", "0.00", "未找到认购中Tab", False

        # 认购中列表已在 ensure_subscribing_list 内做轻量回顶，这里不再额外上滑

        # ═══ 步骤2: 在列表中找目标股票并点击进入 ═══
        target_found = False
        stock_name = "未知股票"
        price = 0.0
        target_click = None

        def norm_code(v):
            return ''.join(ch for ch in (v or '') if ch.isdigit())

        target_code_norm = norm_code(stock_code)

        for attempt in range(1, 4):
            logger.info("[IPO认购] 搜索股票 %s (第%d次尝试)", stock_code, attempt)
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)

            for item in root.iter():
                if item.attrib.get("resource-id") != ID_STOCK_ITEM:
                    continue

                item_name = ""
                item_symbol = ""
                for child in item.iter():
                    rid = child.attrib.get("resource-id", "")
                    txt = child.attrib.get("text", "")
                    if rid == ID_STOCK_NAME and not item_name:
                        item_name = txt
                    elif rid == ID_STOCK_SYMBOL and not item_symbol:
                        item_symbol = txt

                symbol_norm = norm_code(item_symbol)
                if target_code_norm and symbol_norm and target_code_norm == symbol_norm:
                    target_found = True
                    stock_name = item_name or "未知股票"
                    b = item.attrib.get("bounds", "")
                    if b:
                        p = b.replace("[", "").replace("]", ",").split(",")
                        if len(p) >= 4:
                            target_click = ((int(p[0]) + int(p[2])) // 2, (int(p[1]) + int(p[3])) // 2)
                    # 在命中的股票卡片内解析招股价；若为区间价，按上限预估，避免多股票列表时串到别的股票价格
                    price = _parse_price_from_xml(item, prefer_highest=True)
                    break

            if target_found:
                break

            # 没找到，按认购中列表容器继续滑动搜索
            _swipe_with_container_bounds(d, ID_SUBSCRIBING_CONTAINER, (540, 1000, 540, 400), duration=0.3)
            time.sleep(2)

        if not target_found:
            return stock_name, stock_code, 0, price, "0.00", "0.00", "未找到目标股票", False

        # 点击匹配到的目标股票项进入详情（避免点到列表首条）
        if not target_click:
            return stock_name, stock_code, 0, price, "0.00", "0.00", "未解析到目标股票坐标", False
        try:
            logger.info("[IPO认购] 命中股票 %s %s，点击进入详情 (%d,%d)", stock_name, stock_code, target_click[0], target_click[1])
            d.click(target_click[0], target_click[1])
        except Exception:
            return stock_name, stock_code, 0, price, "0.00", "0.00", "点击股票失败", False
        time.sleep(2)

        # ═══ 步骤3: 进入详情后确认页面OK，往上滑动 ═══
        # 先确认「立即认购」按钮存在（说明是正确的认购详情页）
        if not wait_for(d, resourceId=ID_TRADE_BTN, timeout=5):
            xml = _current_xml(d)
            if _is_in_subscribing_list(xml):
                try:
                    d.click(target_click[0], target_click[1])
                    time.sleep(2)
                except Exception:
                    return stock_name, stock_code, 0, price, "0.00", "0.00", "重试点击股票失败", False
            if not wait_for(d, resourceId=ID_TRADE_BTN, timeout=5):
                logger.warning("[IPO认购] 重试点击后仍未进入详情或未找到立即认购按钮: %s", stock_code)
                return stock_name, stock_code, 0, price, "0.00", "0.00", "进入详情后未找到立即认购按钮", False

        # 从详情页解析招股价（如果之前没拿到）
        if price <= 0:
            xml = d.dump_hierarchy()
            price = _parse_price_from_xml(ET.fromstring(xml), prefer_highest=True)
        else:
            xml = d.dump_hierarchy()
            detail_price = _parse_price_from_xml(ET.fromstring(xml), prefer_highest=True)
            if detail_price > 0:
                price = detail_price

        # 中间往上滑动一些，露出认购数量和付款方式区域
        _swipe_with_container_bounds(d, ID_IPO_DETAIL_SCROLL, (540, 1200, 540, 800), duration=0.3)
        time.sleep(1)

        # ═══ 步骤4: 选择认购数量（弹窗选择器）═══
        if not safe_click(d, resource_id=ID_QTY_SELECTOR, text="请选择", timeout=10):
            return stock_name, stock_code, 0, price, "0.00", "0.00", "未找到数量选择器", False
        time.sleep(2)  # 弹窗出来需要等

        max_qty = calculate_optimal_quantity(d, cash, price, target_qty_limit)
        if max_qty <= 0:
            # 关闭弹窗再返回
            _close_bottom_sheet(d)
            return stock_name, stock_code, 0, price, "0.00", "0.00", "余额不足或数量不可申购", False

        selected_qty = _select_quantity_from_sheet(d, max_qty)
        if not selected_qty:
            _close_bottom_sheet(d)
            return stock_name, stock_code, 0, price, "0.00", "0.00", "选择数量失败", False
        time.sleep(1)

        # ═══ 步骤5: 选择付款方式（90%孖展弹窗）═══
        if safe_click(d, resource_id=ID_PLAN_SELECTOR, text="请选择", timeout=5):
            time.sleep(1)
            safe_click(d, resource_id=ID_PLAN_MARGIN, text="90% 孖展", timeout=5)
            time.sleep(1)

        # ═══ 步骤6: 滑动查看费用信息 ═══
        _swipe_with_container_bounds(d, ID_IPO_DETAIL_SCROLL, (540, 1400, 540, 800), duration=0.3)
        time.sleep(1)

        fee_text = xml_get_text(d.dump_hierarchy(), ID_FEE_TEXT)
        total_text = xml_get_text(d.dump_hierarchy(), ID_TOTAL_AMOUNT)
        deposit_text = xml_get_text(d.dump_hierarchy(), ID_DEPOSIT_REQ)

        # ═══ 步骤7: 提交认购 → 接受条款 → 最终确认 ═══
        if not safe_click(d, resource_id=ID_TRADE_BTN, text="立即认购", timeout=10):
            return stock_name, stock_code, selected_qty, price, total_text or "0.00", fee_text or "0.00", "提交失败", False
        time.sleep(2)

        # 条款确认弹窗
        if wait_for(d, resourceId=ID_ACCEPT_BTN, timeout=5):
            safe_click(d, resource_id=ID_ACCEPT_BTN, text="接受", timeout=5)
            time.sleep(1)

        # 最终确认弹窗
        confirmed = False
        if wait_for(d, resourceId=ID_CONFIRM_BTN, timeout=5):
            safe_click(d, resource_id=ID_CONFIRM_BTN, text="确认", timeout=5)
            confirmed = True
            logger.info("[IPO认购] 已提交确认 ✓")

        time.sleep(3)
        # 提交确认后即视为本次认购动作完成；后续只做页面恢复，方便连续申购
        xml = _current_xml(d)
        if _is_in_subscribing_list(xml):
            _reset_subscribing_list_view(d)
        else:
            if ID_BACK_BTN in xml:
                safe_click(d, resource_id=ID_BACK_BTN, timeout=5)
                time.sleep(2)
                xml = _current_xml(d)
            if _is_in_subscribing_list(xml):
                _reset_subscribing_list_view(d)
            elif not ensure_subscribing_list(force_reenter=True):
                logger.error("[IPO认购] 已提交确认，但无法恢复到认购中列表，后续连续申购可能中断")

        logger.info("[IPO认购] 认购完成 ✓" if confirmed else "[IPO认购] 认购提交完成，未检测到确认弹窗")
        return (
            stock_name, stock_code, selected_qty, price,
            str(total_text) if total_text else "0.00",
            str(fee_text) if fee_text else "0.00",
            "认购成功", True
        )

    except Exception as e:
        logger.error("[IPO认购] 认购异常: %s", e)
        return "未知股票", stock_code, 0, 0.0, "0.00", "0.00", f"异常: {str(e)}", False


def _normalize_stock_code(value: str) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _return_from_ipo_detail(d) -> None:
    try:
        xml = _current_xml(d)
        if _is_in_subscribing_list(xml):
            _reset_subscribing_list_view(d)
            return
        if ID_BACK_BTN in xml:
            safe_click(d, resource_id=ID_BACK_BTN, timeout=3)
            time.sleep(1.5)
            xml = _current_xml(d)
        if _is_in_subscribing_list(xml):
            _reset_subscribing_list_view(d)
    except Exception as exc:
        logger.warning("[IPO预演] 返回认购中列表失败: %s", exc)


def preview_ipo_subscription(d, stock_code: str, cash: float, target_qty_limit: str = "max") -> dict:
    """安全预演新股申购，只计算不提交。"""
    logger.info("[IPO预演] 开始预演 %s，余额 %.2f，目标 %s", stock_code, cash, target_qty_limit)

    def preview_result(message: str, ok: bool = False, calculated_qty: int = 0, max_by_cash: int = 0, price_source: str = "unknown") -> dict:
        return {
            "ok": ok,
            "stock_code": stock_code,
            "stock_name": stock_name,
            "cash": round(float(cash or 0.0), 2),
            "target_qty_limit": str(target_qty_limit or "max"),
            "price": round(float(price or 0.0), 4),
            "price_source": price_source,
            "handling_fee": 100.0,
            "effective_cash": max(round(float(cash or 0.0) - 100.0, 2), 0.0),
            "max_by_cash": max_by_cash,
            "calculated_qty": calculated_qty,
            "message": message,
            "submitted": False,
        }

    def ensure_subscribing_list(force_reenter: bool = False) -> bool:
        xml = _current_xml(d)
        if _is_in_subscribing_list(xml):
            _reset_subscribing_list_view(d)
            return True

        if force_reenter:
            logger.info("[IPO预演] 重新进入认购中列表...")
            if ID_BACK_BTN in xml:
                safe_click(d, resource_id=ID_BACK_BTN, timeout=3)
                time.sleep(1.5)
            navigate_to_market(d)
            navigate_to_ipo_tab(d)

        for attempt in range(1, 3):
            logger.info("[IPO预演] 点击认购中 Tab（第%d次尝试）...", attempt)
            clicked = safe_click(d, resource_id=ID_SUBSCRIBE_TAB, text="认购中", timeout=5)
            if not clicked:
                clicked = _click_text_node_center(d, ID_SUBSCRIBE_TAB, "认购中", timeout=3)
            if not clicked:
                logger.error("[IPO预演] 未找到认购中 Tab")
                return False
            time.sleep(2.5)

            xml = _current_xml(d)
            if _is_in_subscribing_list(xml):
                _reset_subscribing_list_view(d)
                return True

        logger.error("[IPO预演] 已点击认购中 Tab，但未成功切到认购中列表")
        return False

    stock_name = "未知股票"
    price = 0.0
    try:
        current_xml = _current_xml(d)
        if _is_in_subscribing_list(current_xml):
            logger.info("[IPO预演] 当前已在认购中列表，直接继续...")
            _reset_subscribing_list_view(d)
        else:
            navigate_to_market(d)
            navigate_to_ipo_tab(d)
            if not ensure_subscribing_list(force_reenter=False):
                return preview_result("未找到认购中 Tab")

        target_found = False
        target_click = None
        target_code_norm = _normalize_stock_code(stock_code)

        for attempt in range(1, 4):
            logger.info("[IPO预演] 搜索股票 %s（第%d次尝试）", stock_code, attempt)
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)

            for item in root.iter():
                if item.attrib.get("resource-id") != ID_STOCK_ITEM:
                    continue

                item_name = ""
                item_symbol = ""
                for child in item.iter():
                    rid = child.attrib.get("resource-id", "")
                    txt = child.attrib.get("text", "")
                    if rid == ID_STOCK_NAME and not item_name:
                        item_name = txt
                    elif rid == ID_STOCK_SYMBOL and not item_symbol:
                        item_symbol = txt

                symbol_norm = _normalize_stock_code(item_symbol)
                if target_code_norm and symbol_norm and target_code_norm == symbol_norm:
                    target_found = True
                    stock_name = item_name or "未知股票"
                    bounds = item.attrib.get("bounds", "")
                    if bounds:
                        parts = bounds.replace("[", "").replace("]", ",").split(",")
                        if len(parts) >= 4:
                            target_click = ((int(parts[0]) + int(parts[2])) // 2, (int(parts[1]) + int(parts[3])) // 2)
                    price = _parse_price_from_xml(item, prefer_highest=True)
                    break

            if target_found:
                break

            _swipe_with_container_bounds(d, ID_SUBSCRIBING_CONTAINER, (540, 1000, 540, 400), duration=0.3)
            time.sleep(2)

        if not target_found:
            return preview_result("未找到目标股票", price_source="page" if price > 0 else "unknown")
        if not target_click:
            return preview_result("未解析到目标股票坐标", price_source="page" if price > 0 else "unknown")

        d.click(target_click[0], target_click[1])
        time.sleep(2)
        if not wait_for(d, resourceId=ID_TRADE_BTN, timeout=5):
            return preview_result("进入详情后未找到立即认购按钮", price_source="page" if price > 0 else "unknown")

        detail_price = _parse_price_from_xml(ET.fromstring(d.dump_hierarchy()), prefer_highest=True)
        if detail_price > 0:
            price = detail_price

        price_source = "page"
        if price <= 0:
            price = parse_stock_price(d)
            price_source = "page-fallback" if price > 0 else "default"
        if price <= 0:
            price = 10.0

        effective_cash = max(float(cash or 0.0) - 100.0, 0.0)
        max_by_cash = int(effective_cash * 10 / price) if price > 0 else 0
        calculated_qty = calculate_optimal_quantity(d, cash, price, str(target_qty_limit or "max"))
        return preview_result(
            "预演完成（只计算，不提交）" if calculated_qty > 0 else "余额不足或数量不可申购",
            ok=calculated_qty > 0,
            calculated_qty=calculated_qty,
            max_by_cash=max_by_cash,
            price_source=price_source,
        )
    except Exception as exc:
        logger.error("[IPO预演] 预演异常: %s", exc)
        return preview_result(f"异常: {exc}")
    finally:
        _return_from_ipo_detail(d)


def _parse_price_value(text: str, prefer_highest: bool = False) -> float:
    values = [float(v) for v in re.findall(r'\d+\.?\d*', text or "")]
    if not values:
        return 0.0
    return max(values) if prefer_highest else values[0]


def _parse_price_from_xml(root, prefer_highest: bool = False) -> float:
    """从 XML 树中解析招股价。详情页优先取实际价，列表区间价可按需取上限。"""
    offer_price = 0.0
    issue_price = 0.0
    for node in root.iter():
        rid = node.attrib.get("resource-id")
        txt = node.attrib.get("text", "")
        if rid == ID_OFFER_PRICE and not offer_price:
            offer_price = _parse_price_value(txt, prefer_highest=True)
        elif rid == ID_ISSUE_PRICE and not issue_price:
            issue_price = _parse_price_value(txt, prefer_highest=prefer_highest)
        if offer_price > 0:
            return offer_price
    return issue_price


def parse_stock_price(d) -> float:
    """解析股票招股价（兼容旧接口）"""
    try:
        logger.info("[IPO认购] 解析招股价...")
        xml = d.dump_hierarchy()
        root = ET.fromstring(xml)
        price = _parse_price_from_xml(root)
        if price > 0:
            logger.info("[IPO认购] 解析到招股价: %.2f", price)
            return price
        logger.warning("[IPO认购] 未找到招股价元素")
        return 0.0
    except Exception as e:
        logger.error("[IPO认购] 解析招股价失败: %s", e)
        return 0.0


def _select_quantity_from_sheet(d, target_qty: int) -> int:
    """
    从底部弹窗中选择认购数量。
    规则：
    1. 文本必须完全匹配目标数量，避免 400 误点到 40000；
    2. 若当前可视区已命中，立即点击，不再继续下滑；
    3. 若滑到底才发现目标更靠上，允许反向回滑；
    4. 若回滑过头导致弹窗关闭，则重新打开后继续找。
    """
    try:
        logger.info("[IPO认购] 弹窗选数量: 目标=%d", target_qty)

        def parse_bounds(bounds_text: str):
            vals = bounds_text.replace("[", "").replace("]", ",").split(",")
            if len(vals) < 4:
                return None
            try:
                return [int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])]
            except Exception:
                return None

        def collect_visible_options():
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)
            options = []
            for node in root.iter():
                if node.attrib.get("resource-id") != ID_QTY_QUANTITY:
                    continue
                qty_text = (node.attrib.get("text", "") or "").replace(",", "").strip()
                if not qty_text.isdigit():
                    continue
                qty = int(qty_text)
                bounds = parse_bounds(node.attrib.get("bounds", ""))
                if not bounds:
                    continue
                options.append({"qty": qty, "text": qty_text, "bounds": bounds})
            list_bounds = _get_bounds_from_xml(xml, ID_QTY_LIST)
            sheet_bounds = _get_bounds_from_xml(xml, ID_QTY_SHEET)
            return options, list_bounds or sheet_bounds

        def swipe_in_qty_list(container_bounds, reverse: bool = False):
            if not container_bounds:
                return False
            left, top, right, bottom = container_bounds
            cx = (left + right) // 2
            upward_start = bottom - max(90, (bottom - top) // 6)
            upward_end = top + max(160, (bottom - top) // 3)
            downward_start = top + max(160, (bottom - top) // 3)
            downward_end = bottom - max(90, (bottom - top) // 6)
            if reverse:
                d.swipe(cx, downward_start, cx, downward_end, duration=0.22)
            else:
                d.swipe(cx, upward_start, cx, upward_end, duration=0.22)
            return True

        def reopen_qty_sheet_if_needed():
            xml = d.dump_hierarchy()
            if ID_QTY_LIST in xml or ID_QTY_SHEET in xml:
                return True
            logger.info("[IPO认购] 数量弹窗疑似关闭，重新打开后继续定位")
            if safe_click(d, resource_id=ID_QTY_SELECTOR, text="请选择", timeout=3):
                time.sleep(1.5)
                xml = d.dump_hierarchy()
                return ID_QTY_LIST in xml or ID_QTY_SHEET in xml
            return False

        target_text = str(target_qty)
        seen_qtys = set()
        last_visible_signature = None
        same_page_rounds = 0
        direction = "down"

        def click_qty_value(qty_value: int) -> int:
            qty_text = str(qty_value)
            if safe_click(d, resource_id=ID_QTY_QUANTITY, text=qty_text, timeout=1):
                logger.info("[IPO认购] 已选数量: %s (目标: %s)", qty_text, target_text)
                time.sleep(1)
                return qty_value
            visible_options, _ = collect_visible_options()
            target_item = next((item for item in visible_options if item["text"] == qty_text), None)
            if not target_item:
                return 0
            bounds = target_item["bounds"]
            cx = (bounds[0] + bounds[2]) // 2
            cy = (bounds[1] + bounds[3]) // 2
            d.click(cx, cy)
            logger.info("[IPO认购] 已选数量: %s (目标: %s)", qty_text, target_text)
            time.sleep(1)
            return qty_value

        for _ in range(18):
            if not reopen_qty_sheet_if_needed():
                break

            exact_selected_qty = click_qty_value(target_qty)
            if exact_selected_qty:
                return exact_selected_qty

            visible_options, container_bounds = collect_visible_options()
            if not visible_options:
                if not swipe_in_qty_list(container_bounds, reverse=False):
                    break
                time.sleep(0.8)
                continue

            current_qtys = sorted(item["qty"] for item in visible_options)
            for qty in current_qtys:
                seen_qtys.add(qty)

            fallback_candidates = [qty for qty in current_qtys if qty <= target_qty]
            first_larger_qty = next((qty for qty in current_qtys if qty > target_qty), None)
            if first_larger_qty is not None and fallback_candidates:
                fallback_qty = max(fallback_candidates)
                logger.info("[IPO认购] 当前已出现首个大于目标的档位 %s，立即回退选择 %s", first_larger_qty, fallback_qty)
                fallback_selected_qty = click_qty_value(fallback_qty)
                if fallback_selected_qty:
                    return fallback_selected_qty

            current_qtys = sorted(item["qty"] for item in visible_options)
            visible_signature = tuple(current_qtys)
            if visible_signature == last_visible_signature:
                same_page_rounds += 1
            else:
                same_page_rounds = 0
                last_visible_signature = visible_signature

            current_min = current_qtys[0]
            current_max = current_qtys[-1]

            if target_qty < current_min:
                direction = "up"
            elif target_qty > current_max:
                direction = "down"
            elif target_qty in seen_qtys:
                direction = "up"
            elif same_page_rounds >= 1 and direction == "down":
                direction = "up"
            elif same_page_rounds >= 2 and direction == "up":
                if reopen_qty_sheet_if_needed():
                    direction = "down"
                    last_visible_signature = None
                    same_page_rounds = 0
                    time.sleep(0.8)
                    continue
                break

            moved = swipe_in_qty_list(container_bounds, reverse=(direction == "up"))
            if not moved:
                break
            time.sleep(0.8)

        discovered = sorted(seen_qtys)
        logger.error("[IPO认购] 未能在弹窗中完全匹配到目标数量: %s，已见档位: %s", target_text, discovered)
        return 0
    except Exception as e:
        logger.error("[IPO认购] 选择数量异常: %s", e)
        return 0


def _close_bottom_sheet(d):
    """关闭底部弹窗（点击弹窗外侧区域或返回键）"""
    try:
        d.press("back")
        time.sleep(1)
    except Exception:
        pass


def calculate_optimal_quantity(d, cash: float, price: float, target_qty_limit: str) -> int:
    """计算认购数量；固定数量不够买时直接失败，不自动降档。"""
    if price <= 0:
        price = parse_stock_price(d)
        if price <= 0:
            logger.warning("[IPO认购] 使用默认价格 10.0")
            price = 10.0

    handling_fee = 100.0
    effective_cash = max(0, cash - handling_fee)
    max_by_cash = int(effective_cash * 10 / price) if price > 0 else 0

    if target_qty_limit != "max" and target_qty_limit.isdigit():
        user_limit = int(target_qty_limit)
        if user_limit > max_by_cash:
            logger.warning("[IPO认购] 余额不足：目标数量 %d，当前最多可认购 %d", user_limit, max_by_cash)
            return 0
        optimal_qty = user_limit
    else:
        optimal_qty = max_by_cash

    logger.info("[IPO认购] 现金: %.2f, 价格: %.2f, 最大可认购: %d, 用户限制: %s, 最终选择: %d",
               cash, price, max_by_cash, target_qty_limit, optimal_qty)

    return max(0, optimal_qty)


def cancel_ipo_orders(d, target_stocks: list) -> list:
    """
    取消新股认购流程（实际 App 路径）:
      市场 → 新股 → 认购记录 → 「认购」Tab → 找目标股票代码 → 点击进入
      → 点「取消」按钮 → 确认弹窗点「取消」→ 返回列表继续下一只
    """
    results = []
    logger.info("[IPO取消] 目标股票: %s", target_stocks)

    def norm_code(v):
        return ''.join(ch for ch in (v or '') if ch.isdigit())

    def ensure_subscription_record_list(force_reenter: bool = False) -> bool:
        xml = _current_xml(d)
        if _is_in_subscription_record_list(xml):
            logger.info("[IPO取消] 当前已在认购记录列表，先回滑到顶部再执行取消")
            _restore_list_to_top(d, ID_ORDER_SUBS_LIST)
            return True

        if force_reenter:
            logger.info("[IPO取消] 重新进入认购记录列表...")
            safe_click(d, resource_id=ID_BACK_BTN, timeout=3)
            time.sleep(1.5)

        navigate_to_market(d)
        navigate_to_ipo_tab(d)

        if not safe_click(d, resource_id=ID_ORDER_RECORD, text="认购记录", timeout=10):
            logger.error("[IPO取消] 未找到认购记录Tab")
            return False
        time.sleep(2)

        if not safe_click(d, resource_id=ID_RECORDS_TAB, text="认购", timeout=10):
            logger.error("[IPO取消] 未找到认购Tab")
            return False
        time.sleep(2)

        xml = _current_xml(d)
        if not _is_in_subscription_record_list(xml):
            logger.error("[IPO取消] 已点击认购Tab，但未成功切到认购列表")
            return False
        return True

    try:
        if not ensure_subscription_record_list(force_reenter=False):
            return results

        for stock_code in target_stocks:
            code_norm = norm_code(stock_code)
            logger.info("[IPO取消] 处理: %s (归一化: %s)", stock_code, code_norm)

            try:
                cancelled = False

                for search_round in range(1, 4):
                    xml = d.dump_hierarchy()
                    root = ET.fromstring(xml)

                    def parse_bounds(bounds_text: str):
                        vals = bounds_text.replace("[", "").replace("]", ",").split(",")
                        if len(vals) < 4:
                            return None
                        try:
                            return [int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])]
                        except Exception:
                            return None

                    row_candidates = []
                    tolerance = 80
                    for node in root.iter():
                        rid = node.attrib.get("resource-id")
                        if rid not in {ID_IPO_ITEM_CODE, ID_IPO_ITEM_STATUS}:
                            continue
                        bounds = parse_bounds(node.attrib.get("bounds", ""))
                        if not bounds:
                            continue
                        center_y = (bounds[1] + bounds[3]) // 2
                        target_row = None
                        for row in row_candidates:
                            if abs(row["center_y"] - center_y) <= tolerance:
                                target_row = row
                                break
                        if target_row is None:
                            target_row = {"center_y": center_y, "code": "", "status": "", "bounds": bounds}
                            row_candidates.append(target_row)
                        else:
                            target_row["center_y"] = int((target_row["center_y"] + center_y) / 2)
                        if rid == ID_IPO_ITEM_CODE:
                            target_row["code"] = node.attrib.get("text", "")
                            target_row["bounds"] = bounds
                        elif rid == ID_IPO_ITEM_STATUS:
                            target_row["status"] = (node.attrib.get("text", "") or "").strip()

                    matched_candidates = [
                        {
                            "bounds": row["bounds"],
                            "status": row["status"],
                            "gap": 0,
                        }
                        for row in row_candidates
                        if norm_code(row["code"]) == code_norm
                    ]

                    active_candidate = next(
                        (
                            item for item in matched_candidates
                            if not any(flag in item["status"] for flag in _SKIP_STATUSES)
                        ),
                        None,
                    )

                    if active_candidate is None and matched_candidates:
                        status_text = matched_candidates[0]["status"] or "已取消"
                        logger.info("[IPO取消] %s 当前状态为「%s」，跳过重复取消", stock_code, status_text)
                        cancelled = True
                        results.append({"代码": stock_code, "状态": status_text, "成功": True})
                        break

                    if active_candidate is None:
                        # 没找到，滑动一下再试
                        _swipe_with_container_bounds(d, ID_ORDER_SUBS_LIST, (540, 1200, 540, 700), duration=0.3)
                        time.sleep(2)
                        continue

                    # 点击该行进入详情
                    b = active_candidate["bounds"]
                    cx = (int(b[0]) + int(b[2])) // 2
                    cy = (int(b[1]) + int(b[3])) // 2
                    d.click(cx, cy)
                    time.sleep(2)

                    # 点「取消」按钮
                    if safe_click(d, resource_id=ID_WITHDRAW_BTN, text="取消", timeout=8):
                        time.sleep(2)
                        # 确认弹窗中点「取消」
                        if safe_click(d, resource_id=ID_WITHDRAW_CONFIRM, text="取消", timeout=8):
                            time.sleep(2)
                            cancelled = True
                            results.append({"代码": stock_code, "状态": "已取消", "成功": True})
                            logger.info("[IPO取消] %s 已取消 ✓", stock_code)
                        else:
                            results.append({"代码": stock_code, "状态": "确认取消失败", "成功": False})
                    else:
                        results.append({"代码": stock_code, "状态": "未找到取消按钮", "成功": False})

                    break  # 不管成功失败，结束这只的查找

                if not cancelled and len([r for r in results if r["代码"] == stock_code]) == 0:
                    results.append({"代码": stock_code, "状态": "未找到目标股票", "成功": False})

                # 取消后通常会自动回到认购记录列表；若没有回到列表，则兜底返回上级后重进
                time.sleep(1)
                xml = _current_xml(d)
                if _is_in_subscription_record_list(xml):
                    logger.info("[IPO取消] 当前已回到认购记录列表，继续下一只")
                else:
                    logger.warning("[IPO取消] 当前未在认购记录列表，先尝试返回上级")
                    safe_click(d, resource_id=ID_BACK_BTN, timeout=5)
                    time.sleep(2)
                    xml = _current_xml(d)
                    if _is_in_subscription_record_list(xml):
                        logger.info("[IPO取消] 返回后已回到认购记录列表")
                    elif not ensure_subscription_record_list(force_reenter=True):
                        logger.error("[IPO取消] 无法重新进入认购记录列表，后续取消终止")
                        return results

            except Exception as e:
                logger.error("[IPO取消] %s 异常: %s", stock_code, e)
                results.append({"代码": stock_code, "状态": f"异常: {str(e)[:20]}", "成功": False})
                time.sleep(1)
                if not ensure_subscription_record_list(force_reenter=True):
                    logger.error("[IPO取消] 异常后无法恢复到认购记录列表，后续取消终止")
                    return results

        logger.info("[IPO取消] 全部完成，共处理 %d 只", len(results))
        return results

    except Exception as e:
        logger.error("[IPO取消] 流程异常: %s", e)
        results.append({"代码": "", "状态": f"流程异常: {str(e)[:20]}", "成功": False})
        return results
