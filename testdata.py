"""
Mock Data Generator 3.0 (Full Scenarios)
=========================================
全方位模拟：查仓底、申购、跳过、失败、历史曲线等。
用于验证网页端对不同「状态标签」的展示效果。
"""

import requests
import json
import sqlite3
import os
from datetime import datetime, timedelta

# 配置
URL = "http://127.0.0.1:5002/api/data"
DB_PATH = "data.db"
NOW_STR = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def get_past_date_str(days_ago):
    dt = datetime.now() - timedelta(days=days_ago)
    return dt.strftime("%Y-%m-%d %H:%M:%S")

def clear_db():
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("DELETE FROM records")
            conn.commit()
            conn.close()
            print("[清理] 数据库记录已重置。")
        except Exception as e:
            print(f"[清理] 失败: {e}")

def run():
    clear_db()
    print(f"\n[开始灌入场景数据] ...")

    scenarios = []

    # 1. 正常全量 (Normal Full)
    scenarios.append({
        "账户编号": "NORMAL_001",
        "采集时间": NOW_STR,
        "数据状态": "正常",
        "昨日结存": "500,000.00",
        "资产净值": "520,000.00",
        "可用现金": "20,000.00",
        "证券市值": "500,000.00",
        "持仓": [{"市场": "HK", "代码": "0700", "名称": "腾讯控股", "价格": "400.00", "数量": "1,000", "总额": "400,000.00"}],
        "新股认购记录": [{"名称": "赤子城", "代码": "2692", "数量": "10k", "金额": "88k", "状态": "已確認"}]
    })

    # 2. 已跳过仓底 (Skipped Position)
    # 模拟用户在 Excel 填了 0，网页应显示灰色的 "已跳过"
    scenarios.append({
        "账户编号": "SKIP_POS_002",
        "采集时间": NOW_STR,
        "数据状态": "已跳过仓底采集",
        "昨日结存": "已跳过",
        "资产净值": "已跳过",
        "可用现金": "已跳过",
        "证券市值": "已跳过",
        "持仓": [],
        "新股认购记录": [{"名称": "中签新股", "代码": "1234", "数量": "1k", "金额": "10k", "状态": "持仓中"}]
    })

    # 3. 采集失败 (Failed Collection)
    # 模拟 report_failed_data 上报的红色 "失败" 标签
    scenarios.append({
        "账户编号": "FAILED_LOGIN_003",
        "采集时间": NOW_STR,
        "数据状态": "⚠ 登录失败: 验证码过期",
        "昨日结存": "失败(登录超时)",
        "资产净值": "失败(登录超时)",
        "可用现金": "失败(登录超时)",
        "持仓": []
    })

    # 4. 未采集状态 (Not Collected yet)
    # 模拟任务排队中或初始创建状态
    scenarios.append({
        "账户编号": "WAITING_004",
        "采集时间": NOW_STR,
        "数据状态": "等待中",
        "资产净值": "未采集",
        "可用现金": "未采集"
    })

    # 5. 账户真的没钱 (Real Zero)
    # 验证真实 0.00 与占位符的区别
    scenarios.append({
        "账户编号": "EMPTY_ACCT_005",
        "采集时间": NOW_STR,
        "数据状态": "正常",
        "昨日结存": "0.00",
        "资产净值": "0.00",
        "可用现金": "0.00",
        "证券市值": "0.00"
    })

    # 6. 曲线账户 ( VIP_CHART ) 
    # 模拟过去 10 天资产稳步提升
    print("[历史模拟] 为 VIP_CHART 生成 10 天历史...")
    for i in range(10, -1, -1):
        scenarios.append({
            "账户编号": "VIP_CHART",
            "采集时间": get_past_date_str(i),
            "数据状态": "正常",
            "资产净值": f"{100000 + (10-i)*2000:,.2f}",
            "可用现金": "10,000.00",
            "持仓": []
        })

    # 7. 断层账户 ( GAP_ACCOUNT )
    # 模拟前天查了，昨天跳过，今天查了
    print("[历史模拟] 为 GAP_ACCOUNT 生成断层记录...")
    scenarios.append({
        "账户编号": "GAP_ACCOUNT", "采集时间": get_past_date_str(2),
        "数据状态": "正常", "资产净值": "88,000.00", "可用现金": "5,000.00"
    })
    scenarios.append({
        "账户编号": "GAP_ACCOUNT", "采集时间": get_past_date_str(1),
        "数据状态": "已跳过", "资产净值": "已跳过", "可用现金": "已跳过"
    })
    scenarios.append({
        "账户编号": "GAP_ACCOUNT", "采集时间": NOW_STR,
        "数据状态": "正常", "资产净值": "92,000.00", "可用现金": "8,000.00"
    })

    # 统一上报
    for data in scenarios:
        requests.post(URL, json=data)

    print("\n[完成] 3.0 全场景测试数据已注入。")
    print("场景覆盖：正常、已跳过(灰)、失败(红)、未采集、真零点、增长曲线、数据断层。")

if __name__ == "__main__":
    run()
