"""Synthetic hardware tests for 1.41 controls (charge limit, rapid charge, GPU switch, fan control, lighting)."""
import ctypes, sys, unittest
from unittest.mock import patch, Mock
sys.path.insert(0, sys.argv[1])
import hardware_controls as hc, store


class HardwareControlsTest(unittest.TestCase):
    def test_partial_fan_target(self):
        nv = self.fake_nv()
        nv.nvmlDeviceGetNumFans.side_effect = lambda d,p: setattr(p._obj,"value",2) or 0
        nv.nvmlDeviceGetFanSpeed.return_value = 3
        nv.nvmlDeviceSetDefaultFanSpeed_v2.return_value = 0
        write = nv.nvmlDeviceSetFanSpeed_v2.side_effect
        nv.nvmlDeviceSetFanSpeed_v2.side_effect = lambda d,i,v: write(d,i,v) if i.value == 0 else 3
        with patch.object(hc.gpu,"_init",return_value=(nv,1)):
            with self.assertRaises(RuntimeError):
                hc.desktop_gpu_fan(60)
            self.assertIn(0,[c.args[1].value for c in nv.nvmlDeviceSetDefaultFanSpeed_v2.call_args_list])
            self.assertFalse(store.get("nv_fan_override"))

    def test_partial_fan_restore(self):
        nv = self.fake_nv()
        nv.nvmlDeviceGetNumFans.side_effect = lambda d,p: setattr(p._obj,"value",2) or 0
        nv.nvmlDeviceGetFanSpeed.return_value = 3
        nv.nvmlDeviceGetFanControlPolicy_v2.side_effect = lambda d,i,p: setattr(p._obj, "value", 1) or 0
        nv.nvmlDeviceGetTargetFanSpeed.side_effect = lambda d,i,p: setattr(p._obj, "value", 60) or 0
        nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect = [3,0]
        store.put("nv_fan_override",dict(fans=2,target=60))
        with patch.object(hc.gpu,"_init",return_value=(nv,1)):
            with self.assertRaises(RuntimeError):
                hc.desktop_gpu_fan(undo=True)
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count,2)
            self.assertTrue(store.get("nv_fan_override"))

    def fake_nv(self):
        nv = Mock()
        nv.nvmlDeviceGetTemperature.side_effect = lambda d,i,p: setattr(p._obj, "value", 49) or 0
        nv.nvmlDeviceGetTemperatureThreshold.side_effect = lambda d,i,p: setattr(p._obj, "value", 90) or 0
        modes = [0, 0]
        targets = [55, 45]
        nv.nvmlDeviceGetNumFans.side_effect = lambda d,p: setattr(p._obj, "value", 2) or 0
        nv.nvmlDeviceGetUUID.side_effect = lambda d,p,n: setattr(p, "value", b"GPU-A") or 0
        nv.nvmlDeviceGetFanControlPolicy_v2.side_effect = lambda d,i,p: setattr(p._obj, "value", modes[i.value]) or 0
        nv.nvmlDeviceGetTargetFanSpeed.side_effect = lambda d,i,p: setattr(p._obj, "value", targets[i.value]) or 0

        def manual(d, i, value):
            targets[i.value], modes[i.value] = value.value, 1
            return 0

        def auto(d, i):
            modes[i.value] = 0
            return 0

        nv.nvmlDeviceSetFanSpeed_v2.side_effect = manual
        nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect = auto
        return nv

    def test_policy_verification(self):
        nv = self.fake_nv()
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            self.assertEqual(hc.desktop_gpu_fan()["targets"], [55, 45])
            nv.nvmlDeviceGetTargetFanSpeed.side_effect = lambda d,i,p: setattr(p._obj, "value", 60) or 0
            with self.assertRaisesRegex(RuntimeError, "did not confirm"):
                hc.desktop_gpu_fan(70)
            nv.nvmlDeviceSetDefaultFanSpeed_v2.assert_called_once()
            self.assertFalse(store.get("nv_fan_override"))
            nv.nvmlDeviceGetTargetFanSpeed.side_effect = lambda *a: 3
            self.assertFalse(hc.desktop_gpu_fan()["supported"])
            with self.assertRaises(RuntimeError):
                hc.desktop_gpu_fan(80)
            self.assertEqual(nv.nvmlDeviceSetFanSpeed_v2.call_count, 1)

    def test_unconfirmed_auto_and_changed_card(self):
        nv = self.fake_nv()
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            hc.desktop_gpu_fan(70)
            nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect = lambda *a: 0
            with self.assertRaisesRegex(RuntimeError, "automatic control"):
                hc.desktop_gpu_fan(undo=True)
            self.assertTrue(store.get("nv_fan_override"))
            nv.nvmlDeviceGetUUID.side_effect = lambda d,p,n: setattr(p, "value", b"GPU-B") or 0
            with self.assertRaisesRegex(RuntimeError, "changed"):
                hc.desktop_gpu_fan(undo=True)
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count, 2)

    def test_external_target_survives_undo(self):
        nv = self.fake_nv()
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            hc.desktop_gpu_fan(70)
            nv.nvmlDeviceGetTargetFanSpeed.side_effect = lambda d,i,p: setattr(p._obj, "value", [65, 70][i.value]) or 0
            with self.assertRaisesRegex(RuntimeError, "left untouched"):
                hc.desktop_gpu_fan(undo=True)
            self.assertEqual([c.args[1].value for c in nv.nvmlDeviceSetDefaultFanSpeed_v2.call_args_list], [1])
            self.assertFalse(store.get("nv_fan_override"))

    def test_guard_retries_failed_restoration_and_stops(self):
        nv = self.fake_nv()
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            hc.desktop_gpu_fan(65)
            nv.nvmlDeviceGetTemperature.side_effect = lambda *a: 3
            restore = nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect
            attempts = []

            def flaky(d, i):
                attempts.append(i.value)
                return 3 if len(attempts) == 1 else restore(d, i)

            nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect = flaky
            with patch.object(hc.threading, "Thread") as thread, patch.object(hc.time, "sleep", side_effect=[None, None]):
                self.real_start()
                thread.return_value.start.assert_called_once()
                thread.call_args.kwargs["target"]()
            self.assertEqual(attempts, [0, 1, 0])
            self.assertIsNone(hc._fan_guard)
            self.assertFalse(store.get("nv_fan_override"))

    def test_guard_refuses_missing_threshold(self):
        nv = self.fake_nv()
        nv.nvmlDeviceGetTemperatureThreshold.side_effect = lambda *a: 3
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            self.assertFalse(hc.desktop_gpu_fan()["supported"])
            with self.assertRaisesRegex(RuntimeError, "threshold"):
                hc.desktop_gpu_fan(60)
            self.start_guard.assert_not_called()
            nv.nvmlDeviceSetFanSpeed_v2.assert_not_called()

    def test_guard_overheat_and_sensor_failure(self):
        for sensor in (lambda d,i,p: setattr(p._obj, "value", 85) or 0, lambda *a: 3):
            nv = self.fake_nv()
            with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
                self.assertFalse(hc._fan_guard_step())
                self.assertEqual(hc.desktop_gpu_fan()["limit"], 85)
                hc.desktop_gpu_fan(65)
                self.assertTrue(hc._fan_guard_step())
                nv.nvmlDeviceGetTemperature.side_effect = sensor
                self.assertFalse(hc._fan_guard_step())
                self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count, 2)
                self.assertFalse(store.get("nv_fan_override"))

    def test_no_laptop_target(self):
        with patch.object(hc.pc_platform, "chassis", return_value=("Portable", True)), patch.object(hc.gpu, "_init") as init:
            self.assertFalse(hc.desktop_gpu_fan()["supported"])
            with self.assertRaises(RuntimeError):
                hc.desktop_gpu_fan(65)
            init.assert_not_called()

    def test_charge_transition_recovery(self):
        state = [0x10820020]
        writes = []

        def ioctl(code, val):
            if val == 255:
                return state[0]
            writes.append(val)
            if val == 5:
                state[0] = 0x10820200
            if val == 3:
                state[0] = 0x10820020
            return 0

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc.time, "sleep"), patch.object(hc, "_energy_ioctl", side_effect=ioctl):
            with self.assertRaisesRegex(RuntimeError, "restored"):
                hc.set_charge_mode("rapid")
            self.assertEqual(writes, [5, 7, 3])
            self.assertEqual(hc.charge_state()["mode"], "conservation")

    def test_fan_recovery_unconfirmed(self):
        state = dict(supported=True, custom=True, levels=[5]*10)
        with patch.object(hc, "fan_curve_state", return_value=state), patch.object(hc, "_fw", return_value="6,6,6,6,6,6,6,6,6,6"):
            with self.assertRaisesRegex(RuntimeError, "recovery was not confirmed"):
                hc.apply_legion_fan_curve([7]*10)

    def setUp(self):
        self.real_start = hc._start_fan_guard
        guard = patch.object(hc, "_start_fan_guard")
        self.start_guard = guard.start()
        self.addCleanup(guard.stop)
        chassis = patch.object(hc.pc_platform, "chassis", return_value=("Desktop", False))
        chassis.start()
        self.addCleanup(chassis.stop)
        for k in ("charge_mode_undo", "gpu_switch_undo", "kbd_light_undo",
                  "legion_fan_undo", "legion_mode_undo", "nv_fan_override", "spectrum_undo",
                  "gpu_mux_pending", "gpu_mux_last"):
            store.delete(k)

    def test_charge_limit_and_rapid_mutual_exclusion(self):
        # Register values use the layout read from a real Legion 9 (0x10820204 = rapid, charging flag set).
        state = {"mode": "normal"}
        raw = {"normal": 0x10820200, "rapid": 0x10820204, "conservation": 0x10820020}

        def fake_ioctl(code, val):
            self.assertEqual(code, 0x831020F8)  # the battery charge-mode register, never any other
            if val == 0xFF:
                return raw[state["mode"]]
            if val == 0x03:
                self.assertNotEqual(state["mode"], "rapid")  # rapid must be off first
                state["mode"] = "conservation"
            elif val == 0x07:
                self.assertNotEqual(state["mode"], "conservation")
                state["mode"] = "rapid"
            elif val in (0x05, 0x08):
                state["mode"] = "normal"
            else:
                raise AssertionError(hex(val))
            return 0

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
            state["mode"] = "rapid"
            with self.assertRaises(ValueError):
                hc.set_charge_mode(undo=True)
            with self.assertRaises(ValueError):
                hc.set_charge_mode("overcharge")

    def test_charge_register_unknown_value_and_slow_firmware(self):
        with patch.object(hc, "is_legion", return_value=True):
            for value in (0, 0xC240):  # 0xC240 is what the settings register returned on the real PC
                with patch.object(hc, "_energy_ioctl", return_value=value):
                    if value == 0:
                        self.assertFalse(hc.charge_state()["supported"])
            reads = iter([0x10820204, 0x10820204, 0x10820204, 0x10820200])
            with patch.object(hc, "_energy_ioctl", side_effect=lambda c, v: next(reads, 0x10820200) if v == 0xFF else 0):
                self.assertEqual(hc.set_charge_mode("normal")["mode"], "normal")
            with patch.object(hc, "_energy_ioctl", side_effect=lambda c, v: 0x10820204 if v == 0xFF else 0):
                with self.assertRaises(RuntimeError):
                    hc.set_charge_mode("normal")

    def test_unsupported_hardware_leaves_controls_off(self):
        with patch.object(hc, "is_legion", return_value=False):
            self.assertFalse(hc.charge_state()["supported"])
            self.assertFalse(hc.gpu_switch_state()["supported"])
            self.assertFalse(hc.fan_curve_state()["supported"])
            with patch("spectrum.brightness", return_value=dict(supported=False)):
                self.assertFalse(hc.keyboard_lighting()["supported"])
            self.assertEqual(hc.hardware_switches(), {})
            with self.assertRaises(ValueError):
                hc.set_charge_mode("conservation")
            with self.assertRaises(ValueError):
                hc.set_gpu_switch(igpu=1)

    def test_gpu_switch_and_undo(self):
        # Real firmware: the MUX getter reports the boot mode; a set applies at the next restart.
        hw = {"igpu_sup": True, "igpu": 0, "gsync_sup": True, "gsync": 1, "next": 1, "boot": 100}

        def fake_run(op, params):
            env = hc.fw_env(op, params)
            if op == "gpu_set":
                if env["LANES_IGPU_NEXT"]:
                    hw["igpu"] = int(env["LANES_IGPU_NEXT"])
                if env["LANES_GSYNC_NEXT"]:
                    self.assertEqual(int(env["LANES_GSYNC_BEFORE"]), hw["gsync"])
                    hw["next"] = int(env["LANES_GSYNC_NEXT"])
                return "ok"
            return {k: hw[k] for k in ("igpu_sup", "igpu", "gsync_sup", "gsync")}

        def restart():
            hw["gsync"], hw["boot"] = hw["next"], hw["boot"] + 1000

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_elevated", return_value=True), \
                patch.object(hc, "fw_run", side_effect=fake_run), patch.object(hc, "_boot_id", side_effect=lambda: hw["boot"]):
            st = hc.gpu_switch_state()
            self.assertEqual((st["igpu_label"], st["gsync"], st["gsync_pending"]), ("Hybrid", 1, None))
            res = hc.set_gpu_switch(gsync=0)  # to Hybrid: pending, not an error
            self.assertEqual((res["gsync"], res["gsync_pending"], res["reboot_needed"], res["undo"]), (1, 0, True, True))
            rev = hc.set_gpu_switch(undo=True)  # undo before restarting cancels it
            self.assertEqual((rev["gsync_pending"], rev["undo"], hw["next"]), (None, False, 1))
            hc.set_gpu_switch(gsync=0)
            restart()
            st = hc.gpu_switch_state()
            self.assertEqual((st["gsync"], st["gsync_pending"], st["mux_result"]["ok"], st["undo"]), (0, None, True, True))
            back = hc.set_gpu_switch(undo=True)
            self.assertEqual((back["gsync_pending"], back["reboot_needed"]), (1, True))
            restart()
            self.assertEqual(hc.gpu_switch_state()["gsync"], 1)
            hc.set_gpu_switch(gsync=0)
            hw["next"] = 1  # firmware ignored it: reported after the restart, not hidden
            restart()
            self.assertFalse(hc.gpu_switch_state()["mux_result"]["ok"])
            self.assertEqual(hc.set_gpu_switch(igpu=1)["igpu"], 1)  # iGPU mode still confirmed at once
            with self.assertRaises(ValueError):
                hc.set_gpu_switch(igpu=9)

    def test_firmware_operations_refuse_anything_unexpected(self):
        bad = [("powershell", {}), ("gpu_read", {"x": 1}), ("gpu_set", {}), ("gpu_set", {"igpu": 7, "igpu_before": 0}),
               ("gpu_set", {"igpu": "1; rm", "igpu_before": 0}), ("gpu_set", {"gsync": True, "gsync_before": 0}),
               ("switch_set", {"name": "GetCPUTemp", "on": True}), ("switch_set", {"name": "winkey", "on": 1}),
               ("fan_mode_set", {"before": 2, "next": 224}), ("fan_mode_set", {"before": 2, "next": "255"}),
               ("fan_set", {"before": [1] * 10, "levels": [0] * 10}), ("fan_set", {"before": [1] * 10, "levels": [10] * 9}),
               ("fan_set", {"before": [1] * 10, "levels": [5, 4, 5, 5, 5, 5, 5, 5, 5, 5]}),
               ("fan_set", {"before": [1] * 10, "levels": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1]}),
               ("fan_set", {"before": [1] * 10, "levels": [2, 3, 4, 5, 6, 7, 8, 9, 10, 11]}),
               ("fan_set", {"before": "1,2", "levels": [1, 2, 3, 4, 5, 6, 7, 7, 7, 7]}), ("fan_read", [])]
        for op, p in bad:
            with self.assertRaises(ValueError, msg=(op, p)):
                hc.fw_env(op, p)
        env = hc.fw_env("fan_set", {"before": [1, 2, 3, 4, 5, 6, 7, 7, 7, 7], "levels": [2, 3, 4, 5, 6, 7, 8, 8, 9, 10]})
        self.assertEqual(env["LANES_FAN_NEXT"], "2,3,4,5,6,7,8,8,9,10")
        self.assertEqual(hc.fw_env("switch_set", {"name": "winkey", "on": True})["LANES_SW_SET"], "SetWinKeyStatus")

    def test_fan_mode_levels_readback_and_undo(self):
        fw = {"mode": 2, "levels": [1, 2, 3, 4, 5, 6, 7, 7, 7, 7], "bad": False}
        temps = "52,55,58,61,65,72,76,80,84,86"

        def fake_run(op, params):
            env = hc.fw_env(op, params)
            if op == "fan_read":
                return {"mode": fw["mode"], "levels": ",".join(map(str, fw["levels"])), "temps": temps}
            if op == "fan_mode_set":
                self.assertEqual(int(env["LANES_MODE_BEFORE"]), fw["mode"])
                fw["mode"] = int(env["LANES_MODE_NEXT"])
                return fw["mode"]
            if op == "fan_set":
                self.assertEqual(fw["mode"], 255)
                new = [int(v) for v in env["LANES_FAN_NEXT"].split(",")]
                fw["levels"] = [min(v, 7) for v in new] if fw["bad"] else new
                return ",".join(map(str, fw["levels"]))
            raise AssertionError(op)

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_elevated", return_value=True), \
                patch.object(hc, "fw_run", side_effect=fake_run):
            st = hc.fan_curve_state()
            self.assertEqual((st["mode_label"], st["custom"], st["temps"][0]), ("Balanced", False, 52))
            with self.assertRaisesRegex(ValueError, "Custom"):
                hc.apply_legion_fan_curve([2, 3, 4, 5, 6, 7, 8, 8, 9, 10])
            self.assertTrue(hc.set_fan_mode(255)["custom"])
            out = hc.apply_legion_fan_curve([2, 3, 4, 5, 6, 7, 8, 8, 9, 10])
            self.assertEqual(out["levels"], [2, 3, 4, 5, 6, 7, 8, 8, 9, 10])
            self.assertTrue(out["undo"])
            hc.apply_legion_fan_curve(out["levels"])
            hc.set_fan_mode(255)
            self.assertEqual(hc.apply_legion_fan_curve(undo=True)["levels"], [1, 2, 3, 4, 5, 6, 7, 7, 7, 7])
            fw["bad"] = True  # firmware clips the table: Lanes must put the old one back and say so
            with self.assertRaises(RuntimeError):
                hc.apply_legion_fan_curve([2, 3, 4, 5, 6, 7, 8, 8, 9, 10])
            self.assertEqual(fw["levels"], [1, 2, 3, 4, 5, 6, 7, 7, 7, 7])
            self.assertEqual(hc.set_fan_mode(undo=True)["mode"], 2)

    def test_firmware_needs_helper_when_not_elevated(self):
        with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_elevated", return_value=False), \
                patch("tweaks.admin_ready", return_value=False):
            self.assertIn("helper", hc.gpu_switch_state()["reason"])
            self.assertIn("helper", hc.fan_curve_state()["reason"])
        calls = []
        with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_elevated", return_value=False), \
                patch("tweaks.admin_ready", return_value=True), patch("tweaks.admin_old", return_value=False), \
                patch("tweaks.admin", side_effect=lambda cmd, **kw: calls.append((cmd, kw)) or {"ok": True, "value": {"igpu_sup": True, "igpu": 0, "gsync_sup": False}}):
            self.assertTrue(hc.gpu_switch_state()["supported"])
        self.assertEqual(calls[0][0], "fw")
        self.assertEqual(calls[0][1]["op"], "gpu_read")

    def test_keyboard_lighting_levels(self):
        hw = {"level": 0, "state": 1}

        def fake_ps(script, env=None):
            if "LANES_KBD_NEXT" in (env or {}):
                hw["level"] = int(env["LANES_KBD_NEXT"])
                return hw["level"]
            return dict(hw)

        with patch.object(hc, "is_legion", return_value=True), patch.object(hc.system_tools, "ps", side_effect=fake_ps), \
                patch("spectrum.brightness", return_value=dict(supported=False)):
            self.assertEqual(hc.keyboard_lighting()["level"], 0)
            res = hc.keyboard_lighting(2)
            self.assertEqual(res["level"], 2)
            self.assertTrue(res["undo"])
            back = hc.keyboard_lighting(undo=True)
            self.assertEqual(back["level"], 0)
            self.assertFalse(back["undo"])
            with self.assertRaises(ValueError):
                hc.keyboard_lighting(5)

    def test_keyboard_prefers_per_key_keyboard(self):
        calls = []
        fake = lambda level=None, undo=False: calls.append((level, undo)) or dict(supported=True, level=level or 4, max_level=9, undo=False)
        with patch.object(hc, "is_legion", return_value=True), patch("spectrum.brightness", side_effect=fake), \
                patch.object(hc.system_tools, "ps") as ps:
            self.assertEqual(hc.keyboard_lighting()["max_level"], 9)
            self.assertEqual(hc.keyboard_lighting(6)["level"], 6)
            ps.assert_not_called()
        self.assertEqual(calls, [(None, False), (None, False), (6, False)])

    def test_desktop_gpu_fan_control(self):
        nv = self.fake_nv()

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
