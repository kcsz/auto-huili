"""
工具函数模块 - 通用工具函数
"""

import time
import requests
from .config import CODE_API_URL, get_logger, random_sleep

logger = get_logger("device")


def wait_for(d, timeout: int = 15, **kwargs) -> bool:
    """
    等待某个元素出现，超时返回 False。
    使用 dump_hierarchy() + Python XML 解析轮询，
    完全避免 UiAutomator Java 端递归导致的 StackOverflowError。
    支持 resourceId、text，或两者组合匹配。
    """
    import xml.etree.ElementTree as ET
    resource_id = kwargs.get("resourceId", "")
    text = kwargs.get("text", "")
    if not resource_id and not text:
        return False

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)
            for node in root.iter():
                node_resource_id = node.attrib.get("resource-id", "")
                node_text = node.attrib.get("text", "")

                if resource_id and node_resource_id != resource_id:
                    continue
                if text and text not in node_text:
                    continue
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def xml_get_text(xml: str, resource_id: str) -> str:
    """从 XML 中按 resourceId 取文本，避开递归，安全且稳定。"""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(xml)
        for node in root.iter():
            if node.attrib.get("resource-id") == resource_id:
                return node.attrib.get("text", "")
    except Exception:
        pass
    return ""


def safe_click(d, resource_id: str = "", text: str = "", timeout: int = 5) -> bool:
    """
    【防崩溃点击】通过本地 XML 解析查找元素并点击坐标。
    完全避开 d(resourceId=...).click() 导致的 StackOverflowError。
    """
    random_sleep() # 注入随机延迟
    import xml.etree.ElementTree as ET
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)
            for node in root.iter():
                res_id = node.attrib.get("resource-id", "")
                node_text = node.attrib.get("text", "")
                
                match = False
                if resource_id and res_id == resource_id:
                    # 如果提供了 stock_code 且 text 中包含它 (IPO 列表专用)
                    if text and text not in node_text: continue
                    match = True
                elif text and text in node_text:
                    match = True
                
                if match:
                    # 解析 bounds: [x,y][x,y]
                    b = node.attrib.get("bounds").replace("[", "").replace("]", ",").split(",")
                    x = (int(b[0]) + int(b[2])) // 2
                    y = (int(b[1]) + int(b[3])) // 2
                    d.click(x, y)
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


def get_2fa_code(username: str) -> str:
    """
    从本地接口获取指定账户的 2FA 验证码。
    接口格式: {"codes": {"0": {"Alice": "123456"}, "1": {"Bob": "234567"}}}
    key 是对方系统的实例编号，与本地模拟器无关，遍历所有实例组查找账户。
    """
    try:
        resp = requests.get(CODE_API_URL, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            raise ValueError("接口返回 success=false")
        # 遍历所有实例组，按账户名查找
        code = None
        for instance_accounts in data.get("codes", {}).values():
            if username in instance_accounts:
                code = instance_accounts[username]
                break
        if not code:
            raise ValueError(f"接口中找不到账户 {username} 的验证码")
        
        # 强制剥离验证码中的不可见字符
        code = str(code).strip()
        logger.info("[2FA] 验证码: %s  (账户: %s)", code, username)
        return code
    except Exception as e:
        logger.error("[2FA] 接口获取失败：%s", e)
        raise RuntimeError(f"2FA 验证码接口请求失败：{e}")
