"""Synthetic hardware tests for 1.41 controls (charge limit, rapid charge, GPU switch, fan control, lighting)."""
import ctypes, os, sys, unittest
from unittest.mock import patch, Mock
sys.path.insert(0, sys.argv[1])
import hardware_controls as hc, store


STEPS = [52, 55, 58, 61, 65, 72, 76, 80, 84, 86]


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
        nv.nvmlDeviceGetMinMaxFanSpeed.side_effect = self.limits(20, 100)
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

    @staticmethod
    def limits(minimum, maximum):
        def read(dev, low, high):
            low._obj.value, high._obj.value = minimum, maximum
            return 0
        return read

    def test_driver_target_range_and_missing_limits(self):
        nv = self.fake_nv()
        limits = nv.nvmlDeviceGetMinMaxFanSpeed
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            self.assertEqual(hc.desktop_gpu_fan()["minimum"], 30)
            for bad in (self.limits(0, 20), self.limits(60, 50), self.limits(0, 101), lambda *a: 3,
                        lambda *a: 0, OSError("driver unavailable")):
                limits.side_effect = bad
                self.assertFalse(hc.desktop_gpu_fan()["supported"])
                with self.assertRaisesRegex(RuntimeError, "range"):
                    hc.desktop_gpu_fan(70)
            limits.side_effect = self.limits(45, 90)
            state = hc.desktop_gpu_fan()
            self.assertEqual((state["minimum"], state["maximum"]), (45, 90))
            for invalid in (44, 91, 70.0, True):
                with self.assertRaises(ValueError):
                    hc.desktop_gpu_fan(invalid)
            nv.nvmlDeviceSetFanSpeed_v2.assert_not_called()
            self.start_guard.assert_not_called()
            hc.desktop_gpu_fan(45)
            hc.desktop_gpu_fan(90)
            nv.nvmlDeviceGetMinMaxFanSpeed = None
            self.assertTrue(hc.desktop_gpu_fan()["undo"])
            self.assertTrue(hc.desktop_gpu_fan(undo=True)["auto"])

    def test_external_controller_takes_next_fan_with_same_target(self):
        nv = self.fake_nv()
        manual = nv.nvmlDeviceSetFanSpeed_v2.side_effect

        def takeover(d, i, value):
            manual(d, ctypes.c_uint(1), value)
            return manual(d, i, value)

        nv.nvmlDeviceSetFanSpeed_v2.side_effect = takeover
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            with self.assertRaisesRegex(RuntimeError, "changed before"):
                hc.desktop_gpu_fan(70)
            nv.nvmlDeviceSetFanSpeed_v2.assert_called_once()
            nv.nvmlDeviceSetDefaultFanSpeed_v2.assert_called_once()
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_args.args[1].value, 0)
            self.assertFalse(store.get("nv_fan_override"))

    def test_retarget_preserves_unwritten_channel_taken_by_another_controller(self):
        nv = self.fake_nv()
        manual = nv.nvmlDeviceSetFanSpeed_v2.side_effect

        def takeover(d, i, value):
            manual(d, ctypes.c_uint(1), value)
            return manual(d, i, value)

        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            hc.desktop_gpu_fan(60)
            nv.nvmlDeviceSetFanSpeed_v2.side_effect = takeover
            with self.assertRaisesRegex(RuntimeError, "left untouched"):
                hc.desktop_gpu_fan(70)
            nv.nvmlDeviceSetDefaultFanSpeed_v2.assert_called_once()
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_args.args[1].value, 0)
            self.assertFalse(store.get("nv_fan_override"))

    def test_legacy_retarget_does_not_assume_a_write(self):
        nv = self.fake_nv()
        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            hc.desktop_gpu_fan(60)
            store.put("nv_fan_override", dict(gpu="GPU-A", fans=2, previous=60, target=70))
            nv.nvmlDeviceSetFanSpeed_v2.side_effect(1, ctypes.c_uint(1), ctypes.c_uint(70))
            with self.assertRaisesRegex(RuntimeError, "left untouched"):
                hc.desktop_gpu_fan(undo=True)
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count, 1)
            self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_args.args[1].value, 0)

            status = hc.desktop_gpu_fan()
            self.assertFalse(status["supported"])
            self.assertIn("manual control", status["reason"])

    def test_interrupted_retarget_restores_only_owned_channels(self):
        for second_target in (60, 70):
            nv = self.fake_nv()
            with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
                hc.desktop_gpu_fan(60)
                store.put("nv_fan_override", dict(gpu="GPU-A", fans=2, previous=60, target=70, attempted=1))
                for idx, value in enumerate((70, second_target)):
                    nv.nvmlDeviceSetFanSpeed_v2.side_effect(1, ctypes.c_uint(idx), ctypes.c_uint(value))
                self.assertTrue(hc.desktop_gpu_fan()["undo"])
                with self.assertRaisesRegex(RuntimeError, "Restore automatic cooling"):
                    hc.desktop_gpu_fan(80)
                if second_target == 60:
                    self.assertFalse(hc._fan_guard_step())
                    self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count, 2)
                else:
                    with self.assertRaisesRegex(RuntimeError, "left untouched"):
                        hc._fan_guard_step()
                    nv.nvmlDeviceSetDefaultFanSpeed_v2.assert_called_once()
                    self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_args.args[1].value, 0)
                self.assertFalse(store.get("nv_fan_override"))

    def test_final_check_of_all_policies_and_temperature(self):
        for overheating in (False, True):
            nv = self.fake_nv()
            manual = nv.nvmlDeviceSetFanSpeed_v2.side_effect

            def reset_first_or_heat(d, i, value):
                if i.value == 1:
                    if overheating:
                        nv.nvmlDeviceGetTemperature.side_effect = lambda d,i,p: setattr(p._obj, "value", 85) or 0
                    else:
                        nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect(d, ctypes.c_uint(0))
                return manual(d, i, value)

            nv.nvmlDeviceSetFanSpeed_v2.side_effect = reset_first_or_heat
            with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
                with self.assertRaisesRegex(RuntimeError, "Automatic cooling" if overheating else "verification"):
                    hc.desktop_gpu_fan(70)
                self.assertEqual(nv.nvmlDeviceSetDefaultFanSpeed_v2.call_count, 2 if overheating else 1)
                self.assertFalse(store.get("nv_fan_override"))

    def test_restore_verifies_all_channels_before_clearing_marker(self):
        nv = self.fake_nv()
        auto = nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect

        def coupled_fan(d, i):
            if i.value == 1:
                nv.nvmlDeviceSetFanSpeed_v2.side_effect(d, ctypes.c_uint(0), ctypes.c_uint(70))
            return auto(d, i)

        with patch.object(hc.gpu, "_init", return_value=(nv, 1)):
            hc.desktop_gpu_fan(70)
            nv.nvmlDeviceSetDefaultFanSpeed_v2.side_effect = coupled_fan
            with self.assertRaisesRegex(RuntimeError, "automatic control"):
                hc.desktop_gpu_fan(undo=True)
            self.assertTrue(store.get("nv_fan_override"))
            self.assertTrue(hc.desktop_gpu_fan(undo=True)["auto"])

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
        state = dict(supported=True, custom=True, levels=[5]*10, temps=STEPS)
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
        env = hc.fw_env("fan_set", {"before": [1, 2, 3, 4, 5, 6, 7, 7, 7, 7], "levels": [2, 3, 4, 5, 6, 7, 8, 8, 9, 10], "temps": STEPS})
        self.assertEqual(env["LANES_FAN_NEXT"], "2,3,4,5,6,7,8,8,9,10")
        self.assertEqual(env["LANES_FAN_STEPS"], "52,55,58,61,65,72,76,80,84,86")
        self.assertEqual(hc.fw_env("switch_set", {"name": "winkey", "on": True})["LANES_SW_SET"], "SetWinKeyStatus")

    def test_invalid_temperature_steps_leave_modes_readable_but_block_writes(self):
        for steps in ([], STEPS[:-1], STEPS[:-1] + [84], STEPS[:-1] + [127], [0] + STEPS[1:], STEPS[::-1]):
            with self.assertRaises(ValueError):
                hc.fw_env("fan_set", dict(before=[5]*10, levels=[6]*10, temps=steps))
            raw = dict(mode=255, levels="5,5,5,5,5,5,5,5,5,5", temps=",".join(map(str, steps)))
            with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_fw", return_value=raw) as fw:
                self.assertEqual(hc.fan_curve_state()["mode_label"], "Custom")
                self.assertFalse(hc.fan_curve_state()["temps"])
                with self.assertRaisesRegex(ValueError, "temperature steps"):
                    hc.apply_legion_fan_curve([6]*10)
                self.assertTrue(all(c.args == ("fan_read",) for c in fw.call_args_list))

    @unittest.skipUnless(sys.platform == "win32", "Windows PowerShell")
    def test_fan_helper_rechecks_power_and_active_sensor_table(self):
        # Replace every CIM operation with a local fake before running any PowerShell.
        script = (hc.FW_SCRIPTS["fan_set"].replace("Get-CimInstance", "Get-FakeDevice")
                  .replace("Invoke-CimMethod", "Invoke-FakeDevice").replace("Start-Sleep", "Wait-FakeDevice"))
        self.assertNotIn("cim", script.lower())
        env = hc.fw_env("fan_set", dict(before=[5]*10, levels=[6]*10, temps=STEPS))
        checks = r"""
function Get-FakeDevice($Namespace,$ClassName) {
  switch($ClassName) {
    'BatteryStatus' {return @{PowerOnline=($case -ne 'unplug' -and !$script:lost)}}
    'LENOVO_FAN_TABLE_DATA' {
      $steps=@(52,55,58,61,65,72,76,80,84,86,0)
      if($case -eq 'changed'){ $steps[3]=62 }
      $row=@{Active=($case -ne 'inactive');Mode=255;Fan_Id=1;Sensor_ID=4;
             SensorTable_Len=10;FanTable_Len=10;SensorTable_Data=$steps}
      if($case -eq 'duplicate'){return @($row,$row)}
      return $row
    }
    default {return @{Fake=$true}}
  }
}
function Invoke-FakeDevice($InputObject,$MethodName,$Arguments) {
  switch($MethodName){
    'Fan_Get_Table' {
      if($case -eq 'late'){ $script:lost=$true }
      if($case -eq 'post' -and $script:writes){throw 'AC required'}
      return @{ReturnValue=0;FanTable=$script:levels}
    }
    'GetSmartFanMode' {return @{ReturnValue=0;Data=255}}
    'Fan_Set_Table' {
      $script:writes++
      $script:levels=@(0..9 | ForEach-Object { [int]$Arguments.FanTable[6+2*$_] })
    }
    default {throw 'Unexpected method'}
  }
}
function Wait-FakeDevice($Milliseconds) {}
$results=@{}
foreach($case in 'ok','unplug','inactive','duplicate','changed','late','post'){
  $script:lost=$false
  $script:levels=@(5,5,5,5,5,5,5,5,5,5)
  $script:writes=0
  try { $reply = & {
""" + script + r"""
  } } catch { $reply='failed' }
  $results[$case]=@($script:writes,$reply)
}
$results | ConvertTo-Json -Compress
"""
        results = hc.system_tools.ps(checks, env={**os.environ, **env})
        self.assertEqual(results["ok"], [1, '"6,6,6,6,6,6,6,6,6,6"'])
        for case in ("unplug", "inactive", "duplicate", "changed", "late"):
            self.assertEqual(results[case], [0, '{"fan_write":"not_started"}'])
        self.assertEqual(results["post"], [1, "failed"])

    def test_legion_power_check_after_current_mode_read(self):
        script = (hc.FW_SCRIPTS["fan_mode_set"].replace("Get-CimInstance", "Get-FakeDevice")
                  .replace("Invoke-CimMethod", "Invoke-FakeDevice").replace("Start-Sleep", "Wait-FakeDevice"))
        self.assertNotIn("cim", script.lower())
        env = hc.fw_env("fan_mode_set", dict(before=2, next=3))
        checks = r"""
function Get-FakeDevice($Namespace,$ClassName) {
  if ($ClassName -eq 'BatteryStatus') {return @{PowerOnline=$script:online}}
  return @{Fake=$true}
}
function Invoke-FakeDevice($InputObject,$MethodName,$Arguments) {
  switch($MethodName){
    'GetSmartFanMode' {
      $script:online=$false
      return @{ReturnValue=0;Data=$script:mode}
    }
    'SetSmartFanMode' {
      $script:writes++
      $script:mode=$Arguments.Data
    }
    default {throw 'Unexpected method'}
  }
}
function Wait-FakeDevice($Milliseconds) {}
$results=@{}
foreach($case in '1','3','255'){
  $env:LANES_MODE_NEXT=$case
  $script:mode=2
  $script:online=$true
  $script:writes=0
  try { $reply = & {
""" + script + r"""
  } } catch { $reply=$_.Exception.Message }
  $results[$case]=@($script:writes,$reply)
}
$results | ConvertTo-Json -Compress
"""
        results = hc.system_tools.ps(checks, env={**os.environ, **env})
        self.assertEqual(results["1"], [1, "1"])
        for target in ("3", "255"):
            self.assertEqual(results[target], [0, '{"fan_write":"not_started"}'])

    def test_stale_fan_editor_or_undo_cannot_replace_a_new_table(self):
        from controls import Controls
        raw = dict(mode=255, levels="5,5,5,5,5,5,5,5,5,5", temps=",".join(map(str, STEPS)))
        stale = STEPS[:-1] + [90]
        store.put("legion_fan_undo", dict(before=[4]*9+[5], after=[5]*10, temps=stale))
        with patch.object(hc, "is_legion", return_value=True), patch.object(hc, "_fw", return_value=raw) as fw:
            self.assertFalse(hc.fan_curve_state()["undo"])
            for old in (dict(levels=[6]*10, temps=STEPS), dict(levels=[5]*10, temps=stale)):
                with self.assertRaisesRegex(ValueError, "changed"):
                    Controls().apply_fan_curve([7]*10, False, old)
            with self.assertRaisesRegex(ValueError, "changed"):
                hc.apply_legion_fan_curve(undo=True)
            self.assertTrue(all(c.args == ("fan_read",) for c in fw.call_args_list))

    def test_fan_mode_and_curve_need_consistent_final_state(self):
        initial = dict(supported=True, mode=255, custom=True, levels=[5]*10, temps=STEPS)
        for final in (dict(supported=False), dict(initial, custom=False, mode=2),
                      dict(initial, levels=[7]*10), dict(initial, levels=[6]*10, temps=STEPS[:-1] + [90])):
            with patch.object(hc, "fan_curve_state", side_effect=[initial, final]), \
                    patch.object(hc, "_fw", return_value="6,6,6,6,6,6,6,6,6,6") as fw:
                with self.assertRaisesRegex(RuntimeError, "verified"):
                    hc.apply_legion_fan_curve([6]*10)
                fw.assert_called_once_with("fan_set", before=[5]*10, levels=[6]*10, temps=STEPS)
        for reported in (True, 1):
            with patch.object(hc, "fan_curve_state", return_value=initial), patch.object(hc, "_fw", return_value=reported):
                with self.assertRaises(RuntimeError):
                    hc.set_fan_mode(1)

    def test_fan_undo_survives_reverted_or_unreadable_final_state(self):
        current = dict(supported=True, mode=255, custom=True, levels=[6]*10, temps=STEPS)
        mode = dict(before=2, after=255)
        curve = dict(before=[5]*10, after=[6]*10, temps=STEPS)
        for final in (current, dict(supported=False)):
            for key, saved, apply, result in (
                    ("legion_mode_undo", mode, hc.set_fan_mode, 2),
                    ("legion_fan_undo", curve, hc.apply_legion_fan_curve, hc._levels([5]*10))):
                with self.subTest(key=key, supported=final["supported"]):
                    store.put(key, saved)
                    with patch.object(hc, "fan_curve_state", side_effect=[current, final]), \
                            patch.object(hc, "_fw", return_value=result):
                        with self.assertRaisesRegex(RuntimeError, "verified"):
                            apply(undo=True)
                    self.assertEqual(store.get(key), saved)

    def test_reverted_fan_change_keeps_previous_undo(self):
        current = dict(supported=True, mode=255, custom=True, levels=[6]*10, temps=STEPS)
        for key, saved, apply, target, result in (
                ("legion_mode_undo", dict(before=2, after=255), hc.set_fan_mode, 1, 1),
                ("legion_fan_undo", dict(before=[5]*10, after=[6]*10, temps=STEPS),
                 hc.apply_legion_fan_curve, [7]*10, hc._levels([7]*10))):
            with self.subTest(key=key):
                store.put(key, saved)
                with patch.object(hc, "fan_curve_state", return_value=current), \
                        patch.object(hc, "_fw", return_value=result):
                    with self.assertRaisesRegex(RuntimeError, "verified"):
                        apply(target)
                self.assertEqual(store.get(key), saved)

    def test_interrupted_legion_write_keeps_the_matching_undo(self):
        # No receipt means the write may or may not have landed. Refresh must
        # not write anything and Undo must use the one matching live state.
        for mode in (True, False):
            for landed in (False, True):
                key, apply, target, previous = (
                    ("legion_mode_undo", hc.set_fan_mode, 1, dict(before=2, after=255))
                    if mode else
                    ("legion_fan_undo", hc.apply_legion_fan_curve, [7]*10,
                     dict(before=[5]*10, after=[6]*10, temps=STEPS)))
                store.put(key, previous)
                live = dict(mode=255, levels=hc._levels([6]*10), temps=",".join(map(str, STEPS)))
                writes = []

                def firmware(op, **params):
                    if op == "fan_read":
                        return dict(live)
                    writes.append(params)
                    if landed or len(writes) > 1:
                        if mode:
                            live["mode"] = params["next"]
                        else:
                            live["levels"] = hc._levels(params["levels"])
                    if len(writes) == 1:
                        raise TimeoutError("No receipt")
                    return live["mode" if mode else "levels"]

                with self.subTest(key=key, landed=landed), patch.object(hc, "is_legion", return_value=True), \
                        patch.object(hc, "_fw", side_effect=firmware):
                    with self.assertRaises(TimeoutError):
                        apply(target)
                    status = hc.fan_curve_state()
                    self.assertTrue(status["mode_undo" if mode else "undo"])
                    self.assertEqual(len(writes), 1)
                    restored = apply(undo=True)
                    self.assertEqual(restored["mode" if mode else "levels"],
                                     previous["after" if landed else "before"])
                    self.assertEqual(len(writes), 2)
                    self.assertFalse(restored["mode_undo" if mode else "undo"])
                    self.assertIsNone(store.get(key))

    def test_interrupted_legion_undo_cannot_replay_an_older_change(self):
        # The forward change landed, but neither request received a reply.
        # Undo may be retried only when the first Undo did not take effect.
        for mode in (True, False):
            for restored in (False, True):
                key, apply, target, previous = (
                    ("legion_mode_undo", hc.set_fan_mode, 3, dict(before=1, after=2))
                    if mode else
                    ("legion_fan_undo", hc.apply_legion_fan_curve, [7]*10,
                     dict(before=[5]*10, after=[6]*10, temps=STEPS)))
                store.put(key, previous)
                live = dict(mode=2 if mode else 255, levels=hc._levels([6]*10), temps=",".join(map(str, STEPS)))
                writes = []

                def firmware(op, **params):
                    if op == "fan_read":
                        return dict(live)
                    writes.append(params)
                    if len(writes) != 2 or restored:
                        if mode:
                            live["mode"] = params["next"]
                        else:
                            live["levels"] = hc._levels(params["levels"])
                    if len(writes) <= 2:
                        raise TimeoutError("Lost reply")
                    return live["mode" if mode else "levels"]

                with self.subTest(key=key, restored=restored), patch.object(hc, "is_legion", return_value=True), \
                        patch.object(hc, "_fw", side_effect=firmware):
                    with self.assertRaises(TimeoutError):
                        apply(target)
                    with self.assertRaises(TimeoutError):
                        apply(undo=True)
                    self.assertEqual(hc.fan_curve_state()["mode_undo" if mode else "undo"], not restored)
                    if not restored:
                        apply(undo=True)
                    with self.assertRaises(ValueError):
                        apply(undo=True)
                    self.assertEqual(len(writes), 2 if restored else 3)
                    self.assertEqual(hc.fan_curve_state()["mode" if mode else "levels"], previous["after"])

    def test_fan_preflight_refusal_is_not_an_interrupted_write(self):
        current = dict(supported=True, mode=255, custom=True, levels=[6]*10, temps=STEPS)
        for key, prior, apply, target in (
                ("legion_mode_undo", dict(before=2, after=255), hc.set_fan_mode, 3),
                ("legion_fan_undo", dict(before=[5]*10, after=[6]*10, temps=STEPS),
                 hc.apply_legion_fan_curve, [7]*10)):
            for saved in (None, prior):
                with self.subTest(key=key, saved=bool(saved)), patch.object(hc, "fan_curve_state", return_value=current):
                    store.put(key, saved)
                    with patch.object(hc, "_fw", return_value={"fan_write":"not_started"}):
                        with self.assertRaisesRegex(RuntimeError, "No fan write"):
                            apply(target)
                    self.assertEqual(store.get(key), saved)
                    # An old helper or a readback error can produce the same
                    # words after writing. Never use free text as a refusal.
                    with patch.object(hc, "_fw", side_effect=RuntimeError("AC required")):
                        with self.assertRaisesRegex(RuntimeError, "AC required"):
                            apply(target)
                    self.assertEqual(store.get(key)["after"], target)

    def test_legion_helper_refusal_and_repeat_timeouts(self):
        current = dict(supported=True, mode=255, custom=True, levels=[6]*10, temps=STEPS)
        for key, saved, apply, target in (
                ("legion_mode_undo", dict(before=2, after=255), hc.set_fan_mode, 1),
                ("legion_fan_undo", dict(before=[5]*10, after=[6]*10, temps=STEPS),
                 hc.apply_legion_fan_curve, [7]*10)):
            store.put(key, saved)
            with self.subTest(key=key), patch.object(hc, "fan_curve_state", return_value=current), \
                    patch.object(hc, "_fw", side_effect=[hc.NeedsHelper(), TimeoutError(), TimeoutError()]):
                with self.assertRaises(hc.NeedsHelper):
                    apply(target)
                self.assertEqual(store.get(key), saved)
                for _ in range(2):
                    with self.assertRaises(TimeoutError):
                        apply(target)
                    self.assertEqual(store.get(key)["previous"], saved)

    def test_legion_write_requires_durable_undo_first(self):
        current = dict(supported=True, mode=255, custom=True, levels=[6]*10, temps=STEPS)
        for apply, target, result in ((hc.set_fan_mode, 1, 1),
                                      (hc.apply_legion_fan_curve, [7]*10, hc._levels([7]*10))):
            with self.subTest(target=target), patch.object(hc, "fan_curve_state", return_value=current), \
                    patch.object(store, "put", side_effect=OSError("disk full")), \
                    patch.object(hc, "_fw", return_value=result) as fw:
                with self.assertRaises(OSError):
                    apply(target)
                fw.assert_not_called()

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
            self.assertIsNone(store.get("legion_fan_undo"))
            fw["bad"] = True  # firmware clips the table: Lanes must put the old one back and say so
            with self.assertRaises(RuntimeError):
                hc.apply_legion_fan_curve([2, 3, 4, 5, 6, 7, 8, 8, 9, 10])
            self.assertEqual(fw["levels"], [1, 2, 3, 4, 5, 6, 7, 7, 7, 7])
            self.assertEqual(hc.set_fan_mode(undo=True)["mode"], 2)
            self.assertIsNone(store.get("legion_mode_undo"))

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
