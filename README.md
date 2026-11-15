# AgentDroid

[![CI](https://github.com/ecoreal/agentdroid/actions/workflows/ci.yml/badge.svg)](https://github.com/ecoreal/agentdroid/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

MCP server：让编码 agent（Claude Code / ZCode / Codex 等）**安全地**操作安卓设备。封装 adb：截图、安装卸载 APK、文件传输、UI 输入、logcat——意图明确的工具集，原始 shell 默认关闭。

## 为什么不是直接给 agent 一个 adb shell

万能 shell 是 agent 的逃逸口：一条 `rm -rf` 或 `am start` 就绕过所有确认。AgentDroid 把常用操作拆成**语义明确、参数受限**的工具，shell 需要显式开闸（`AGENTDROID_ALLOW_SHELL=1`）才注册。

## 安装

需要本机有 `adb`（Debian/Ubuntu: `sudo apt install android-tools-adb`）。

```bash
pip install agentdroid          # 或
uvx agentdroid
```

## 接入 MCP 客户端

```json
{
  "mcpServers": {
    "agentdroid": {
      "command": "python3",
      "args": ["-m", "agentdroid.server"]
    }
  }
}
```

需要原始 shell 时（自担风险）：

```json
{ "command": "python3", "args": ["-m", "agentdroid.server"], "env": { "AGENTDROID_ALLOW_SHELL": "1" } }
```

## 工具清单

| 工具 | 说明 | 风险 |
|---|---|---|
| `device_list` / `device_info` | 设备列表与属性 | 只读 |
| `battery` | 电量百分比与充电状态 | 只读 |
| `screen_size` | 屏幕分辨率（含 override） | 只读 |
| `storage` | /data 分区容量（总量/已用/可用） | 只读 |
| `screenshot` | 截屏，返回 PNG 图像（agent 可直接看） | 只读 |
| `package_list` | 已装应用（可只看第三方） | 只读 |
| `apk_install` / `apk_uninstall` | 安装/卸载 APK | 写 |
| `file_push` / `file_pull` | 文件传输 | 写 |
| `ui_tap` / `ui_swipe` / `ui_text` / `ui_key` | 触屏/滑动/输入文本/按键 | 写 |
| `logcat_recent` | 最近 N 行日志 | 只读 |
| `adb_shell`（默认不注册） | 原始 shell | 高，需环境变量开闸 |

所有工具支持 `serial` 参数指定设备；缺省用第一台 `state=device` 的设备。

## 设计

- 命令构建与输出解析为**纯函数**（`parse_devices` / `parse_package_list` / `parse_battery` / `parse_screen_size` / `parse_df`），执行层可注入——22 个单测全部 mock，不依赖真机
- shell 参数经单引号转义（`shq`），防注入
- MCP SDK：mcp 2.x（`MCPServer`，stdio transport）

## License

MIT
