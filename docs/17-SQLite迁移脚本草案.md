# SQLite 迁移脚本草案

## 1. 目的

这份文档用于支持下一阶段的数据模型调整，目标是把当前“模板绑定账户”的模式逐步过渡到：

1. `task_templates`
   作为业务模板库
2. `task_batches`
   作为一次业务操作的批次
3. `task_instances`
   作为某个账户的一次实际执行

当前原则：

- 尽量保留旧表与旧数据
- 先做兼容迁移，不一次性推翻现有逻辑
- 允许前后端逐步切换到新模型

## 2. 迁移范围

本轮建议迁移 3 部分：

1. 为 `task_templates` 增加业务模板字段
2. 新增 `task_batches`
3. 为 `task_instances` 增加批次归属和执行参数字段

## 3. 风险提示

执行前建议先备份：

- `config.db`

建议备份文件名：

- `config.db.bak_YYYYMMDD_HHMMSS`

本草案按 SQLite 能力设计，但仍建议先在副本库验证。

## 4. 迁移脚本草案

### 4.1 事务与基础备份

```sql
PRAGMA foreign_keys = OFF;
BEGIN TRANSACTION;
```

### 4.2 扩展 `task_templates`

当前表中已经有：

- `id`
- `name`
- `account_id`
- `task_type`
- `config_json`
- `enabled`

为了兼容旧逻辑，不删除 `account_id`，只新增业务模板字段：

```sql
ALTER TABLE task_templates ADD COLUMN template_code TEXT;
ALTER TABLE task_templates ADD COLUMN template_type TEXT NOT NULL DEFAULT 'collect';
ALTER TABLE task_templates ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE task_templates ADD COLUMN risk_level TEXT NOT NULL DEFAULT 'low';
ALTER TABLE task_templates ADD COLUMN scope_type TEXT NOT NULL DEFAULT 'single_or_batch';
```

初始化模板类型：

```sql
UPDATE task_templates
SET template_type = CASE
    WHEN task_type IN ('ipo_subscribe', 'ipo_preview') THEN 'ipo_subscribe'
    WHEN task_type IN ('ipo_cancel', 'ipo_cancel_preview') THEN 'ipo_cancel'
    WHEN task_type = 'coupon_collect' THEN 'coupon_collect'
    WHEN task_type = 'grey_market_sell' THEN 'grey_market_sell'
    ELSE 'collect'
END
WHERE template_type IS NULL
   OR template_type = '';
```

初始化风险等级：

```sql
UPDATE task_templates
SET risk_level = CASE
    WHEN template_type IN ('ipo_subscribe', 'ipo_cancel', 'grey_market_sell') THEN 'high'
    ELSE 'low'
END
WHERE risk_level IS NULL
   OR risk_level = '';
```

初始化作用范围：

```sql
UPDATE task_templates
SET scope_type = 'single_or_batch'
WHERE scope_type IS NULL
   OR scope_type = '';
```

初始化模板编码：

```sql
UPDATE task_templates
SET template_code = LOWER(template_type) || '_' || id
WHERE template_code IS NULL
   OR template_code = '';
```

如果后续确认模板编码稳定，再补唯一索引：

```sql
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_templates_code
ON task_templates(template_code);
```

### 4.3 新增 `task_batches`

```sql
CREATE TABLE IF NOT EXISTS task_batches (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_name    TEXT NOT NULL,
    template_id   INTEGER,
    template_type TEXT NOT NULL,
    target_scope  TEXT NOT NULL DEFAULT 'single_account',
    status        TEXT NOT NULL DEFAULT 'queued',
    requested_by  TEXT NOT NULL DEFAULT 'system',
    params_json   TEXT NOT NULL DEFAULT '{}',
    summary_json  TEXT NOT NULL DEFAULT '{}',
    error_message TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at    TEXT,
    finished_at   TEXT,
    updated_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(template_id) REFERENCES task_templates(id)
);
```

建议索引：

```sql
CREATE INDEX IF NOT EXISTS idx_task_batches_status
ON task_batches(status);

CREATE INDEX IF NOT EXISTS idx_task_batches_template_id
ON task_batches(template_id);
```

### 4.4 扩展 `task_instances`

新增批次归属字段：

```sql
ALTER TABLE task_instances ADD COLUMN batch_id INTEGER;
ALTER TABLE task_instances ADD COLUMN params_json TEXT NOT NULL DEFAULT '{}';
```

为旧数据做兼容回填：

```sql
UPDATE task_instances
SET params_json = '{}'
WHERE params_json IS NULL
   OR TRIM(params_json) = '';
```

建议索引：

```sql
CREATE INDEX IF NOT EXISTS idx_task_instances_batch_id
ON task_instances(batch_id);

CREATE INDEX IF NOT EXISTS idx_task_instances_status
ON task_instances(status);
```

### 4.5 为旧任务补默认批次

这一步不是必须，但很有用。它可以让历史任务也归属到一个“单账户迁移批次”，便于后续前端统一按批次展示。

先为尚未归批的历史任务生成批次：

```sql
INSERT INTO task_batches (
    batch_name,
    template_id,
    template_type,
    target_scope,
    status,
    requested_by,
    params_json,
    summary_json,
    error_message,
    created_at,
    started_at,
    finished_at,
    updated_at
)
SELECT
    '历史迁移任务 #' || t.id,
    t.template_id,
    t.task_type,
    'single_account',
    t.status,
    COALESCE(t.requested_by, 'migration'),
    '{}',
    '{}',
    COALESCE(t.error_message, ''),
    t.created_at,
    t.started_at,
    t.finished_at,
    t.updated_at
FROM task_instances t
WHERE t.batch_id IS NULL;
```

注意：

- 如果直接这样执行，后续还需要一条关联更新语句
- 但由于 SQLite 不擅长基于插入顺序做一一映射，这一步在正式实施时建议由 Python 迁移脚本处理

因此实际执行层面，更推荐：

- SQL 负责建表和加列
- Python 负责历史数据回填和一对一关联

## 5. 推荐的 Python 迁移策略

如果正式落地，建议在仓库中新增类似：

- `scripts/migrate_task_batches.py`

逻辑顺序：

1. 备份 `config.db`
2. 执行建表和加列 SQL
3. 读取所有 `batch_id IS NULL` 的 `task_instances`
4. 为每条旧任务创建一个默认 `task_batch`
5. 回写 `task_instances.batch_id`
6. 校验数量一致

这样会比纯 SQL 更稳。

## 6. 迁移后推荐约束

迁移完成后，后续新逻辑建议遵循：

1. 所有新创建任务都必须先创建 `task_batch`
2. 所有 `task_instances` 都应带 `batch_id`
3. 页面列表默认先显示 `task_batches`
4. `task_instances` 作为批次详情展开显示

## 7. 回滚建议

如果迁移后发现问题：

1. 停止后台服务和 worker
2. 用备份文件覆盖当前 `config.db`
3. 重启后台服务

本轮因为主要是新增字段和新表，所以回滚最稳的方式仍然是直接恢复数据库备份。

## 8. 下一步

完成这轮迁移草案后，建议继续做：

1. Python 迁移脚本草案
2. `config_store.py` 的新模型访问层设计
3. 批次 API 草案

如果继续按最小风险推进，优先做第 1 项。
