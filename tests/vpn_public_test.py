"""No live network, profile creation, settings launch or credential operations."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vpn_public as public

KEY = "f" * 64
SERVER = "vpn123.opengw.net:1443"


class PublicTest(unittest.TestCase):
    def setUp(self):
        self.relays = Mock(spec_set=["resolve"])
        self.relays.resolve.return_value = dict(id=KEY, code="JP", name=SERVER)
        self.enterContext(patch.dict(sys.modules, vpn_relays=self.relays))
        self.ps = self.enterContext(patch.object(public.system_tools, "ps"))
        self.launch = self.enterContext(patch.object(public.os, "startfile", create=True))
        self.overrides = {}
        def addition(script, timeout, env):
            self.assertEqual(script, public._ADD)
            self.assertNotIn(SERVER, script)
            self.assertEqual(timeout, 15)
            self.assertEqual(env["LANES_VPN_PUBLIC_SERVER"], SERVER)
            label = env["LANES_VPN_PUBLIC_LABEL"]
            self.assertRegex(label, r"^VPN Gate JP vpn123 [0-9a-f]{10}$")
            return dict(name=label,server=SERVER,same=True,scopeAll=False,login=False,
                        remember=False,protocol="Sstp",encryption="Required",status="Disconnected") | self.overrides
        self.ps.side_effect = addition

    def test_opaque_id_only(self):
        for key in (None, True, SERVER, "A"*64, "a"*65, [], {}, KEY+"\n"):
            self.assertFalse(public.add(key)["ok"])
        self.relays.resolve.assert_not_called()
        self.ps.assert_not_called()
        self.launch.assert_not_called()

    def test_invalid_or_expired_row(self):
        row = self.relays.resolve.return_value
        for bad in (None, {}, row|dict(id="a"*64),row|dict(code="jp"),row|dict(code="J;P")):
            self.relays.resolve.return_value = bad
            self.assertFalse(public.add(KEY)["ok"])
        self.relays.resolve.side_effect = ValueError("expired")
        self.assertFalse(public.add(KEY)["ok"])
        self.ps.assert_not_called()
        self.launch.assert_not_called()

    def test_reject_endpoints(self):
        for address in ("vpn123.opengw.net", "vpn123.opengw.net:0","vpn123.opengw.net:65536",
                        "vpn123.opengw.net:0443", "vpn123.opengw.net:４４３", "192.0.2.1:443",
                        "example.opengw.net:443", "vpn123.opengw.net.example.org:443", SERVER+"\n",
                        SERVER+"; echo", "https://"+SERVER, "vpn"+"1"*61+".opengw.net:443",None):
            self.relays.resolve.return_value["name"] = address
            self.assertFalse(public.add(KEY)["ok"])
        self.ps.assert_not_called()
        self.launch.assert_not_called()

    def test_user_profile_only_and_no_dial(self):
        result = public.add(KEY)
        self.assertTrue(result["ok"])
        self.assertIn("Never enter personal credentials",result["message"])
        self.relays.resolve.assert_called_once_with(KEY)
        self.ps.assert_called_once()
        self.launch.assert_called_once_with("ms-settings:network-vpn")
        script = public._ADD
        self.assertLess(script.index("Get-VpnConnection"),script.index("Add-VpnConnection"))
        self.assertIn("$shared in $false,$true",script)
        for flag in ("UseWinlogonCredential","RememberCredential","AllUserConnection"):
            self.assertIn(flag+" = $false",script)
        self.assertIn("TunnelType = 'Sstp'",script)
        self.assertIn("EncryptionLevel = 'Required'",script)
        for name in ("Set-VpnConnection","Remove-VpnConnection","-Force","rasdial","rasphone"):
            self.assertNotIn(name,script)

    def test_duplicate_and_backend_failure(self):
        self.ps.side_effect = None
        self.ps.return_value = "duplicate"
        self.assertFalse(public.add(KEY)["ok"])
        self.ps.side_effect = RuntimeError("private detail")
        result = public.add(KEY)
        self.assertFalse(result["ok"])
        self.assertNotIn("private detail",result["message"])
        self.launch.assert_not_called()

    def test_verify_before_opening_settings(self):
        for field, value in dict(name="other",server="other",same=False,scopeAll=True,login=True,
                                 remember=None,protocol="Automatic",encryption="Optional",status="Connected").items():
            self.overrides = {field:value}
            self.assertFalse(public.add(KEY)["ok"],field)
        self.launch.assert_not_called()

    def test_settings_launch_failure_does_not_duplicate_creation(self):
        self.launch.side_effect = OSError
        result = public.add(KEY)
        self.assertTrue(result["ok"])
        self.assertIn("Windows VPN settings",result["message"])
        self.ps.assert_called_once()

    def test_double_click_rejected(self):
        with public._lock:
            self.assertFalse(public.add(KEY)["ok"])
        self.ps.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
