"""agentdroid MCP server：让编码 agent 安全操作安卓设备。

安全模型：
- 默认只暴露「意图明确」的工具（截图/安装/文件/UI 输入/logcat）
- 原始 adb shell 需设环境变量 AGENTDROID_ALLOW_SHELL=1 才注册（避免成为
  agent 的万能逃逸口）
"""

from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer, Image

from .adb import Adb, AdbError

mcp = MCPServer(name="agentdroid", instructions="Android device control via adb. Each tool targets the first connected device unless a serial is given.")
adb = Adb()

SHELL_ALLOWED = os.environ.get("AGENTDROID_ALLOW_SHELL") == "1"


@mcp.tool()
def device_list() -> str:
    """List connected Android devices with serial, state and model."""
    devices = adb.devices()
    if not devices:
        return "no devices connected"
    return "\n".join(
        f"{d.serial} [{d.state}] model={d.model or '?'} product={d.product or '?'}"
        for d in devices
    )


@mcp.tool()
def device_info(serial: str | None = None) -> dict[str, str]:
    """Get model / Android release / SDK level of the (first) device."""
    return adb.device_info(serial)


@mcp.tool()
def battery(serial: str | None = None) -> dict[str, str | int]:
    """Get battery status: level (0-100 percent) and charging status name."""
    return adb.battery(serial)


@mcp.tool()
def screen_size(serial: str | None = None) -> dict[str, int]:
    """Get screen resolution (width/height, plus override_width/override_height if set)."""
    return adb.screen_size(serial)


@mcp.tool()
def storage(serial: str | None = None) -> dict[str, str]:
    """Get /data partition storage usage: total/used/available (human-readable) and use_percent."""
    return adb.storage(serial)


@mcp.tool()
def screenshot(serial: str | None = None) -> Image:
    """Capture the device screen and return it as a PNG image."""
    png = adb.screenshot(serial)
    return Image(data=png, format="png")


@mcp.tool()
def package_list(third_party_only: bool = False, serial: str | None = None) -> list[str]:
    """List installed packages. third_party_only=true skips system apps."""
    return adb.packages(third_party_only, serial)


@mcp.tool()
def apk_install(apk_path: str, serial: str | None = None) -> str:
    """Install an APK from a local path (reinstall/replace allowed)."""
    return adb.install(apk_path, serial)


@mcp.tool()
def apk_uninstall(package: str, serial: str | None = None) -> str:
    """Uninstall a package by name (e.g. com.example.app)."""
    return adb.uninstall(package, serial)


@mcp.tool()
def file_push(local_path: str, remote_path: str, serial: str | None = None) -> str:
    """Push a file from this machine to the device."""
    return adb.push(local_path, remote_path, serial)


@mcp.tool()
def file_pull(remote_path: str, local_path: str, serial: str | None = None) -> str:
    """Pull a file from the device to this machine."""
    return adb.pull(remote_path, local_path, serial)


@mcp.tool()
def ui_tap(x: int, y: int, serial: str | None = None) -> str:
    """Tap the screen at (x, y) coordinates."""
    return adb.ui_tap(x, y, serial)


@mcp.tool()
def ui_swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300, serial: str | None = None) -> str:
    """Swipe from (x1, y1) to (x2, y2) over duration_ms."""
    return adb.ui_swipe(x1, y1, x2, y2, duration_ms, serial)


@mcp.tool()
def ui_text(text: str, serial: str | None = None) -> str:
    """Type text into the focused input field (ASCII only, adb limitation)."""
    return adb.ui_text(text, serial)


@mcp.tool()
def ui_key(keycode: str, serial: str | None = None) -> str:
    """Send a keyevent by name or number (BACK=4, HOME=3, POWER=26)."""
    return adb.ui_key(keycode, serial)


@mcp.tool()
def logcat_recent(lines: int = 200, serial: str | None = None) -> str:
    """Dump the last N lines of logcat (default 200, max 5000)."""
    return adb.logcat_recent(lines, serial)


if SHELL_ALLOWED:
    @mcp.tool()
    def adb_shell(command: str, serial: str | None = None) -> str:
        """Run a raw adb shell command. Only registered when AGENTDROID_ALLOW_SHELL=1 — powerful, use with care."""
        return adb.shell(command, serial)


def main() -> None:
    try:
        mcp.run(transport="stdio")
    except AdbError as e:
        raise SystemExit(f"agentdroid: {e}")


if __name__ == "__main__":
    main()
