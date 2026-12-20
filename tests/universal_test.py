"""Synthetic, no launch, installer or hardware changes."""
from pathlib import Path
from unittest.mock import patch
import unittest, sys, tempfile, xml.etree.ElementTree as ET
sys.path.insert(0,sys.argv[1] if len(sys.argv)>1 else str(Path(__file__).resolve().parents[1]))
import ai_launch, pc_report, lanes

class Universal(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder = Path(t.name)
        self.exe = self.folder / "Demo Tool.exe"
        self.exe.touch()
        p = patch.object(lanes, "submit")
        self.submit = p.start()
        self.addCleanup(p.stop)

    def enqueue(self, key, **opts):
        ai_launch.queue(dict(key=key, exe=str(self.exe), **opts))

    def test_no_git_needed(self):
        for key in ("claude","codex","antigravity","studio","custom"):
            self.enqueue(key)
            self.submit.assert_called_with([str(self.exe)], cwd=Path.home(),kind=self.submit.call_args.kwargs["kind"],heavy=False)

    def test_editor_folder(self):
        self.enqueue("antigravity", folder=str(self.folder))
        self.assertEqual(self.submit.call_args.args[0][-1],".")
        self.assertEqual(self.submit.call_args.kwargs["cwd"], self.folder)

    def test_models(self):
        self.enqueue("ollama", model="llama3.2:3b",heavy=True)
        self.assertEqual(self.submit.call_args.args[0][1:], ["run","llama3.2:3b"])
        self.assertTrue(self.submit.call_args.kwargs["heavy"])
        f=self.folder/"Model File.gguf"
        f.touch()
        self.enqueue("llama",model=str(f))
        self.assertIn(str(f), self.submit.call_args.args[0])

    def test_model_resources(self):
        model=self.folder/"Demo.gguf"
        model.touch()
        for key,params,args in [
            ("cpu",{},["--device","none","--gpu-layers","0"]),
            ("fit",dict(margin=2048),["--fit","on","--fit-target","2048"]),
            ("layers",dict(layers=12,context=8192),["--gpu-layers","12","--ctx-size","8192"])]:
            self.enqueue("llama",model=str(model),placement=key,**params)
            self.assertEqual(self.submit.call_args.args[0][-len(args):],args)
        for obj in (dict(placement="cpu",video=4),dict(placement="bad"),dict(placement="layers",layers=True),
                    dict(placement="fit",margin=-1),dict(context="8192")):
            with self.assertRaises(ValueError):ai_launch.gguf_options(obj)

    def test_invalid(self):
        for key,data in [("ollama",dict(model="--help")),("llama",dict(model="missing")),("codex",dict(tree=True,folder=str(self.folder),branch="../outside"))]:
            with self.assertRaises(ValueError):
                self.enqueue(key,**data)
        self.submit.assert_not_called()

    def test_dx(self):
        root=ET.fromstring("<DxDiag><SystemInformation><MachineId>hidden</MachineId><DirectXVersion>DX12</DirectXVersion></SystemInformation><DisplayDevices><DisplayDevice><CardName>GPU</CardName></DisplayDevice></DisplayDevices></DxDiag>")
        self.assertEqual(pc_report.parse(root),{"System":["DX12"],"Graphics and displays":["GPU"]})

    def test_actions(self):
        self.assertEqual(pc_report.suggestions(10,20,[],0),[])
        self.assertEqual(len(pc_report.suggestions(95,90,[dict(drive="C:",percent=99)],5)),4)

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
