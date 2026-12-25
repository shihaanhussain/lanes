"""Search on stand-in files this test makes itself. No real folder is indexed and no file is opened.
Usage: py finder_test.py <lanes dir> <work dir>"""
import os, shutil, sqlite3, sys, time, zipfile
from pathlib import Path

WORK = Path(sys.argv[2]) / "findertest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import finder, store, tobin

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def names(q):
    return [i["name"] for i in finder.search(q)["items"]]


def put(rel, data):
    p = D / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return p


D = WORK / "docs"
D.mkdir(parents=True)
put("notes.txt", "The landlord quoted a price for the kitchen renovation.")
put("日本.md", "これは検索のテストです")
put("wide.txt", "zebra crossing".encode("utf-16"))
put("passwords.txt", "hunter2secret")
put("id_rsa", "KEYDATA"); put("server.pem", "KEYDATA"); put(".env", "KEYDATA")
put("bad.pdf", b"%PDF-1.4 garbage")
put("tool.exe", b"MZ")
put("node_modules/pkg/index.js", "landlord")
put("Riot Games/VALORANT/config.txt", "landlord")
put("kept/diary.txt", "landlord")
put("sub/old.log", "landlord")
os.utime(D / "sub/old.log", (time.time() - 90 * 86400,) * 2)
hidden = put("hidden.txt", "landlord")
import ctypes
ctypes.windll.kernel32.SetFileAttributesW(str(hidden), 2)
with zipfile.ZipFile(D / "report.docx", "w") as z:
    z.writestr("word/document.xml", "<w:p><w:t>Quarterly</w:t> <w:t>indexing &amp; budget</w:t></w:p>")
before = {p: p.stat().st_mtime_ns for p in D.rglob("*") if p.is_file()}

check("nothing chosen: nothing found, no index made", finder.search("x")["items"] == [] and not finder.db_path().exists())
check("a folder is added once", finder.add_root(str(D)) == "" and finder.add_root(str(D / "sub")) != "" and finder.roots() == [str(D)])
check("Windows, network and missing folders are refused", all(finder.add_root(p) for p in ("C:\\Windows", r"\\server\share", str(WORK / "no"), "docs")))
check("Riot's folder is refused", finder.add_root(str(D / "Riot Games")) != "")
kept = [str(D / "kept")]
check("the index is built", finder.build(finder.roots(), kept, False))
check("words inside notes, Word files and UTF-16 text", names("landlord")[0] == "notes.txt" and names("quarterly budget") == ["report.docx"] and names("zebra") == ["wide.txt"])
check("Japanese is found without spaces", names("検索") == ["日本.md"])
check("typing half a word finds it", "notes.txt" in names("kitchen reno"))
r = finder.search("lanldord")
check("a typo is put right and said", r["meant"] == "landlord" and r["items"])
s = finder.search("landlord price")["items"][0]["snippet"]
check("the matching words are marked", "\x02landlord\x03" in s and "\x02price\x03" in s, repr(s))
check("kept, hidden, Riot and node_modules files stay out", sorted(names("landlord")) == ["notes.txt", "old.log"], names("landlord"))
check("password files are listed by name only", names("passwords") == ["passwords.txt"] and names("hunter2secret") == [])
check("key files aren't listed", not names("KEYDATA") and not names("id_rsa") and not names("server.pem"))
check("a damaged PDF is listed by name", names("type:pdf") == ["bad.pdf"])
check("filters", names("landlord modified:7d") == ["notes.txt"] and names("landlord in:sub") == ["old.log"] and names("landlord ext:log") == ["old.log"]
      and names("landlord -kitchen") == ["old.log"] and names("name:rep") == ["report.docx"] and names("size:>1gb") == [])
check("odd input is safe", all("error" not in finder.search(q) for q in ('"', '"a', "* AND (", "-", ":", "type:", "size:x", "%", "_", "\\", "a" * 900, "NEAR(", "'; DROP TABLE files")))
db = sqlite3.connect(finder.db_path())
check("no private text in the index file", b"hunter2secret" not in finder.db_path().read_bytes() and b"KEYDATA" not in finder.db_path().read_bytes())

# changes
put("notes.txt", "Now it says walrus instead, a longer line than before.")
(D / "wide.txt").unlink()
finder.build(finder.roots(), kept, False)
check("a changed file is read again, a deleted one leaves", names("walrus") == ["notes.txt"] and "notes.txt" not in names("landlord") and names("zebra") == [])
db.execute("UPDATE files SET how='cloud' WHERE name='notes.txt'"); db.commit()
finder.build(finder.roots(), kept, False)
check("a cloud file is read once it is on the PC", db.execute("SELECT how FROM files WHERE name='notes.txt'").fetchone()[0] == "text")
os.rename(D, WORK / "away")
finder.build(finder.roots(), kept, False)
check("an unplugged drive keeps its entries", names("walrus") == ["notes.txt"])
os.rename(WORK / "away", D)
n = [0]


