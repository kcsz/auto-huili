# MuMu + adb + uiautomator2 最简安装

## 角色分工

- `MuMu`：提供 Android 运行环境
- `adb`：从 Windows 连接到 Android 设备
- `uiautomator2`：执行点击、输入、截图、界面识别

可以把它理解成：

- `MuMu` = 设备本体
- `adb` = 连接线
- `uiautomator2` = 自动化控制器

## 最简准备

1. 安装 MuMu 模拟器
2. 配置环境变量 `MUMU_PATH`
3. 安装 adb，并确保命令行可以执行 `adb`
4. 在项目 Python 环境里安装 `uiautomator2`

## 后台推荐配置

如果你用的是 MuMu，设备建议这样填：

- `device_type = mumu`
- `mode = local`
- `emulator_index = 0 / 1 / 2 ...`
- `serial = 可先留空`

## 后台里怎么看是否可用

首页运行前检查会重点看：

- `adb`
- `uiautomator2`
- `MuMu 路径`

设备页会重点看：

- 是否填写 `emulator_index`
- 是否误配成 `remote`
- 最近检查结果
- 最近初始化结果
- 修复建议

## 常见建议

- 如果首页提示缺 `adb`：
  安装 adb 并加入 `PATH`
- 如果提示缺 `uiautomator2`：
  在当前 Python 环境安装它
- 如果提示 `MUMU_PATH` 无效：
  检查是否指向 MuMu 安装目录
- 如果设备页提示缺 `emulator_index`：
  给 MuMu 设备填写实例序号
