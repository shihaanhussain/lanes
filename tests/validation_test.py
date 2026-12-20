import sys,unittest,struct,binascii,tempfile
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,sys.argv[1])
import input_panel as ip,action_keys as keys,system_tools as st,thermal_panel as thermal,store,lanes

class Validation(unittest.TestCase):
    def test_boolean(self):
        self.assertEqual(st.ps(st.LEGION_STATUS+"""
$r=@($true,$false,[int]0,[uint32]0,[int]1,$null,'0')|ForEach-Object {Test-LegionSuccess ([pscustomobject]@{ReturnValue=$_})}
ConvertTo-Json -InputObject $r
"""),[True,False,True,True,False,False,False])

    def test_mode_readback(self):
        with patch.object(thermal,"supported",return_value=True),patch.object(st,"ps",return_value=True):
            with self.assertRaises(RuntimeError):
                thermal.set_mode(2,1)

    def test_mute(self):
        api=Mock()
        api.sound_now.return_value={"mute":True,"mic_mute":True}
        with patch.object(keys,"load",return_value={"31":["both"]}):
            keys.execute(31,api,Mock())
            api.sound_now.assert_called_once_with({"mute":True,"mic_mute":True})
            api.sound_now.return_value={"mute":True}
            with self.assertRaises(ValueError):
                keys.execute(31,api,Mock())

    def test_backup(self):
        p={"enabled":[1],"index":33,"format":8,"device":[1,1,"Test"]}
        data=bytes(range(253))
        data+=struct.pack(">H",binascii.crc_hqx(data,65535))
        def packet(m,index,op,params):
            self.assertEqual((index,op),(33,5))
            slot,offset=struct.unpack(">HH",params)
            self.assertEqual(slot,1)
            return data[offset:offset+16]
        with tempfile.TemporaryDirectory() as root,patch.object(lanes,"HOME",Path(root)),patch.object(ip.hid,"_mouse",return_value=Mock()),patch.object(ip,"inspect",return_value=p),patch.object(ip,"packet",side_effect=packet):
            with self.assertRaises(ValueError):
                ip.snapshot(p,2)
            with self.assertRaises(ValueError):
                ip.snapshot({},1)
            b=ip.snapshot(p,1)
            self.assertEqual(Path(b["path"]).read_bytes(),data)
            self.assertTrue(ip.snapshot(p,1,True)["same"])
            Path(b["path"]).write_bytes(bytes(255))
            self.assertFalse(ip.snapshot(p,1,True)["same"])
            data=bytes(255)
            with self.assertRaises(ValueError):
                ip.snapshot(p,1)

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
