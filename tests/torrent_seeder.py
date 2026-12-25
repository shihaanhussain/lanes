"""For torrents_real_test.py, run by the engine's own Python: makes torrents and shares them on this PC only."""
import json, sys, time
from pathlib import Path
import libtorrent as lt

root, tracker = Path(sys.argv[1]), sys.argv[2]
ses = lt.session({"listen_interfaces": "127.0.0.1:0", "enable_dht": False, "enable_upnp": False, "enable_natpmp": False, "enable_lsd": False})
out = {}
for kind, flag in (("v1", lt.create_torrent.v1_only), ("v2", lt.create_torrent.v2_only), ("both", 0)):
    base = root / kind
    files = [lt.create_file_entry(str(p.relative_to(base)), p.stat().st_size) for p in sorted(base.rglob("*")) if p.is_file()]
    t = lt.create_torrent(files, 65536, flag)
    t.add_tracker(tracker)
    lt.set_piece_hashes(t, str(base))
    data = lt.bencode(t.generate())
    (root / f"{kind}.torrent").write_bytes(data)
    p = lt.load_torrent_buffer(data)
    p.save_path = str(base)
    h = ses.add_torrent(p)
    h.set_upload_limit(int(sys.argv[3]))  # a limit on the session does not hold for addresses on this PC
    out[kind] = lt.make_magnet_uri(h)
while not all(h.status().is_seeding for h in ses.get_torrents()):
    time.sleep(.05)
print(json.dumps(out), flush=True)
sys.stdin.read()
