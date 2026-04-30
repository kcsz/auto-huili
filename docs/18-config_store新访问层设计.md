# config_store 新访问层设计

## 1. 目标

这份文档用于定义 `config_store.py` 下一阶段的访问层结构，目标是让数据访问层从当前的：

- 账号
- 设备
- 模板
- 任务实例

逐步升级为：

- 账号
- 设备
- 业务模板
- 任务批次
- 任务实例
- 任务步骤

核心变化是：

1. 模板不再主要围绕“绑定某个账户”
2. 批次成为用户发起业务操作的主对象
3. 实例继续承载单账号执行结果

## 2. 现状问题

当前 `config_store.py` 的任务模型更偏向：

- `task_templates`
  既像模板，又像账号默认动作配置
- `task_instances`
  直接承接用户操作和执行结果

这会导致两个问题：

1. 无法自然表达“所有账户一起执行某件事”
2. 页面和 API 只能直接操作实例，不利于业务层聚合展示

## 3. 新分层

建议把访问层按 6 组组织：

1. 账号访问
2. 设备访问
3. 模板访问
4. 批次访问
5. 实例访问
6. 步骤访问

## 4. 推荐函数分组

### 4.1 账号访问

保留现有函数：

- `list_accounts()`
- `get_account()`
- `create_account()`
- `update_account()`
- `delete_account()`

说明：

- 这组函数可继续沿用
- 与批次模型耦合较低

### 4.2 设备访问

保留现有函数：

- `list_devices()`
- `create_device()`
- `update_device()`
- `delete_device()`
- `force_reset_device_runtime()`

说明：

- 这组函数也基本可直接复用

### 4.3 模板访问

建议保留并逐步改造：

- `list_task_templates()`
- `create_task_template()`
- `update_task_template()`
- `delete_task_template()`

建议新增：

- `get_task_template(template_id: int) -> dict | None`
- `list_templates_by_type(template_type: str) -> list[dict]`
- `normalize_template_payload(payload: dict) -> dict`

改造目标：

- 输出中显式包含 `template_type`
- 输出中显式包含 `risk_level`
- 输出中显式包含 `scope_type`
- `config_json` 继续解析为 `config`

说明：

- 第一阶段可以保留 `account_id`
- 但新逻辑不再要求模板必须绑定账户

## 5. 批次访问

这是新访问层的核心。

建议新增：

- `list_task_batches(limit: int = 200) -> list[dict]`
- `get_task_batch(batch_id: int) -> dict | None`
- `create_task_batch(payload: dict) -> dict`
- `update_task_batch(batch_id: int, payload: dict) -> dict | None`
- `cancel_task_batch(batch_id: int) -> dict | None`
- `refresh_task_batch_summary(batch_id: int) -> dict | None`
- `list_batch_task_instances(batch_id: int) -> list[dict]`

### 5.1 `create_task_batch()`

职责：

- 创建一条业务批次
- 不负责直接展开所有实例

输入建议：

```json
{
  "batch_name": "批量申购 1609",
  "template_id": 3,
  "template_type": "ipo_subscribe",
  "target_scope": "all_accounts",
  "requested_by": "admin",
  "params": {
    "stock_code": "1609",
    "qty_mode": "max"
  }
}
```

输出建议：

- 返回标准批次对象

### 5.2 `refresh_task_batch_summary()`

职责：

- 统计某个批次下实例数量
- 更新 `summary_json`

建议聚合：

- `total`
- `queued`
- `running`
- `success`
- `failed`
- `cancelled`

这个函数后面会频繁被：

- API
- worker
- 页面详情

共同使用。

## 6. 实例访问

当前已有：

- `list_task_instances()`
- `get_task_instance()`
- `create_task_instance()`
- `mark_task_assigned()`
- `mark_task_running()`
- `mark_task_saving_result()`
- `mark_task_finished()`
- `retry_task_instance()`
- `requeue_task_instance()`
- `cancel_task_instance()`

建议改造点：

1. `create_task_instance()`
   增加支持：
   - `batch_id`
   - `params`

2. `list_task_instances()`
   增加可选过滤参数：
   - `batch_id`
   - `account_id`
   - `status`

3. `get_task_instance()`
   返回时保留：
   - `batch_id`
   - `params_json`

建议新增：

- `create_task_instances_for_batch(batch_id: int, account_ids: list[int], payload: dict) -> list[dict]`

### 6.1 `create_task_instances_for_batch()`

职责：

- 根据批次和账户列表
- 批量创建实例

输入建议：

```json
{
  "template_id": 3,
  "template_type": "ipo_subscribe",
  "priority": 100,
  "params": {
    "stock_code": "1609",
    "qty_mode": "max"
  }
}
```

输出建议：

- 返回新建实例列表

这会成为“批量任务”最关键的中间函数。

## 7. 步骤访问

当前已有：

- `append_task_step()`
- `list_task_steps()`

建议保持不变，先复用。

原因：

- 批次模型引入后，步骤仍然只属于具体实例
- 没必要现在再新增一套“批次步骤”

## 8. 运行时适配层

当前运行时依赖：

- `fetch_runtime_accounts()`
- `get_runtime_account()`

这两个函数仍然重要，但职责要收紧。

### 8.1 `fetch_runtime_accounts()`

建议用途：

- 兼容旧采集流程
- 兼容 Excel 回退逻辑

不建议继续作为新批次模型的主入口。

### 8.2 `get_runtime_account()`

建议用途：

- 给 worker 执行某个实例时读取账号、密码、设备、模板参数

后续建议扩展输入，使它更适合新模型：

- `get_runtime_account(account_id, template_id=None, task_instance_id=None)`

如果给了 `task_instance_id`，则优先取实例上的 `params_json`，再合并模板默认配置。

## 9. 推荐的调用链

新模型下，推荐调用链是：

1. 页面创建批次
2. API 调用 `create_task_batch()`
3. 服务层解析目标账户列表
4. 调用 `create_task_instances_for_batch()`
5. worker 轮询 `task_instances`
6. 实例执行完成后调用 `refresh_task_batch_summary()`

也就是：

`批次 -> 实例 -> 步骤 -> 汇总`

## 10. 第一阶段最小改造范围

为了降低风险，建议先只做这些：

1. 新增批次访问函数
2. 给实例函数补 `batch_id` 支持
3. 保留旧模板函数名，但扩展返回结构
4. 保留旧运行时函数，先不强拆

不建议第一阶段就做：

- 大规模重命名所有旧函数
- 一次性删除 `account_id`
- 一次性重写 worker 全流程

## 11. 推荐的代码组织方式

如果继续沿用单文件 `config_store.py`，建议至少按注释分区：

1. `# devices`
2. `# accounts`
3. `# task templates`
4. `# task batches`
5. `# task instances`
6. `# task steps`
7. `# runtime adapters`

如果后续复杂度继续上升，再考虑拆分成：

- `config_store_accounts.py`
- `config_store_templates.py`
- `config_store_batches.py`
- `config_store_tasks.py`

当前阶段还不一定要拆文件。

## 12. 下一步建议

完成这份访问层设计后，建议继续推进：

1. `config_store.py` 新函数签名草案
2. `server.py` 批次 API 草案
3. 前端批量任务页字段设计

如果继续按最小风险推进，优先做第 1 项。
