from model.collector import (
    _reconcile_ipo_cancel_results,
    _reconcile_ipo_subscribe_results,
    _task_result_overall_success,
)


def test_reconcile_subscribe_result_uses_effective_order_as_success():
    results = [
        {
            "stock_code": "1236",
            "target_qty": "max",
            "result": ("深圳樂動機器人股份有限公司", "1236", 100000, 30.0, "0.00", "0.00", "提交失败", False),
        }
    ]
    orders = [
        {
            "代码": "1236",
            "名称": "深圳樂動機器人股份有限公司",
            "数量": "100000",
            "价格": "30.00",
            "总额": "$3,030,255",
            "手续费": "$88",
            "状态": "成功申请",
        }
    ]

    summary = _reconcile_ipo_subscribe_results(results, orders)

    assert summary == {"success_count": 1, "failed_count": 0, "confirmed_count": 1}
    assert results[0]["success"] is True
    assert results[0]["confirmed_by_record"] is True
    assert results[0]["result"][7] is True
    assert "申购记录确认成功" in results[0]["result"][6]
    assert results[0]["raw_result"][6] == "提交失败"


def test_reconcile_subscribe_result_ignores_cancelled_order():
    results = [
        {
            "stock_code": "1236",
            "target_qty": "max",
            "result": ("深圳樂動機器人股份有限公司", "1236", 100000, 30.0, "0.00", "0.00", "提交失败", False),
        }
    ]
    orders = [{"代码": "1236", "数量": "100000", "状态": "已取消"}]

    summary = _reconcile_ipo_subscribe_results(results, orders)

    assert summary == {"success_count": 0, "failed_count": 1, "confirmed_count": 0}
    assert results[0]["success"] is False
    assert results[0]["confirmed_by_record"] is False
    assert results[0]["result"][7] is False


def test_reconcile_cancel_result_collapses_success_and_later_navigation_error():
    raw_results = [
        {"代码": "1236", "状态": "已取消", "成功": True},
        {"代码": "1236", "状态": "异常: 无法找到底部「市场」导航", "成功": False},
    ]
    orders = [{"代码": "1236", "数量": "90000", "状态": "已取消"}]

    reconciled, summary = _reconcile_ipo_cancel_results(["1236"], raw_results, orders, True)

    assert summary == {
        "success_count": 1,
        "cancelled_count": 1,
        "noop_count": 0,
        "failed_count": 0,
        "confirmed_count": 1,
    }
    assert len(reconciled) == 1
    assert reconciled[0]["成功"] is True
    assert reconciled[0]["confirmed_by_record"] is True
    assert reconciled[0]["状态"] == "撤销记录确认成功"
    assert "无法找到底部" in reconciled[0]["原始状态"]


def test_reconcile_cancel_result_treats_absent_active_order_as_noop_after_post_check():
    raw_results = [{"代码": "1236", "状态": "未找到目标股票", "成功": False}]

    reconciled, summary = _reconcile_ipo_cancel_results(["1236"], raw_results, [], True)

    assert summary == {
        "success_count": 1,
        "cancelled_count": 0,
        "noop_count": 1,
        "failed_count": 0,
        "confirmed_count": 1,
    }
    assert reconciled[0]["成功"] is True
    assert reconciled[0]["no_action_needed"] is True
    assert reconciled[0]["状态"] == "无需撤销：未找到有效申购记录"


def test_reconcile_cancel_result_keeps_failure_when_active_order_remains():
    raw_results = [{"代码": "1236", "状态": "确认超时", "成功": False}]
    orders = [{"代码": "1236", "数量": "90000", "状态": "成功申请"}]

    reconciled, summary = _reconcile_ipo_cancel_results(["1236"], raw_results, orders, True)

    assert summary == {
        "success_count": 0,
        "cancelled_count": 0,
        "noop_count": 0,
        "failed_count": 1,
        "confirmed_count": 0,
    }
    assert reconciled[0]["成功"] is False
    assert reconciled[0]["状态"] == "确认超时"


def test_task_result_overall_success_respects_record_reconcile_failure():
    assert _task_result_overall_success({"overall_success": False, "failed_count": 1}) is False
    assert _task_result_overall_success({"overall_success": True, "failed_count": 0}) is True
    assert _task_result_overall_success({"task_type": "collect"}) is True
