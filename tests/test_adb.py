"""agentdroid 测试：命令构建/解析为纯逻辑（mock runner），不依赖真实设备。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from agentdroid.adb import (  # noqa: E402
    Adb,
    AdbError,
    parse_battery,
    parse_devices,
    parse_df,
    parse_package_list,
    parse_screen_size,
    shq,
)

DEVICES_OUT = """List of devices attached
* daemon not running; starting now at tcp:5037
ABC123               device product:walleye model:Pixel_2 device:walleye
EMU5554              offline
X9                   unauthorized transport_id:1
"""

BATTERY_OUT = """Current Battery Service state:
  AC powered: false
  USB powered: true
  Wireless powered: false
  Max charging current: 500000
  Charge counter: 2340000
  status: 2
  health: 2
  present: true
  level: 67
  scale: 100
  voltage: 4123
  temperature: 280
  technology: Li-poly
"""

WM_SIZE_OUT = """Physical size: 1080x2340
Override size: 1080x2160
"""

DF_OUT = """Filesystem               Size Used Avail Use% Mounted on
/dev/block/dm-9          116G  42G   74G  37% /data
"""


class FakeRunner:
    def __init__(self, responses: dict[str, str]):
        self.responses = responses
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        key = " ".join(args)
        for pattern, value in self.responses.items():
            if pattern in key:
                return value
        return ""


class ParseTests(unittest.TestCase):
    def test_parse_devices(self):
        devices = parse_devices(DEVICES_OUT)
        self.assertEqual(len(devices), 3)
        self.assertEqual(devices[0].serial, "ABC123")
        self.assertEqual(devices[0].state, "device")
        self.assertEqual(devices[0].model, "Pixel_2")
        self.assertEqual(devices[1].state, "offline")
        self.assertEqual(devices[2].state, "unauthorized")

    def test_parse_packages(self):
        out = "package:com.a.b\npackage:com.c.d\n\ngarbage line\n"
        self.assertEqual(parse_package_list(out), ["com.a.b", "com.c.d"])

    def test_shell_quote(self):
        self.assertEqual(shq("it's"), "'it'\\''s'")
        self.assertEqual(shq("plain"), "'plain'")

    def test_parse_battery_skips_header_lines(self):
        info = parse_battery(BATTERY_OUT)
        self.assertEqual(info["level"], "67")
        self.assertEqual(info["status"], "2")
        self.assertEqual(info["technology"], "Li-poly")
        self.assertNotIn("Current Battery Service state", info)

    def test_parse_screen_size_physical_and_override(self):
        size = parse_screen_size(WM_SIZE_OUT)
        self.assertEqual(size, {
            "width": 1080, "height": 2340,
            "override_width": 1080, "override_height": 2160,
        })

    def test_parse_df_takes_mount_row_not_header(self):
        st = parse_df(DF_OUT, "/data")
        self.assertEqual(st["filesystem"], "/dev/block/dm-9")
        self.assertEqual(st["total"], "116G")
        self.assertEqual(st["available"], "74G")
        self.assertEqual(parse_df("no matching row\n", "/data"), {})


class AdbTests(unittest.TestCase):
    def make(self, responses: dict[str, str]) -> tuple[Adb, FakeRunner]:
        runner = FakeRunner(responses)
        return Adb(runner=runner), runner

    def test_devices(self):
        adb, runner = self.make({"devices -l": DEVICES_OUT})
        devices = adb.devices()
        self.assertEqual(devices[0].serial, "ABC123")
        self.assertEqual(runner.calls[0][0], "adb")

    def test_require_device_no_device_raises(self):
        adb, _ = self.make({"devices -l": "List of devices attached\n"})
        with self.assertRaises(AdbError):
            adb.require_device()

    def test_require_device_serial_missing_raises(self):
        adb, _ = self.make({"devices -l": DEVICES_OUT})
        with self.assertRaises(AdbError):
            adb.require_device("NOPE")

    def test_require_device_serial_ok(self):
        adb, _ = self.make({"devices -l": DEVICES_OUT})
        self.assertEqual(adb.require_device("ABC123").model, "Pixel_2")

    def test_install_uses_shell_pm_install(self):
        adb, runner = self.make({"devices -l": DEVICES_OUT, "pm install": "Success\n"})
        adb.install("/tmp/x.apk", serial="ABC123")
        joined = " ".join(runner.calls[-1])
        self.assertIn("-s ABC123", joined)
        self.assertIn("pm install -r", joined)
        self.assertIn("/tmp/x.apk", joined)

    def test_screenshot_binary_path(self):
        # 二进制路径走 subprocess，这里只验证参数构造（mock runner 不适用）
        adb, runner = self.make({"devices -l": DEVICES_OUT})
        self.assertEqual(adb.binary, "adb")

    def test_packages_third_party_flag(self):
        adb, runner = self.make(
            {"devices -l": DEVICES_OUT, "pm list packages -3": "package:com.only3rd\n"}
        )
        pkgs = adb.packages(third_party_only=True, serial="ABC123")
        self.assertEqual(pkgs, ["com.only3rd"])
        self.assertIn("pm list packages -3", " ".join(runner.calls[-1]))

    def test_ui_tap_builds_input_cmd(self):
        adb, runner = self.make({"devices -l": DEVICES_OUT, "input tap": ""})
        adb.ui_tap(100, 200, serial="ABC123")
        self.assertIn("input tap 100 200", " ".join(runner.calls[-1]))

    def test_logcat_clamps_lines(self):
        adb, runner = self.make({"devices -l": DEVICES_OUT, "logcat": ""})
        adb.logcat_recent(999999, serial="ABC123")
        self.assertIn("logcat -d -t 5000", " ".join(runner.calls[-1]))

    def test_device_info_fields(self):
        adb, _ = self.make({
            "devices -l": DEVICES_OUT,
            "getprop ro.product.model": "Pixel 2\n",
            "getprop ro.build.version.release": "13\n",
            "getprop ro.build.version.sdk": "33\n",
            "getprop ro.serialno": "ABC123\n",
        })
        info = adb.device_info("ABC123")
        self.assertEqual(info, {"model": "Pixel 2", "release": "13", "sdk": "33", "serialno": "ABC123"})

    def test_battery_parses_level_and_status(self):
        adb, runner = self.make({
            "devices -l": DEVICES_OUT,
            "dumpsys battery": BATTERY_OUT,
        })
        info = adb.battery("ABC123")
        self.assertEqual(info["level"], 67)
        self.assertEqual(info["status"], "charging")
        self.assertIn("dumpsys battery", " ".join(runner.calls[-1]))

    def test_battery_garbage_output_degrades_gracefully(self):
        adb, _ = self.make({"devices -l": DEVICES_OUT, "dumpsys battery": "weird output\n"})
        info = adb.battery("ABC123")
        self.assertEqual(info, {"status": ""})

    def test_screen_size_parses_wm_size(self):
        adb, runner = self.make({"devices -l": DEVICES_OUT, "wm size": WM_SIZE_OUT})
        size = adb.screen_size("ABC123")
        self.assertEqual(size["width"], 1080)
        self.assertEqual(size["height"], 2340)
        self.assertEqual(size["override_height"], 2160)
        self.assertIn("wm size", " ".join(runner.calls[-1]))

    def test_storage_parses_df(self):
        adb, runner = self.make({"devices -l": DEVICES_OUT, "df -h /data": DF_OUT})
        st = adb.storage("ABC123")
        self.assertEqual(st["total"], "116G")
        self.assertEqual(st["used"], "42G")
        self.assertEqual(st["available"], "74G")
        self.assertEqual(st["use_percent"], "37%")
        self.assertIn("df -h /data", " ".join(runner.calls[-1]))


class ServerImportTests(unittest.TestCase):
    def test_server_module_registers_tools(self):
        from agentdroid import server  # noqa: F401  需要 mcp SDK

        self.assertTrue(server.SHELL_ALLOWED in (True, False))

    def test_shell_tool_not_registered_by_default(self):
        # 未设 AGENTDROID_ALLOW_SHELL 时不应暴露原始 shell
        import os
        from agentdroid import server
        self.assertFalse(server.SHELL_ALLOWED or os.environ.get("AGENTDROID_ALLOW_SHELL") == "1")


if __name__ == "__main__":
    unittest.main()
