# API化架构与实施路线

## 1. 目标

本项目后续应该从“脚本驱动”继续收敛到“API 驱动”。

目标不是去掉底层自动化，而是把系统拆成三层：

1. 前端只负责发起操作、展示状态、查看结果
2. 后台 API 负责配置、任务、状态机和结果聚合
3. 执行器 worker 负责真正控制 MuMu、ADB、uiautomator2 和券商 App

对应你的目标，可以统一表达为：

- 一键安装后，通过后台管理所有配置
- Excel 只保留为导入或兼容工具，不再参与日常运行
- 设备管理和任务管理都通过后台 API 完成
- 前端不直接碰脚本，所有动作都通过 API 驱动状态机

## 2. 现状判断

当前仓库已经有一套可继续演进的 API 化骨架，不是从零开始。

### 已经具备

- `server.py`
  已经提供 `/api/admin/*` 后台接口
- `config_store.py`
  已经承担 `config.db` 的数据访问层
- `frontend/src/api/admin.ts`
  已经封装前端调用接口
- `run_task_worker.py`
  已经具备常驻 worker 的方向
- `model/collector.py`
  已经在执行过程中回写任务步骤和结果
- `config.db`
  已经承载账号、设备、模板、任务、任务步骤

### 还不够完整

- API 分层还偏“管理接口集合”，还不是清晰的领域服务
- worker 与状态机的边界还需要继续收敛
- 一部分执行入口仍然保留脚本感
- 前端能调 API，但“操作即任务”的闭环还可以更清楚

## 3. 推荐架构

```text
Vue 3 管理后台
    |
    v
后台 API / 状态机服务 (server.py -> 后续可拆分 service 层)
    |
    +-- 配置中心: 账号 / 设备 / 模板 / 环境变量
    +-- 任务中心: 创建 / 指派 / 重试 / 取消 / 查询
    +-- 状态机: 阶段推进 / 步骤记录 / 可执行动作判断
    +-- 诊断中心: 证据、截图、日志摘录、超时分析
    |
    v
config_store.py + config.db
    |
    v
worker 执行器
    |
    +-- MuMu 控制
    +-- ADB 连接
    +-- uiautomator2 操作
    +-- 券商 App 自动化
    |
    v
结果回传 / 数据上报
```

## 4. 三层职责

### 4.1 前端层

前端应该只做这几件事：

- 管理账号、设备、模板
- 发起任务
- 查看任务状态、阶段、错误、截图、日志
- 触发重试、取消、批量指派
- 运行预检、一键启动、设备初始化

前端不应该再直接：

- 读写 Excel
- 调用本地批处理脚本做业务动作
- 关心 ADB 细节
- 拼接执行逻辑

### 4.2 后台 API 层

后台应该负责：

- 暴露统一接口
- 校验参数
- 维护任务生命周期
- 计算状态机阶段
- 判断某个任务当前允许哪些动作
- 聚合运行证据和诊断信息

当前这部分主要落在：

- [server.py](/D:/huili/auto-huili-new/server.py)
- [config_store.py](/D:/huili/auto-huili-new/config_store.py)

### 4.3 执行器层

执行器只负责“做事”，不负责“决定系统怎么用”。

它应该做的事：

- 拉取待执行任务
- 锁定设备
- 执行自动化动作
- 写入任务步骤
- 回传结果和错误
- 释放设备

它不应该做的事：

- 直接承担配置入口
- 自己解释前端界面逻辑
- 把 Excel 当成主数据源

## 5. 当前已有 API 资源

从现有 [server.py](/D:/huili/auto-huili-new/server.py) 看，后台 API 已经分出了几类资源。

### 5.1 配置资源

- `GET /api/admin/setup/env`
- `POST /api/admin/setup/env`
- `POST /api/admin/setup/import-excel`

作用：

- 管理 `.env`
- 保留 Excel 导入能力

定位建议：

- `.env` 保留基础环境配置
- Excel 降级为导入工具，不再作为运行时配置主来源

### 5.2 账号资源

- `GET /api/admin/accounts`
- `POST /api/admin/accounts`
- `PUT /api/admin/accounts/<account_id>`
- `DELETE /api/admin/accounts/<account_id>`

### 5.3 设备资源

- `GET /api/admin/devices`
- `POST /api/admin/devices`
- `PUT /api/admin/devices/<device_id>`
- `DELETE /api/admin/devices/<device_id>`
- `POST /api/admin/devices/<device_id>/check`
- `POST /api/admin/devices/<device_id>/init`
- `POST /api/admin/devices/<device_id>/convert-mumu`
- `POST /api/admin/devices/<device_id>/assign-emulator-index`

### 5.4 模板资源

- `GET /api/admin/task-templates`
- `POST /api/admin/task-templates`
- `PUT /api/admin/task-templates/<template_id>`
- `DELETE /api/admin/task-templates/<template_id>`

### 5.5 任务资源

- `GET /api/admin/tasks`
- `POST /api/admin/tasks`
- `GET /api/admin/tasks/<task_id>`
- `PUT /api/admin/tasks/<task_id>`
- `POST /api/admin/tasks/<task_id>/cancel`
- `POST /api/admin/tasks/<task_id>/retry`
- `POST /api/admin/tasks/<task_id>/assign`
- `POST /api/admin/tasks/batch-action`
- `POST /api/admin/tasks/<task_id>/saving-result`
- `GET /api/admin/tasks-summary`

### 5.6 启动与运行资源

