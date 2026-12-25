"""Synthetic GPU vendor, per-game tuning, driver verification and HWiNFO sensor tests (1.44)."""
import ctypes as c, struct, sys, unittest
from contextlib import contextmanager
from unittest.mock import patch, Mock
sys.path.insert(0, sys.argv[1])
import gpu_vendors as gv, store


class GPUVendorsTest(unittest.TestCase):
    def test_missing_adapter(self):
        before = [dict(name="a",version="1",status="OK"),dict(name="b",version="1",status="OK")]
        self.assertFalse(gv.verify_driver_update(before,[dict(before[0],version="2")])["verified"])
    def setUp(self):
        store.delete("nv_game_tuning_undo")

    def test_nvidia_per_game_tuning_and_undo(self):
        settings = {}

        def fake_call(code, h, *args):
            if code == 0x73BF8338:  # GetSetting
                sid = args[1].value
                if sid not in settings:
                    raise gv.nvidia_caps.MissingSetting()
                cfg = args[2].contents
                cfg.id = sid
                cfg.type = 0
                cfg.value[0] = settings[sid]
            elif code == 0x577DD202:  # SetSetting
                cfg = args[1].contents
                settings[cfg.id] = cfg.value[0]
            elif code == 0x53F0381E:  # RestoreDefault
                settings.pop(args[1].value, None)

        @contextmanager
        def fake_session():
            yield fake_call, c.c_void_p(1)

        with patch.object(gv.graphics_pref, "preference", return_value={"path": r"C:\Games\Shooter.exe"}), \
                patch.object(gv.nvidia_caps, "session", fake_session), \
                patch.object(gv.nvidia_caps, "resolve", return_value=(c.c_void_p(2), "Shooter", "shooter.exe")):
            cur = gv.nvidia_game_tuning(r"C:\Games\Shooter.exe")
            self.assertIsNone(cur["values"]["low_latency"])
            # Set Low Latency = Ultra (2)
            res = gv.nvidia_game_tuning(r"C:\Games\Shooter.exe", "low_latency", 2)
            self.assertEqual(res["values"]["low_latency"], 2)
            self.assertTrue(res["undo"])
            # Reject invalid setting value
            with self.assertRaises(ValueError):
                gv.nvidia_game_tuning(r"C:\Games\Shooter.exe", "low_latency", 9)
            # Undo restores default (None)
            undone = gv.nvidia_game_tuning(r"C:\Games\Shooter.exe", "low_latency", undo=True)
            self.assertIsNone(undone["values"]["low_latency"])
            self.assertFalse(undone["undo"])

    def test_amd_and_intel_fake_dlls(self):
        # Absent DLLs fail gracefully
        missing = lambda _: (_ for _ in ()).throw(OSError("not found"))
        self.assertFalse(gv.amd_adl_status(missing)["available"])
        self.assertFalse(gv.intel_igcl_status(missing)["available"])

        # Fake AMD ADL2 DLL
        fake_adl = Mock()
        fake_adl.ADL2_Main_Control_Create.return_value = 0

        def count_fn(ctx, out_ptr):
            out_ptr._obj.value = 2
            return 0

        fake_adl.ADL2_Adapter_NumberOfAdapters_Get.side_effect = count_fn
        with patch.object(gv.graphics_cards, "adapters", return_value=[{"vendor": "AMD", "name": "Radeon RX 7900"}]):
            amd = gv.amd_adl_status(lambda _: fake_adl)
            self.assertTrue(amd["available"])
            self.assertEqual(amd["adl_adapter_slots"], 2)
            self.assertEqual(len(amd["adapters"]), 1)

        # Fake Intel ControlLib DLL
        fake_igcl = Mock()
        fake_igcl.ctlInit = Mock()
        fake_igcl.ctlEnumerateDevices = Mock()
        with patch.object(gv.graphics_cards, "adapters", return_value=[{"vendor": "Intel", "name": "Intel Arc A770"}]):
            intel = gv.intel_igcl_status(lambda _: fake_igcl)
            self.assertTrue(intel["available"])
            self.assertEqual(len(intel["adapters"]), 1)

    def test_driver_update_verification(self):
        before = [{"name": "RTX 4090", "version": "32.0.15.6000", "status": "OK", "error": 0, "pnp": "PCI\\NV"}]
        same = [{"name": "RTX 4090", "version": "32.0.15.6000", "status": "OK", "error": 0, "pnp": "PCI\\NV"}]
        newer = [{"name": "RTX 4090", "version": "32.0.15.7200", "status": "OK", "error": 0, "pnp": "PCI\\NV"}]
        broken = [{"name": "RTX 4090", "version": "32.0.15.7200", "status": "Error", "error": 43, "pnp": "PCI\\NV"}]
        self.assertFalse(gv.verify_driver_update(before, same)["verified"])
        self.assertTrue(gv.verify_driver_update(before, newer)["verified"])
        self.assertFalse(gv.verify_driver_update(before, broken)["verified"])

    def test_hwinfo_shared_memory_parser(self):
        # Construct valid minimal HWiNFO v2 buffer with 1 Fan reading and 1 Motherboard Temp reading
        r_off, r_sz, r_cnt = 44, 316, 2
        buf = bytearray(r_off + r_sz * r_cnt)
        struct.pack_into("<IIIqIIIIII", buf, 0, gv.HWINFO_SIG, 1, 0, 1000, 44, 0, 0, r_off, r_sz, r_cnt)
        # Entry 0: Fan 1420 RPM
        struct.pack_into("<III", buf, r_off, 3, 0, 1)
        buf[r_off + 12:r_off + 20] = b"CPU Fan\x00"
        buf[r_off + 268:r_off + 272] = b"RPM\x00"
        struct.pack_into("<d", buf, r_off + 284, 1420.0)
        # Entry 1: VRM Temp 52.5 C
        b2 = r_off + r_sz
        struct.pack_into("<III", buf, b2, 1, 0, 2)
        buf[b2 + 12:b2 + 21] = b"VRM MOS\x00\x00"
        buf[b2 + 268:b2 + 270] = b"C\x00"
        struct.pack_into("<d", buf, b2 + 284, 52.5)
        parsed = gv.parse_hwinfo_buffer(buf)
        self.assertEqual(parsed, {"CPU Fan": "1420 RPM", "VRM MOS": "52.5 C"})
        self.assertEqual(gv.parse_hwinfo_buffer(b"invalid"), {})


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
