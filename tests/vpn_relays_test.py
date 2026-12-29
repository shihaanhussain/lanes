"""Offline fixtures for the opt-in public SSTP directory."""
from email.message import Message
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vpn_relays as v


def row(host="vpn123.opengw.net", port="443", code="US", protocol="MS-SSTP"):
    return (f"<tr><td><img src='../images/flags/{code}.png'/></td><td><b>{host}</b></td>"
            + "<td></td>" * 5
            + f"<td><a>{protocol}<br>Connect guide</a><p>SSTP Hostname :<br><b>{host}:{port}</b></p></td>"
            + "<td>VPN operator comment with vpn999.opengw.net:443</td></tr>")


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(v, "_cache", {}))
        self.enterContext(patch.object(v, "_expires", 0))
        self.client = self.enterContext(patch.object(v, "HTTPSConnection"))
        self.response = self.client.return_value.getresponse.return_value.__enter__.return_value
        self.response.headers = Message()
        self.response.headers["Content-Type"] = "text/html; charset=utf-8"
        self.response.getheader.return_value = "identity"
        self.response.status = 200
        self.response.length = None
        self.response.read1.side_effect = [row().encode(), b""]

    def test_only_explicit_refresh_contacts_fixed_authority(self):
        for key in ([], None, "vpn123.opengw.net:443", "1" * 64):
            with self.assertRaises(ValueError):
                v.resolve(key)
        self.client.assert_not_called()
        item, = v.profiles()
        self.assertRegex(item["id"], r"^[a-f0-9]{64}$")
        self.assertEqual(item["name"], "vpn123.opengw.net:443")
        self.assertEqual(item["code"], "US")
        self.assertEqual(set(item), {"id","name","code"})
        self.client.assert_called_once_with("www.vpngate.net", timeout=6)
        self.assertEqual(self.client.return_value.request.call_args.args, ("GET", "/en/"))
        item["name"] = "tampered"
        v.resolve(item["id"])["name"] = "tampered"
        self.assertEqual(v.resolve(item["id"])["name"], "vpn123.opengw.net:443")
        self.client.return_value.request.assert_called_once()

    def test_bad_candidates_ignored(self):
        bad = [row(host=h) for h in ("127.0.0.1","vpn1.opengw.net.evil","vpn1Xopengw.net",
               "https://vpn1.opengw.net","vpn-.opengw.net","vpn１.opengw.net", "vpn1.opengw.net/foo")]
        bad += [row(port=p) for p in ("0","0443","65536","123456","-1","443/","４４３")]
        bad += [row(code="ZZ"),row(code="us"),row(protocol="OpenVPN"),
                row().replace("vpn123.opengw.net:", "vpn999.opengw.net:")]
        self.response.read1.side_effect = [("".join(bad)+row(port="65535")*2).encode(), b""]
        profiles = v.profiles()
        self.assertEqual([r["name"] for r in profiles], ["vpn123.opengw.net:65535"])

    def test_list_cap(self):
        self.response.read1.side_effect = ["".join(row(host=f"vpn{i}.opengw.net") for i in range(170)).encode(),b""]
        self.assertEqual(len(v.profiles()), 150)

    def test_expiry_and_refresh(self):
        with patch.object(v.time,"monotonic",return_value=1000) as clock:
            first, = v.profiles()
            self.response.read1.side_effect = [row(port="1701").encode(), b""]
            second, = v.profiles()
            with self.assertRaises(ValueError):
                v.resolve(first["id"])
            clock.return_value += 899
            self.assertEqual(v.resolve(second["id"]), second)
            clock.return_value += 1
            with self.assertRaises(ValueError):
                v.resolve(second["id"])
            self.assertEqual(self.client.call_count, 2)

    def test_redirect_and_wrong_content(self):
        for status in (301,302,307,308,404,500):
            self.response.status = status
            with self.assertRaises(RuntimeError):
                v.profiles()
        self.assertEqual(self.client.call_count, 6)
        self.response.status = 200
        self.response.headers.replace_header("Content-Type", "application/javascript")
        with self.assertRaises(RuntimeError):
            v.profiles()
        self.response.read1.assert_not_called()

    def test_size_limits_and_malformed_list(self):
        self.response.length = v._MAX_BYTES + 1
        with self.assertRaises(RuntimeError):
            v.profiles()
        self.response.read1.assert_not_called()
        self.response.length = None
        for bad in ([b"x"*65536]*16 + [b"x"], [b"login",b""], [b"\xFF",b""]):
            self.response.read1.side_effect = bad
            with self.assertRaises(RuntimeError):
                v.profiles()

    def test_timeout_never_updates_cache(self):
        stop = threading.Event()
        with patch.object(v, "_TIMEOUT", .02), patch.object(v, "_download", side_effect=lambda: stop.wait(2) and row()):
            try:
                with self.assertRaisesRegex(RuntimeError, "too long"):
                    v.profiles()
                with self.assertRaisesRegex(RuntimeError, "in progress"):
                    v.profiles()
            finally:
                stop.set()
                self.assertTrue(v._fetching.acquire(timeout=2))
                v._fetching.release()
        self.assertEqual(v._cache, {})


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
