"""
查仓底模块 - 导航和读取持仓数据（新版 App）

流程：
  1. 点击底部导航「交易」Tab
  2. 检测数据是否被隐藏，若隐藏则点击显示/隐藏切换按钮
  3. 读取账户名、投资组合总值、总现金结余
  4. 向下滑动，解析持仓列表（无持仓时记录空列表）
"""

import time
import xml.etree.ElementTree as ET
from datetime import datetime

from .config import get_logger, random_sleep
from .elements import (
    ID_NAV_TITLE_ITEM,
    ID_NAV_TRADE_TEXT,
    ID_HIDE_SHOW_BTN,
    ID_TRADE_POSITION_TABS,
    TRADE_TAB_POSITION_TEXT,
    ID_TRADE_SCREEN_TABS,
    TRADE_TAB_STOCK_TEXT,
    TRADE_TAB_DARK_TEXT,
    ID_ACCOUNT_NO,
    ID_ACCOUNT_NO_ALT,
    ID_PORTFOLIO_VAL,
    ID_CASH_BALANCE,
    ID_NO_POSITION,
    ID_HOLDING_NAME,
    ID_HOLDING_SYMBOL,
    ID_HOLDING_FIRST_BAR,
    ID_HOLDING_SECOND_BAR,
    ID_HOLDING_THIRD_BAR,
    ID_HOLDING_METRIC_TITLE,
    ID_HOLDING_METRIC_CONTENT,
    ID_HOLDING_CONTAINER,
    ID_DARK_HOLDING_CONTAINER,
    ID_REFRESH_BTN,
    ID_POSITION_BTN,
    ID_AD_CLOSE_BTN,
    ID_AD_CLOSE_BTN_OLD,
    ID_BACK_BTN,
    ID_ORDER_SUBS_LIST,
    ID_ORDER_RECORD,
    ID_RECORDS_TAB,
    ID_IPo_TAB_NEW,
)
from .utils import wait_for, safe_click, xml_get_text

logger = get_logger("position")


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