- `GET /api/admin/launcher/status`
- `POST /api/admin/launcher/start-worker`
- `POST /api/admin/launcher/stop-worker`
- `POST /api/admin/launcher/restart-worker`
- `POST /api/admin/launcher/start-stack`
- `GET /api/admin/preflight`

### 5.7 数据上报资源

- `POST /api/data`
- `GET /api/data`
- `GET /api/data/<account>`
- `GET /api/history/<account>`

## 6. 状态机应该怎么理解

这个项目的“状态机”不一定要做成复杂框架，但必须有清晰规则。

当前已经有两层状态：

### 6.1 任务状态

例如：

- `queued`
- `assigned`
- `running`
- `saving_result`
- `success`
- `failed`
- `cancelled`

### 6.2 任务步骤

当前步骤数据已经写在：

- `task_steps` 表
- `append_task_step(...)`
- `_build_task_stage_summary(...)`
- `_build_task_diagnostics(...)`

也就是说，现有系统已经不是单纯“只有一个状态字段”，而是：

- 主状态用于调度和操作控制
- 步骤流用于进度、诊断和回放

这是对的，后续应该继续保留。

## 7. 推荐的状态机收敛方式

建议把任务统一压成以下阶段：

1. `created`
   前端创建任务，请求已入库
2. `assigned`
   已绑定设备，等待开始执行
3. `preparing`
   执行前检查、账号和设备准备
4. `running`
   券商 App 自动化执行中
5. `saving`
   结果回写、数据落库、接口上报
6. `finished`
   成功、失败或取消的终态

每个阶段下面再挂更细的步骤，例如：

- `task_prepare`
- `task_started`
- `task_report_started`
- `task_report_completed`
- `task_completed`

这样前端只需要理解“阶段”，而技术人员还能看“具体步骤”。

## 8. API 化后的人机边界

这是最关键的一点。

### 用户看到的系统

用户只需要做：

1. 打开后台
2. 维护账号、设备、模板
3. 创建任务
4. 看状态
5. 遇到失败时重试或排障

### 系统内部真实执行

系统内部仍然可以继续用：

- MuMu
- ADB
- uiautomator2
- Python 自动化脚本

也就是说：

- 对“人”和“前端”来说，交互对象是 API
- 对“设备执行层”来说，交互对象仍然是模拟器和安卓自动化工具

所以“API 化”不是放弃底层自动化，而是把底层自动化藏到 worker 后面。

## 9. 后续实施顺序

如果按投入产出比来排，我建议这样做。

### 第一步：把 API 作为唯一主入口

目标：

- 后台所有主要操作都通过 API 完成
- 前端不再需要绕过 API

重点：

- 继续补齐 `frontend/src/api/admin.ts`
- 继续补齐任务、设备、启动台相关界面

### 第二步：把 worker 固定成常驻任务消费器

目标：

- `main.py` 不再是主要人工入口
- 后台创建任务后，由 worker 自动消费

重点：

- 明确 worker 轮询策略
- 统一设备占用和释放
- 统一错误回写

### 第三步：把 Excel 降级为导入工具

目标：

- 日常运行不依赖 Excel
- Excel 只用于迁移老数据

重点：

- 保持 `config.db` 为主配置源
- 在文档和界面上明确“后台优先”

### 第四步：把启动台做成个人可用的一键流程

目标：

- 一次点击完成预检、worker 拉起、设备准备

重点：

- 串联 `/api/admin/preflight`
- 串联 `/api/admin/launcher/*`
- 串联设备检查和初始化接口

### 第五步：把状态机进一步标准化

目标：

- 任务阶段、动作权限、异常类别都有统一定义

重点：

- 收敛任务状态枚举
- 收敛步骤命名
- 收敛前端状态标签

## 10. 当前最值得继续改的代码点

### 10.1 后端

- [server.py](/D:/huili/auto-huili-new/server.py)
  把 API 层、状态机层、诊断层进一步分开
- [config_store.py](/D:/huili/auto-huili-new/config_store.py)
  继续稳定 `config.db` 的读写边界
- [model/collector.py](/D:/huili/auto-huili-new/model/collector.py)
  继续规范任务步骤回写

### 10.2 前端

- [frontend/src/api/admin.ts](/D:/huili/auto-huili-new/frontend/src/api/admin.ts)
  作为唯一接口调用出口继续收敛
- [frontend/src/composables/useAdminConsole.ts](/D:/huili/auto-huili-new/frontend/src/composables/useAdminConsole.ts)
  作为后台主交互编排层
- [frontend/src/components/LauncherPanel.vue](/D:/huili/auto-huili-new/frontend/src/components/LauncherPanel.vue)
  继续做成个人使用的一键启动台
- [frontend/src/components/TaskCenter.vue](/D:/huili/auto-huili-new/frontend/src/components/TaskDetailPanel.vue)
  继续沉淀状态、诊断和证据展示

## 11. 对你当前个人使用的结论

如果你现在是个人使用，这条 API 化路线非常合适。

原因是：

- 你不需要先上复杂权限系统
- 你也不需要先拆微服务
- 你只需要把“后台 -> API -> worker -> 设备执行”这条链走顺

一旦这条链稳定了，你就能得到一个很实用的个人后台：

- 不用经常碰 Excel
- 不用直接跑一堆脚本
- 能从界面上发任务、看状态、查失败
- 后续要不要商业化，也有明确扩展方向

## 12. 一句话路线

接下来最对的做法不是“继续堆脚本入口”，而是：

`继续把前端操作收敛到 API，把设备执行收敛到 worker，把任务推进收敛到状态机。`
