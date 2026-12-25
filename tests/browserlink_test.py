"""The browser button: the address an address bar shows, the private channel, the messages a browser sends and the
registry entries (under a stand-in key). No browser is opened and the clipboard isn't touched.
Usage: py browserlink_test.py <lanes dir> <work dir>"""
import json, os, struct, subprocess, sys, uuid, winreg
from pathlib import Path

WORK = Path(sys.argv[2]) / "browserlinktest"
os.environ["LANES_HOME"] = str(WORK / uuid.uuid4().hex[:8])
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import browserlink as b, cli

b.SOFT = rf"Software\LanesTest-{uuid.uuid4().hex[:8]}"
results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def there(who):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{b.SOFT}\{b.KEYS[who]}\NativeMessagingHosts\{b.NAME}") as k:
            return winreg.QueryValueEx(k, "")[0]
    except OSError:
        return ""


def browser_sends(m):  # what a browser does: starts the program named in the registry and writes one message
    p = json.loads(Path(there("Chrome")).read_text(encoding="utf-8"))["path"]
    raw = json.dumps(m).encode()
    r = subprocess.run(["cmd.exe", "/d", "/c", p], input=struct.pack("<I", len(raw)) + raw, capture_output=True, timeout=30, creationflags=0x08000000)
    n = struct.unpack("<I", r.stdout[:4])[0]
    assert len(r.stdout) == 4 + n, r
    return json.loads(r.stdout[4:])


for shown, want in {"youtube.com/watch?v=1": "https://youtube.com/watch?v=1", "https://a.example/x": "https://a.example/x", "http://a.example": "http://a.example",
                    "example.com": "https://example.com", "how to cook rice": "", "chrome://settings": "", "about:blank": "", "rice": "", "": "",
                    "file:///C:/x.html": "", "javascript:alert(1)": "", "example.com and more": ""}.items():
    check(f"the address bar showing “{shown}”", b.address(shown) == want, b.address(shown))
check("a window that isn't a browser is told", b.page(0) == ("", b.NO_PAGE))

m = json.loads((b.FOLDER / "manifest.json").read_text(encoding="utf-8"))
check("the add-on asks for the least it needs", sorted(m["permissions"]) == ["activeTab", "contextMenus", "nativeMessaging"] and "host_permissions" not in m and "content_scripts" not in m)
check("the add-on and Lanes agree on names", b.NAME in (b.FOLDER / "background.js").read_text(encoding="utf-8") and m["browser_specific_settings"]["gecko"]["id"] == b.FIREFOX_ID)

got = []
link = b.Link(lambda url, page: got.append((url, page)) or ("" if "good" in url else "That site isn't supported."))
b.hook()
check("each browser can find Lanes", all(Path(there(w)).is_file() for w in b.KEYS))
check("only Lanes' own add-on may call", json.loads(Path(there("Chrome")).read_text())["allowed_origins"] == [f"chrome-extension://{b.chrome_id()}/"])
r = browser_sends({"url": "https://good.example/v", "page": "", "browser": "Chrome"})
check("Lanes closed is told", not r["ok"] and "Open Lanes" in r["text"], r)
link.start()
r = browser_sends({"url": "https://good.example/v?a=1&b=%20c", "page": "https://good.example/", "browser": "Chrome"})
check("a link arrives whole", r["ok"] and got == [("https://good.example/v?a=1&b=%20c", "https://good.example/")], (r, got))
check("Lanes knows which browser it was", list(link.seen) == ["Chrome"])
r = browser_sends({"url": "https://other.example/", "browser": "Nobody"})
check("a refusal comes back in words", not r["ok"] and r["text"] == "That site isn't supported.", r)
check("nonsense is refused", not browser_sends([1, 2])["ok"])
got.clear()
check("nothing but a download can be asked for", not cli.ask(["mode", "gaming"], "browser")["ok"] and not cli.ask(["tidy", "--go", "", ""], "browser")["ok"] and not got)
good = cli.key_file("browser").read_bytes()
cli.key_file("browser").write_bytes(b"0" * 64)
try:
    cli.ask(["add", "https://good.example/", "", ""], "browser")
    refused = False
except cli.Away:
    refused = True
check("without the key nothing gets in", refused and not got)
cli.key_file("browser").write_bytes(good)
check("the command line stays off", not cli.KEY.exists())
link.stop()
b.unhook()
check("switched off, nothing is left", not any(there(w) for w in b.KEYS) and not (cli.HOME / "link").exists() and not cli.key_file("browser").exists())
for key in [rf"{b.SOFT}\{k}{t}" for k in b.KEYS.values() for t in (r"\NativeMessagingHosts", "")] + [rf"{b.SOFT}\{x}" for x in ("Google", "Microsoft", "BraveSoftware")] + [b.SOFT]:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        pass
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(not all(results))