def _swipe_with_container_bounds(d, container_id: str, fallback: tuple[int, int, int, int], duration: float = 0.4, reverse: bool = False) -> None:
    xml = d.dump_hierarchy()
    bounds = _get_bounds_from_xml(xml, container_id)
    if bounds:
        left, top, right, bottom = bounds
        cx = (left + right) // 2
        low_y = bottom - max(80, (bottom - top) // 5)
        high_y = top + max(120, (bottom - top) // 4)
        if reverse:
            d.swipe(cx, high_y, cx, low_y, duration=duration)
        else:
            d.swipe(cx, low_y, cx, high_y, duration=duration)
        return
    if reverse:
        x1, y1, x2, y2 = fallback
        d.swipe(x2, y2, x1, y1, duration=duration)
        return
    d.swipe(*fallback, duration=duration)


# ─── 导航 ──────────────────────────────────────────────────

def navigate_to_position(d):
    """点击底部导航「交易」Tab，进入交易/仓底页面。"""
    logger.info("[导航] 点击底部导航「交易」...")

    # 只通过底部导航的 resource-id + text 精确点击，避免误点页面内其他「交易」按钮
    if not safe_click(d, resource_id=ID_NAV_TITLE_ITEM, text=ID_NAV_TRADE_TEXT, timeout=10):
        xml = d.dump_hierarchy()
        if ID_AD_CLOSE_BTN in xml or ID_AD_CLOSE_BTN_OLD in xml:
            logger.info("[导航] 检测到广告遮罩挡住交易按钮，先尝试关闭...")
            safe_click(d, resource_id=ID_AD_CLOSE_BTN, timeout=2) or safe_click(d, resource_id=ID_AD_CLOSE_BTN_OLD, timeout=2)
            time.sleep(1.5)
        elif safe_click(d, text="跳过", timeout=1) or safe_click(d, text="跳過", timeout=1) or safe_click(d, text="关闭", timeout=1) or safe_click(d, text="關閉", timeout=1):
            logger.info("[导航] 检测到通用遮罩按钮，已尝试关闭")
            time.sleep(1.5)

        if not safe_click(d, resource_id=ID_NAV_TITLE_ITEM, text=ID_NAV_TRADE_TEXT, timeout=5):
            logger.error("[导航] 未找到底部「交易」按钮")
            raise RuntimeError("导航失败：无法定位底部「交易」Tab")

    time.sleep(2)
    logger.info("[导航] 已进入交易界面，先点击「股票」再点「持仓」Tab 确保页签正确...")
    try:
        switch_trade_tab(d, TRADE_TAB_STOCK_TEXT)
        time.sleep(1)
        _ensure_position_tab_visible(d)
        switch_trade_tab(d, TRADE_TAB_POSITION_TEXT, container_id=ID_TRADE_POSITION_TABS, click_times=2)
        time.sleep(1)
    except Exception as e:
        logger.warning("[导航] 切换到「股票 -> 持仓」失败，继续后续流程: %s", e)
    logger.info("[导航] 已进入交易界面 [ok]")


# ─── 数据可见性检测 ──────────────────────────────────────────

def _is_data_hidden(xml: str) -> bool:
    """
    判断交易页面数据是否处于隐藏状态。
    判断依据：
      - 账户名/组合值为空
      - 全为 * 号或 0（如 "****" / "00000"）
      - 账户名为 "0000000" 等纯零格式
    """
    account = xml_get_text(xml, ID_ACCOUNT_NO)
    portfolio = xml_get_text(xml, ID_PORTFOLIO_VAL)
    
    # 空值判断
    if not account and not portfolio:
        return True
    
    # 全星号或全零判断
    def _is_masked(s: str) -> bool:
        if not s:
            return True
        s_clean = s.replace(",", "").replace(" ", "")
        if not s_clean:
            return True
        return all(c in "*0" for c in s_clean)
    
    if _is_masked(account) and _is_masked(portfolio):
        return True
    
    return False


def _ensure_data_visible(d):
    """若数据被隐藏，点击隐藏/显示切换按钮使其显现。"""
    xml = d.dump_hierarchy()
    if _is_data_hidden(xml):
        logger.info("[数据] 检测到数据已隐藏，点击显示按钮...")
        if safe_click(d, resource_id=ID_HIDE_SHOW_BTN, timeout=5):
            time.sleep(1.5)
            logger.info("[数据] 已切换为显示状态 [ok]")
        else:
            logger.warning("[数据] 未找到隐藏/显示切换按钮，继续尝试读取")


def _ensure_position_tab_visible(d):
    """若当前停在暗盘且未显示持仓页签，先切到股票页尝试唤出持仓 Tab。"""
    xml = d.dump_hierarchy()
    has_position_tab = ID_TRADE_POSITION_TABS in xml and TRADE_TAB_POSITION_TEXT in xml
    if has_position_tab:
        return

    logger.info("[导航] 当前可能停留在暗盘页且未显示持仓Tab，先点击股票尝试恢复...")
    try:
        switch_trade_tab(d, TRADE_TAB_STOCK_TEXT)
        time.sleep(1)
    except Exception as e:
        logger.warning("[导航] 点击股票 Tab 失败，继续尝试读取: %s", e)


def _try_reveal_balance_by_swiping_up(d):
    """金额区域可能被下滑遮住，按持仓容器边界动态上滑后重试读取。"""
    logger.info("[数据] 当前可能下滑过深，尝试按容器边界上滑以重新显示余额区域...")
    try:
        _swipe_with_container_bounds(d, ID_HOLDING_CONTAINER, (540, 1200, 540, 700), duration=0.35, reverse=True)
        time.sleep(1)
    except Exception as e:
        logger.warning("[数据] 上滑恢复余额区域失败: %s", e)


def switch_trade_tab(d, tab_text: str, container_id: str = ID_TRADE_SCREEN_TABS, click_times: int = 1) -> None:
    """切换交易页 Tab，优先点 content-desc，其次点文本。"""
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)

            tab_container_found = False
            for node in root.iter():
                if node.attrib.get("resource-id") == container_id:
                    tab_container_found = True
                    break

            if not tab_container_found:
                time.sleep(0.5)
                continue

            for node in root.iter():
                content_desc = (node.attrib.get("content-desc") or "").strip()
                node_text = (node.attrib.get("text") or "").strip()
                bounds = node.attrib.get("bounds", "")
                clickable = node.attrib.get("clickable") == "true"
                focusable = node.attrib.get("focusable") == "true"

                if tab_text not in {content_desc, node_text}:
                    continue
                if not bounds:
                    continue
                if not (clickable or focusable):
                    continue

                b = bounds.replace("[", "").replace("]", ",").split(",")
                x = (int(b[0]) + int(b[2])) // 2
                y = (int(b[1]) + int(b[3])) // 2
                for _ in range(max(1, click_times)):
                    d.click(x, y)
                    time.sleep(0.6)
                return

            if safe_click(d, text=tab_text, timeout=1):
                for _ in range(max(1, click_times) - 1):
                    time.sleep(0.6)
                    safe_click(d, text=tab_text, timeout=1)
                time.sleep(1)
                return
        except Exception as e:
            logger.warning("[持仓] 切换 %s Tab 时解析失败: %s", tab_text, e)
        time.sleep(0.5)

    raise RuntimeError(f"切换持仓 Tab 失败：{tab_text}")


# ─── 持仓解析 ──────────────────────────────────────────────

def extract_holding_metric_template(xml_content: str) -> list:
    """从当前页面提取持仓指标模板。"""
    labels = []
    try:
        root = ET.fromstring(xml_content)
        for node in root.iter():
            res_id = node.attrib.get("resource-id", "")
            text = (node.attrib.get("text") or "").strip()
            if not text:
                continue
            if res_id == ID_HOLDING_FIRST_BAR:
                labels.extend([seg.strip() for seg in text.replace("\n", " ").split() if seg.strip()])
            elif res_id == ID_HOLDING_SECOND_BAR:
                labels.extend([seg.strip() for seg in text.replace("\n", " ").split() if seg.strip()])
            elif res_id == ID_HOLDING_THIRD_BAR:
                labels.extend(["盈亏比例", "盈亏"])
    except Exception as e:
        logger.warning("[持仓] 提取指标模板失败: %s", e)
    return labels


def parse_holdings(xml_content: str, metric_template: list | None = None) -> list:
    """解析新版持仓列表，按元素层级提取单条持仓，不依赖坐标。"""
    holdings = []
    try:
        root = ET.fromstring(xml_content)

        for node in root.iter():
            if node.attrib.get("resource-id") == ID_NO_POSITION:
                logger.info("[持仓] 检测到「无持仓」提示，持仓列表为空")
                return []

        template = list(metric_template or extract_holding_metric_template(xml_content))
        metric_ids = {ID_HOLDING_METRIC_TITLE, ID_HOLDING_METRIC_CONTENT}

        def subtree_has(node, target_ids: set[str]) -> bool:
            if node.attrib.get("resource-id") in target_ids:
                return True
            return any(subtree_has(child, target_ids) for child in list(node))

        def subtree_texts(node, target_ids: set[str]) -> list[str]:
            values = []
            for item in node.iter():
                if item.attrib.get("resource-id") not in target_ids:
                    continue
                text = (item.attrib.get("text") or "").strip()
                if text:
                    values.append(text)
            return values

        def node_text(node, res_id: str) -> str:
            for item in node.iter():
                if item.attrib.get("resource-id") != res_id:
                    continue
                text = (item.attrib.get("text") or "").strip()
                if text:
                    return text
            return ""

        def is_holding_candidate(node) -> bool:
            if node.attrib.get("resource-id") in {
                ID_HOLDING_FIRST_BAR,
                ID_HOLDING_SECOND_BAR,
                ID_HOLDING_THIRD_BAR,
            }:
                return False
            has_name = subtree_has(node, {ID_HOLDING_NAME})
            has_symbol = subtree_has(node, {ID_HOLDING_SYMBOL})
            has_metric = subtree_has(node, metric_ids)
            return has_name and has_symbol and has_metric

        def locate_holding_nodes(root_node):
            candidates = []
            for node in root_node.iter():
                if is_holding_candidate(node):
                    candidates.append(node)

            holding_nodes = []
            seen_keys = set()
            for node in candidates:
                if any(is_holding_candidate(child) for child in list(node)):
                    continue
                name = node_text(node, ID_HOLDING_NAME)
                symbol = node_text(node, ID_HOLDING_SYMBOL)
                if not name:
                    continue
                key = (name, symbol)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                holding_nodes.append(node)
            return holding_nodes

        def normalize_code(current: dict) -> None:
            code_display = (current.get("代码展示") or "").strip()
            if not code_display:
                return
            normalized = code_display.replace("HKEx", "HK")
            if ":" in normalized:
                market, code = normalized.split(":", 1)
                current["市场"] = market.strip() or current.get("市场", "")
                current["代码"] = code.strip()
            else:
                current["代码"] = normalized

        def assign_metric_values(current: dict, values: list[str]) -> None:
            for idx, label in enumerate(template):
                value = values[idx] if idx < len(values) else ""
                if label in {"数量", "持有"}:
                    current["数量"] = value
                elif label in {"市值", "总额"}:
                    current["总额"] = value
                elif label in {"现价", "价格"}:
                    current["价格"] = value
                elif label in {"平均价格", "均价"}:
                    current["均价"] = value
                elif label in {"盈亏比例", "P/L%", "涨跌幅"}:
                    current["盈亏比例"] = value
                elif label in {"盈亏", "P/L", "涨跌额"}:
                    current["盈亏"] = value

        for item_node in locate_holding_nodes(root):
            names = subtree_texts(item_node, {ID_HOLDING_NAME})
            symbols = subtree_texts(item_node, {ID_HOLDING_SYMBOL})
            metric_values = subtree_texts(item_node, metric_ids)

            if not names:
                continue

            current = {
                "名称": names[0],
                "代码展示": symbols[0] if symbols else "",
                "市场": "",
                "代码": "",
                "数量": "",
                "总额": "",
                "价格": "",
                "均价": "",
                "盈亏比例": "",
                "盈亏": "",
            }
            normalize_code(current)
            assign_metric_values(current, metric_values)
            holdings.append(current)

        logger.info("[持仓] 使用指标模板: %s", template)
        for item in holdings:
            logger.info("[持仓] 解析结果 %s | 数量=%s 市值=%s 现价=%s 均价=%s 盈亏比=%s 盈亏=%s",
                        item.get("名称", ""), item.get("数量", ""), item.get("总额", ""), item.get("价格", ""),
                        item.get("均价", ""), item.get("盈亏比例", ""), item.get("盈亏", ""))
    except Exception as e:
        logger.warning("[持仓] 解析持仓明细出错: %s", e)
    return holdings


# ─── 数据读取 ──────────────────────────────────────────────

def get_data(d) -> dict:
    """读取交易页面仓底数据（资金信息 + 股票/暗盘持仓）。"""
    logger.info("[数据] 开始读取仓底数据...")

    data = {
        "账户编号": "",
        "投资组合总值": "",
        "总现金结余": "",
        "资产净值": "",
        "可用现金": "",
        "持仓": [],
        "暗盘持仓": [],
        "采集时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    success = False
    for attempt in range(1, 4):
        _ensure_position_tab_visible(d)
        _ensure_data_visible(d)

        xml = d.dump_hierarchy()
        account_no = xml_get_text(xml, ID_ACCOUNT_NO) or xml_get_text(xml, ID_ACCOUNT_NO_ALT)
        portfolio = xml_get_text(xml, ID_PORTFOLIO_VAL)
        cash_balance = xml_get_text(xml, ID_CASH_BALANCE)
        if not cash_balance and not portfolio:
            _try_reveal_balance_by_swiping_up(d)
            xml = d.dump_hierarchy()
            account_no = xml_get_text(xml, ID_ACCOUNT_NO) or xml_get_text(xml, ID_ACCOUNT_NO_ALT)
            portfolio = xml_get_text(xml, ID_PORTFOLIO_VAL)
            cash_balance = xml_get_text(xml, ID_CASH_BALANCE)
        logger.info("[数据] 金额数据 - 账户: %s, 组合: %s, 现金: %s", account_no, portfolio, cash_balance)

        holdings_map = {}
        tab_containers = {
            TRADE_TAB_STOCK_TEXT: ID_HOLDING_CONTAINER,
            TRADE_TAB_DARK_TEXT: ID_DARK_HOLDING_CONTAINER,
        }
        for tab_text, field_name in ((TRADE_TAB_STOCK_TEXT, "持仓"), (TRADE_TAB_DARK_TEXT, "暗盘持仓")):
            try:
                switch_trade_tab(d, tab_text)
                time.sleep(0.8)
                top_xml = d.dump_hierarchy()
                metric_template = extract_holding_metric_template(top_xml)
                logger.info("[持仓] %s 指标模板: %s", tab_text, metric_template)
                _swipe_with_container_bounds(d, tab_containers.get(tab_text, ID_HOLDING_CONTAINER), (540, 1200, 540, 700), duration=0.4)
                time.sleep(1.5)
                tab_xml = d.dump_hierarchy()
                holdings_map[field_name] = parse_holdings(tab_xml, metric_template=metric_template)
                logger.info("[持仓] %s 共读取 %d 条", tab_text, len(holdings_map[field_name]))
            except Exception as e:
                logger.warning("[持仓] 读取 %s 失败: %s", tab_text, e)
                holdings_map[field_name] = []

        if not cash_balance and portfolio:
            cash_balance = portfolio
            logger.info("[数据] 检测到现金为空，回退使用资产净值作为总现金结余/可用现金: %s", cash_balance)

        data = {
            "账户编号": account_no,
            "投资组合总值": portfolio,
            "总现金结余": cash_balance,
            "资产净值": portfolio,
            "可用现金": cash_balance,
            "持仓": holdings_map.get("持仓", []),
            "暗盘持仓": holdings_map.get("暗盘持仓", []),
            "采集时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        if account_no and portfolio and not _is_data_hidden(xml):
            logger.info("[数据] 第 %d 次读取成功 [ok]", attempt)
            success = True
            break

        if attempt < 3:
            if attempt == 1:
                logger.warning("[数据] 第 %d 次数据不完整，尝试刷新...", attempt)
                safe_click(d, resource_id=ID_REFRESH_BTN)
                time.sleep(3)
            else:
                logger.warning("[数据] 第 %d 次仍为空，重新导航至交易页...", attempt)
                navigate_to_position(d)
                time.sleep(2)
        else:
            logger.warning("[数据] ⚠ 已达最大重试次数，上报现有数据")

    data["数据状态"] = "正常" if success else "⚠ 数据不完整"

    logger.info("[数据] 读取完成:")
    for k, v in data.items():
        if k not in {"持仓", "暗盘持仓"}:
            logger.info("  %s: %s", k, v)
    logger.info("  持仓: %d 条", len(data["持仓"]))
    logger.info("  暗盘持仓: %d 条", len(data["暗盘持仓"]))

    return data
