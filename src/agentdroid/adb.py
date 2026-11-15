"""adb 命令封装：命令构建/输出解析为纯函数（可测），执行层可注入。"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass


class AdbError(RuntimeError):
    """adb 调用失败（非零退出或无设备）。"""


@dataclass(frozen=True)
class Device:
    serial: str
    state: str  # device / offline / unauthorized / ...
    model: str = ""
    product: str = ""


def parse_devices(output: str) -> list[Device]:
    """解析 `adb devices -l` 输出。"""
    devices: list[Device] = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        model = product = ""
        for part in parts[2:]:
            if part.startswith("model:"):
                model = part.split(":", 1)[1]
            elif part.startswith("product:"):
                product = part.split(":", 1)[1]
        devices.append(Device(serial=serial, state=state, model=model, product=product))
    return devices


def parse_package_list(output: str) -> list[str]:
    """解析 `pm list packages` 输出，剔除空行与 package: 前缀。"""
    return [
        line.strip().removeprefix("package:").strip()
        for line in output.splitlines()
        if line.strip().startswith("package:")
    ]


def parse_battery(output: str) -> dict[str, str]:
    """解析 `dumpsys battery` 的 `key: value` 行（跳过无值的标题行）。"""
    info: dict[str, str] = {}
    for line in output.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() and value.strip():
            info[key.strip()] = value.strip()
    return info


BATTERY_STATUS_NAMES = {
    "1": "unknown",
    "2": "charging",
    "3": "discharging",
    "4": "not-charging",
    "5": "full",
}


def parse_screen_size(output: str) -> dict[str, int]:
    """解析 `wm size` 输出（Physical size: WxH，可能带 Override size）。"""
    out: dict[str, int] = {}
    for line in output.splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            continue
        m = re.match(r"(\d+)x(\d+)", value.strip())
        if not m:
            continue
        w, h = int(m.group(1)), int(m.group(2))
        if key.strip().lower().startswith("override"):
            out["override_width"], out["override_height"] = w, h
        else:
            out["width"], out["height"] = w, h
    return out


def parse_df(output: str, mount: str = "/data") -> dict[str, str]:
    """解析 `df -h <mount>` 表格行，取容量列（Filesystem/Size/Used/Avail/Use%）。"""
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 6 and parts[5] == mount:
            return {
                "filesystem": parts[0],
                "total": parts[1],
                "used": parts[2],
                "available": parts[3],
                "use_percent": parts[4],
            }
    return {}


class Adb:
    """adb 执行器。`runner` 可注入（测试用 mock）。"""

    def __init__(self, binary: str = "adb", runner=None, timeout: float = 30.0):
        self.binary = binary
        self.timeout = timeout
        self._runner = runner or self._default_runner

    def _default_runner(self, args: list[str]) -> str:
        try:
            proc = subprocess.run(
                args,  # run() 已拼好完整命令（含 binary 与 -s serial）
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except FileNotFoundError as e:
            raise AdbError(f"adb not found: install android-tools-adb ({e})") from e
        except subprocess.TimeoutExpired as e:
            raise AdbError(f"adb timed out after {self.timeout}s: {' '.join(args)}") from e
        if proc.returncode != 0:
            raise AdbError(f"adb {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
        return proc.stdout

    def run(self, args: list[str], serial: str | None = None, binary_out: bool = False) -> str | bytes:
        """执行 adb；serial 指定时加 -s。binary_out=True 时返回原始字节。"""
        prefix = [self.binary]
        if serial:
            prefix += ["-s", serial]
        full = prefix + list(args)
        if not binary_out:
            return self._runner(full)
        try:
            proc = subprocess.run(full, capture_output=True, timeout=self.timeout)
        except FileNotFoundError as e:
            raise AdbError(f"adb not found ({e})") from e
        if proc.returncode != 0:
            raise AdbError(f"adb {' '.join(args)} failed: {proc.stderr.decode(errors='replace')}")
        return proc.stdout

    # ---- 高层操作 ----

    def devices(self) -> list[Device]:
        return parse_devices(self.run(["devices", "-l"]))

    def require_device(self, serial: str | None = None) -> Device:
        devices = [d for d in self.devices() if d.state == "device"]
        if serial:
            matched = [d for d in devices if d.serial == serial]
            if not matched:
                raise AdbError(f"device {serial} not connected (or not in 'device' state)")
            return matched[0]
        if not devices:
            raise AdbError("no device connected (state=device); check `adb devices`")
        return devices[0]

    def shell(self, command: str, serial: str | None = None) -> str:
        return str(self.run(["shell", command], serial=serial))

    def screenshot(self, serial: str | None = None) -> bytes:
        return self.run(["exec-out", "screencap", "-p"], serial=serial, binary_out=True)  # type: ignore[return-value]

    def install(self, apk_path: str, serial: str | None = None) -> str:
        self.require_device(serial)
        return self.shell(f"pm install -r {shq(apk_path)}", serial)

    def uninstall(self, package: str, serial: str | None = None) -> str:
        return self.shell(f"pm uninstall {shq(package)}", serial)

    def packages(self, third_party_only: bool = False, serial: str | None = None) -> list[str]:
        flag = "-3" if third_party_only else ""
        out = self.shell(f"pm list packages {flag}".strip(), serial)
        return parse_package_list(out)

    def push(self, local: str, remote: str, serial: str | None = None) -> str:
        self.require_device(serial)
        return str(self.run(["push", local, remote], serial=serial))

    def pull(self, remote: str, local: str, serial: str | None = None) -> str:
        self.require_device(serial)
        return str(self.run(["pull", remote, local], serial=serial))

    def ui_tap(self, x: int, y: int, serial: str | None = None) -> str:
        return self.shell(f"input tap {int(x)} {int(y)}", serial)

    def ui_swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300, serial: str | None = None) -> str:
        return self.shell(f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(duration_ms)}", serial)

    def ui_text(self, text: str, serial: str | None = None) -> str:
        return self.shell(f"input text {shq(text)}", serial)

    def ui_key(self, keycode: str, serial: str | None = None) -> str:
        # KEYCODE_BACK=4, KEYCODE_HOME=3, KEYCODE_POWER=26 …
        return self.shell(f"input keyevent {shq(str(keycode))}", serial)

    def logcat_recent(self, lines: int = 200, serial: str | None = None) -> str:
        lines = max(1, min(int(lines), 5000))
        return self.shell(f"logcat -d -t {lines}", serial)

    def device_info(self, serial: str | None = None) -> dict[str, str]:
        props = ["ro.product.model", "ro.build.version.release", "ro.build.version.sdk", "ro.serialno"]
        info: dict[str, str] = {}
        for prop in props:
            info[prop.split(".")[-1]] = self.shell(f"getprop {prop}", serial).strip()
        return info

    def battery(self, serial: str | None = None) -> dict[str, str | int]:
        """电池状态：level（按 scale 归一为 0-100 百分比）与 status（可读名称）。"""
        raw = parse_battery(self.shell("dumpsys battery", serial))
        out: dict[str, str | int] = {}
        try:
            level = int(raw.get("level", ""))
            scale = int(raw.get("scale", "")) or 100
            out["level"] = round(level / scale * 100)
        except ValueError:
            pass
        status = raw.get("status", "")
        out["status"] = BATTERY_STATUS_NAMES.get(status, status)
        return out

    def screen_size(self, serial: str | None = None) -> dict[str, int]:
        """屏幕分辨率（wm size）：width/height，设置过显示大小则另有 override_*。"""
        return parse_screen_size(self.shell("wm size", serial))

    def storage(self, serial: str | None = None) -> dict[str, str]:
        """/data 分区容量（df -h 可读格式）：total/used/available/use_percent。"""
        return parse_df(self.shell("df -h /data", serial), "/data")


def shq(value: str) -> str:
    """shell 单引号转义。"""
    return "'" + value.replace("'", "'\\''") + "'"
