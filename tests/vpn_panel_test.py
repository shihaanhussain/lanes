import sys
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import vpn_panel as panel, proxies

key="a"*64
p=dict(id=key,scope="user",name="Laptop",status="disconnected",connected=False)
with patch.object(panel.vpn_windows,"profiles",side_effect=lambda:[p.copy()]), patch.object(panel.vpn_windows,"connect") as connect, patch.object(panel.vpn_windows,"disconnect") as disconnect, patch.object(panel,"vpn_retry") as retry:
    panel.label(key,"AU","Sydney",True,True)
    assert panel.snapshot()["profiles"][0]["label"]["favorite"]
    assert panel.snapshot()["preferred"]==key
    for bad in ("bad",None,"a"*63,"A"*64):
        try:panel.action(bad,"connect")
        except ValueError:pass
        else:raise AssertionError()
    connect.assert_not_called()
    panel.action(key,"connect")
    connect.assert_called_once_with(key)
    p.update(connected=True,status="connected")
    panel.action(key,"retry")
    retry.start.assert_called_once_with(key)
    retry.state.return_value={"id":key}
    panel.action(key,"disconnect")
    assert retry.stop.call_count==2
    disconnect.assert_called_once_with(key)
    with patch.object(panel.vpn_windows,"profiles",side_effect=RuntimeError("offline")):
        try:panel.action(key,"disconnect")
        except RuntimeError:pass
        else:raise AssertionError()
        assert retry.stop.call_count==3
    p.update(name="VPN Gate AU fake")
    for cmd in ("retry","connect"):
        try:panel.action(key,cmd)
        except ValueError:pass
        else:raise AssertionError()
    assert connect.call_count==1
for host in ["localhost","127.0.0.1","::1","::ffff:127.0.0.1"]:
    with patch.object(proxies,"_find",return_value=dict(host=host,kind="socks5",port=9050)),patch.object(proxies,"_put") as put:
        assert "Tor" in proxies.choose("torrents","fake")
        put.assert_not_called()
        with patch.object(proxies,"_use",return_value={"torrents":"fake"}):
            try:proxies.for_torrents()
            except proxies.Problem:pass
            else:raise AssertionError("Old Tor route was used")
print("PASS local labels, connection guards and proxy route restrictions")