def once():
    n[0] += 1
    return n[0] < 3


check("indexing stops when asked", finder.build([str(D)], kept, False, once) is False)

# scanned PDFs and Office files from before 2007
from PIL import Image, ImageDraw, ImageFont
page = Image.new("RGB", (1240, 1754), "white")
ImageDraw.Draw(page).text((120, 200), "Invoice from Greenfield Plumbing", fill="black", font=ImageFont.truetype("arial.ttf", 48))
page.save(D / "scan.pdf", resolution=150)
for f in ("old.doc", "old.xls"):
    shutil.copy(Path(__file__).parent / "samples" / f, D / f)
finder.build(finder.roots(), kept, False)
how = lambda n: db.execute("SELECT how FROM files WHERE name=?", (n,)).fetchone()[0]
check("a scanned PDF waits while reading pictures is off", how("scan.pdf") == "scan" and names("plumbing") == [])
check("old Word and Excel files are read", names("greenhouse") == ["old.doc"] and names("marmalade") == ["old.xls"], (how("old.doc"), how("old.xls")))
eyes = finder.Ocr()
if eyes.page(str(D / "scan.pdf"), 0):
    finder.build(finder.roots(), kept, True)
    check("a scanned PDF is read once pictures are on", names("plumbing") == ["scan.pdf"] and how("scan.pdf") == "text", how("scan.pdf"))
    check("a page that isn't there is safe", eyes.page(str(D / "scan.pdf"), 9) == "" and eyes.page(str(D / "bad.pdf"), 0) == "" and "Greenfield" in eyes.page(str(D / "scan.pdf"), 0))
else:
    print("SKIP reading scans: this Windows has no text recognition")
eyes.close()
db.execute("UPDATE files SET how='name' WHERE name='old.doc'"); db.execute("UPDATE body SET text='old.doc' WHERE rowid=(SELECT id FROM files WHERE name='old.doc')")
db.execute("DELETE FROM meta WHERE key='reads'"); db.commit()
finder.build(finder.roots(), kept, False)
check("files an older Lanes knew by name only are read again", names("greenhouse") == ["old.doc"])

# a document that keeps crashing the indexer
db.execute("UPDATE files SET how='new' WHERE name='report.docx'")
db.execute("INSERT OR REPLACE INTO stuck VALUES (?, 2)", (str(D / "report.docx"),)); db.commit()
finder.build(finder.roots(), kept, False)
check("a document that crashed it twice is left out", db.execute("SELECT how FROM files WHERE name='report.docx'").fetchone()[0] == "skip")

# opening
calls = []
finder.subprocess = type("P", (), {"Popen": staticmethod(lambda c, **k: calls.append(c))})
os.startfile, real = lambda p: calls.append(("open", p)), os.startfile
check("only listed files open", finder.open_file("C:\\Windows\\notepad.exe") != "" and not calls)
check("a program is shown, not run", finder.open_file(str(D / "tool.exe")) != "" and "/select," in calls[-1])
check("a document opens", finder.open_file(str(D / "notes.txt")) == "" and calls[-1][0] == "open")
check("risky kinds count as programs", all(finder.runs("a." + e) for e in ("exe", "BAT", "ps1", "js", "lnk", "url", "scr", "hta", "jnlp", "msi")) and not finder.runs("a.pdf"))
import subprocess
finder.subprocess, os.startfile = subprocess, real

# the separate process
finder.busy[0] = lambda: False
finder.update(force=True)
end = time.time() + 40
while finder.state()["running"] and time.time() < end:
    time.sleep(0.1)
st = finder.state()
check("the indexing process finishes", st["done"] and not st["running"] and not st["error"], st)
check("kept files enter once the keep list is empty", tobin.keep_list() == [] and "diary.txt" in names("landlord"))
db.close()
finder.remove_root(str(D))
finder.build(finder.roots(), [], False)
check("a removed folder leaves nothing behind", names("walrus") == [] and finder.state()["files"] == 0)
c = sqlite3.connect(finder.db_path()); c.execute("PRAGMA wal_checkpoint(TRUNCATE)"); c.close()
check("not even in the file on disk", b"walrus" not in finder.db_path().read_bytes())
check("the index can be deleted", finder.clear() == "" and not finder.db_path().exists())
finder.stop()
finder.add_root(str(D)); finder.update(force=True); time.sleep(0.5)
check("nothing starts while Lanes closes", finder._S["proc"] is None and not finder.state()["running"])
check("no user file changed", all(p.stat().st_mtime_ns == t for p, t in before.items() if p.exists() and p.name not in ("notes.txt",)))
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
