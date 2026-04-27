# auto-huili-new

这是一个用于券商 App 自动化操作与数据采集的项目，支持 MuMu 模拟器和真机/远程设备两种执行模式。当前仓库已经同时包含：

- 自动化执行层：登录、查资产、查持仓、查优惠券、查新股、申购、撤单
- 数据服务层：`server.py` 提供页面和 API
- 展示层：`index.html` 数据页、`/admin` 后台配置页
- 配置中心：`config.db + config_store.py + frontend/`

## 编号沟通约定

后续排障和协作，默认按下面的步骤编号沟通：

1. 配置文件：`user.xlsx` / `accounts.xlsx` / `.env`
2. 调度器：`main.py` + `model/`
3. 运行模式判断：`USE_HTTP_MODE`
4. 设备执行层
   4A. MuMu 模拟器
   4B. 真机 / 远程设备
5. 券商 App 自动操作
6. 数据服务：`server.py` / Flask API
7. 数据落库：`data.db` / `config.db`
8. 页面展示：`index.html` / `/admin`

示例：

- “卡在 3” = 模式判断问题
- “卡在 4A” = MuMu 问题
- “卡在 6/7/8” = 服务、数据库或页面问题

## 两套配置来源

当前项目支持两套配置来源并行存在：

- Excel 配置：`user.xlsx` 和 `accounts.xlsx`
  适合快速录入和兼容旧流程。
- 配置中心：`config.db` 和 `/admin`
  适合逐步过渡到后台管理、设备管理、任务模板和任务实例管理。

`model/config.py` 会优先尝试从 `config.db` 读取运行时任务；如果数据库里没有有效任务，再回退到 Excel。

## 快速入口

- 推荐日常入口：`start_all.bat`
- 推荐后台：`http://127.0.0.1:5004/admin`
- 推荐数据页：`http://127.0.0.1:5004/`
- 初始化设备 / 打开 UI 调试工具：`python init.py`
- 旧版一次性采集：`python main.py --legacy-collect`
- 旧版服务入口：`python server.py`（默认 `5002`）

## 仓库重点目录

```text
auto-huili-new/
├─ main.py                自动化采集入口
├─ server.py              数据服务与页面入口
├─ config_store.py        配置中心数据库访问层
├─ mumu.py                MuMu 管理封装
├─ user.xlsx              账号、密码、设备映射
├─ accounts.xlsx          账号级任务开关与申购参数
├─ data.db                采集结果数据库
├─ config.db              后台配置数据库
├─ index.html             旧版数据展示页
├─ admin.html             后台单文件兜底页
├─ frontend/              Vue 版后台前端源码与构建产物
├─ model/                 自动化主流程
└─ docs/                  项目文档
```

## 文档入口

- 文档总导航：[`docs/README.md`](./docs/README.md)
- 先看项目全貌：[`docs/01-项目概览.md`](./docs/01-%E9%A1%B9%E7%9B%AE%E6%A6%82%E8%A7%88.md)
- 先把项目跑起来：[`docs/02-快速开始.md`](./docs/02-%E5%BF%AB%E9%80%9F%E5%BC%80%E5%A7%8B.md)
- 查配置：[`docs/03-配置说明.md`](./docs/03-%E9%85%8D%E7%BD%AE%E8%AF%B4%E6%98%8E.md)
- 查主流程：[`docs/04-架构与流程.md`](./docs/04-%E6%9E%B6%E6%9E%84%E4%B8%8E%E6%B5%81%E7%A8%8B.md)
- 查模块职责：[`docs/05-模块说明.md`](./docs/05-%E6%A8%A1%E5%9D%97%E8%AF%B4%E6%98%8E.md)
- 查 API 和数据：[`docs/06-接口与数据.md`](./docs/06-%E6%8E%A5%E5%8F%A3%E4%B8%8E%E6%95%B0%E6%8D%AE.md)
- 快速定位“卡在第几步”：[`docs/07-关键流程速览.md`](./docs/07-%E5%85%B3%E9%94%AE%E6%B5%81%E7%A8%8B%E9%80%9F%E8%A7%88.md)
- 看产品化设计：[`docs/08-产品化重构方案.md`](./docs/08-%E4%BA%A7%E5%93%81%E5%8C%96%E9%87%8D%E6%9E%84%E6%96%B9%E6%A1%88.md)
- 看当前后台配置中心：[`docs/09-后台配置中心.md`](./docs/09-%E5%90%8E%E5%8F%B0%E9%85%8D%E7%BD%AE%E4%B8%AD%E5%BF%83.md)
- 看当前日常使用与排障：[`docs/14-后台日常使用与排障.md`](./docs/14-%E5%90%8E%E5%8F%B0%E6%97%A5%E5%B8%B8%E4%BD%BF%E7%94%A8%E4%B8%8E%E6%8E%92%E9%9A%9C.md)

## 维护提示

- 改 `.env`、`user.xlsx`、`accounts.xlsx` 相关逻辑时，同步更新 `03-配置说明.md`
- 改 `server.py` 接口或返回结构时，同步更新 `06-接口与数据.md`
- 改 `config_store.py`、`/admin` 或 `frontend/` 时，同步更新 `09-后台配置中心.md`
- 改采集链路时，同步更新 `04-架构与流程.md` 和 `07-关键流程速览.md`
