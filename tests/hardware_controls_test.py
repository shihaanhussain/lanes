"""Synthetic hardware tests for 1.41 controls (charge limit, rapid charge, GPU switch, fan control, lighting)."""
import ctypes, sys, unittest
from unittest.mock import patch, Mock
sys.path.insert(0, sys.argv[1])
import hardware_controls as hc, store


class HardwareControlsTest(unittest.TestCase):
    def setUp(self):
        for k in ("charge_mode_undo", "gpu_switch_undo", "kbd_light_undo",
                  "legion_fan_curve_undo", "legion_fan_curve_current", "nv_fan_override"):
            store.delete(k)

    def test_charge_limit_and_rapid_mutual_exclusion(self):
        state = {"bits": 0}

        def fake_ioctl(code, val):
            if code == hc.IOCTL_ENERGY_READ:
                return state["bits"]
            if code == hc.IOCTL_ENERGY_WRITE:
                if val == hc.CHARGE_CMDS["conservation_on"]:
                    state["bits"] |= hc.BIT_CONSERVATION
                elif val == hc.CHARGE_CMDS["conservation_off"]:
                    state["bits"] &= ~hc.BIT_CONSERVATION
                elif val == hc.CHARGE_CMDS["rapid_on"]:
                    state["bits"] |= hc.BIT_RAPID
                elif val == hc.CHARGE_CMDS["rapid_off"]:
                    state["bits"] &= ~hc.BIT_RAPID
                return 0
            raise AssertionError(code)

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_energy_ioctl", side_effect=fake_ioctl):
            self.assertEqual(hc.charge_state()["mode"], "normal")
            c = hc.set_charge_mode("conservation")
            self.assertEqual(c["mode"], "conservation")
            self.assertTrue(c["conservation"] and not c["rapid"] and c["undo"])
            # Switching directly to rapid turns conservation off first
            r = hc.set_charge_mode("rapid")
            self.assertEqual(r["mode"], "rapid")
            self.assertTrue(r["rapid"] and not r["conservation"] and r["undo"])
            # Undo restores conservation
            u = hc.set_charge_mode(undo=True)
            self.assertEqual(u["mode"], "conservation")
            self.assertFalse(u["undo"])
            # External change blocks undo
            hc.set_charge_mode("normal")
            state["bits"] = hc.BIT_RAPID
            with self.assertRaises(ValueError):
                hc.set_charge_mode(undo=True)
            with self.assertRaises(ValueError):
                hc.set_charge_mode("overcharge")

    def test_unsupported_hardware_leaves_controls_off(self):
        with patch.object(hc, "is_legion", return_value=False):
            self.assertFalse(hc.charge_state()["supported"])
            self.assertFalse(hc.gpu_switch_state()["supported"])
            self.assertFalse(hc.keyboard_lighting()["supported"])
            self.assertEqual(hc.hardware_switches(), {})
            with self.assertRaises(ValueError):
                hc.set_charge_mode("conservation")
            with self.assertRaises(ValueError):
                hc.set_gpu_switch(igpu=1)

    def test_gpu_switch_and_undo(self):
        hw = {"igpu_sup": True, "igpu": 0, "gsync_sup": True, "gsync": 1}

        def fake_ps(script, env=None):
            if "LANES_IGPU_NEXT" in (env or {}):
                hw["igpu"] = int(env["LANES_IGPU_NEXT"])
            if "LANES_GSYNC_NEXT" in (env or {}):
                hw["gsync"] = int(env["LANES_GSYNC_NEXT"])
            if "'ok'" in script:
                return "ok"
            return dict(hw)

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc.system_tools, "ps", side_effect=fake_ps):
            st = hc.gpu_switch_state()
            self.assertTrue(st["supported"])
            self.assertEqual(st["igpu_label"], "Hybrid")
            res = hc.set_gpu_switch(igpu=1, gsync=0)
            self.assertEqual(res["igpu"], 1)
            self.assertEqual(res["gsync"], 0)
            self.assertTrue(res["reboot_needed"])
            self.assertTrue(res["undo"])
            rev = hc.set_gpu_switch(undo=True)
            self.assertEqual((rev["igpu"], rev["gsync"]), (0, 1))
            self.assertFalse(rev["undo"])
            with self.assertRaises(ValueError):
                hc.set_gpu_switch(igpu=9)

    def test_keyboard_lighting_levels(self):
        hw = {"level": 0, "state": 1}

        def fake_ps(script, env=None):
            if "LANES_KBD_NEXT" in (env or {}):
                hw["level"] = int(env["LANES_KBD_NEXT"])
                return hw["level"]
            return dict(hw)

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc.system_tools, "ps", side_effect=fake_ps):
            self.assertEqual(hc.keyboard_lighting()["level"], 0)
            res = hc.keyboard_lighting(2)
            self.assertEqual(res["level"], 2)
            self.assertTrue(res["undo"])
            back = hc.keyboard_lighting(undo=True)
            self.assertEqual(back["level"], 0)
            self.assertFalse(back["undo"])
            with self.assertRaises(ValueError):
                hc.keyboard_lighting(5)

    def test_fan_curve_encoding_and_custom_mode_guard(self):
        pts = [[35, 25], [50, 40], [65, 60], [75, 80], [85, 100]]
        enc = hc.encode_legion_fan_table(pts)
        self.assertEqual(len(enc["temps"]), 10)
        self.assertEqual(len(enc["speeds"]), 10)
        self.assertEqual(len(enc["payload"]), 23)
        self.assertTrue(all(a < b for a, b in zip(enc["temps"], enc["temps"][1:])))
        self.assertTrue(all(a <= b for a, b in zip(enc["speeds"], enc["speeds"][1:])))
        # Reject non-Custom firmware mode
        with patch.object(hc, "is_legion", return_value=True), patch.object(hc.system_tools, "legion", return_value={"GetSmartFanMode": 2}):
            with self.assertRaisesRegex(ValueError, "Custom"):
                hc.apply_legion_fan_curve(pts)
        # Allow Custom mode (255) and Undo
        with patch.object(hc, "is_legion", return_value=True), patch.object(hc.system_tools, "legion", return_value={"GetSmartFanMode": 255}), \
                patch.object(hc.system_tools, "ps", side_effect=[{"fan": [], "sensor": []}, "ok", {"fan": [], "sensor": []}, "ok"]):
            out = hc.apply_legion_fan_curve(pts)
            self.assertTrue(out["applied"] and out["undo"])
            undone = hc.apply_legion_fan_curve(undo=True)
            self.assertTrue(undone["applied"] and not undone["undo"])

    def test_desktop_gpu_fan_control(self):
        nv = Mock()

        def num_fans(dev, p):
            p._obj.value = 0
            return 0

        nv.nvmlDeviceGetNumFans.side_effect = num_fans
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            self.assertFalse(hc.desktop_gpu_fan()["supported"])

        # Desktop GPU with 2 fans
        def two_fans(dev, p):
            p._obj.value = 2
            return 0

        nv.nvmlDeviceGetNumFans.side_effect = two_fans
        nv.nvmlDeviceGetFanSpeed.side_effect = lambda d, p: (setattr(p._obj, "value", 45) or 0)
        nv.nvmlDeviceSetFanSpeed_v2.return_value = 0
        nv.nvmlDeviceSetDefaultFanSpeed_v2.return_value = 0
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            with self.assertRaises(ValueError):
                hc.desktop_gpu_fan(10)  # Below 30% safety floor
            res = hc.desktop_gpu_fan(70)
            self.assertTrue(res["supported"] and res["speed"] == 70 and res["undo"])
            self.assertEqual(nv.nvmlDeviceSetFanSpeed_v2.call_count, 2)
            back = hc.desktop_gpu_fan(undo=True)
            self.assertTrue(back["auto"] and not back["undo"])
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count, 2)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
