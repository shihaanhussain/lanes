"""Lanes' torrent engine: libtorrent (BSD licence, the one qBittorrent uses) in a process and a Python of its own.

torrents.py starts it and talks to it in JSON, one line each way, over its input and output. Nothing listens for commands,
and it ends when Lanes does. It only does what it is told: what may be saved, and where, is decided in torrents.py."""
import json, os, queue, sys, threading, time
from pathlib import Path

import libtorrent as lt

F = lt.torrent_flags
CELLS = 216
want, held, saved = {}, {}, {}  # by key: the wanted pieces, the handle, where its progress is kept
wire = sys.stdout.buffer
listen = sys.argv[1] if len(sys.argv) > 1 else ""
ses = None
proxied = False


def until(kinds, key, seconds):
    """The next notice of these kinds for one torrent, or None. Others are noted on the way."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ses.wait_for_alert(100)
        hit = None
        for a in ses.pop_alerts():
            if isinstance(a, kinds) and hit is None and getattr(a, "handle", None) == held.get(key):
                hit = a
                yield a
    yield None


def keep(key, seconds=5):
    h = held[key]
    if not h.is_valid() or not h.torrent_file():
        return
    h.save_resume_data(F_SAVE)
    a = next(until((lt.save_resume_data_alert, lt.save_resume_data_failed_alert), key, seconds))
    if isinstance(a, lt.save_resume_data_alert):
        path = Path(saved[key])
        tmp = path.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with tmp.open("xb") as f:
            f.write(lt.write_resume_data_buf(a.params))
        tmp.replace(path)


F_SAVE = lt.save_resume_flags_t.flush_disk_cache


def road(host="", port=0, user="", word=""):
    """Before any torrent: straight to the others, or everything through one SOCKS5 proxy. With a proxy nothing here is asked
    of or told to anyone directly: no DHT, and names are looked up by the proxy."""
    global ses, proxied
    if ses is not None:
        raise ValueError("Route already set")
    proxied = bool(host)
    settings = {"listen_interfaces": "" if host else listen or "0.0.0.0:0,[::]:0",
                "enable_upnp": False, "enable_natpmp": False, "enable_lsd": False, "enable_dht": not (host or listen),
                "alert_mask": lt.alert.category_t.error_notification | lt.alert.category_t.storage_notification
                | lt.alert.category_t.status_notification, "active_downloads": -1, "active_seeds": -1, "active_limit": -1}
    if host:
        settings.update(proxy_type=int(lt.proxy_type_t.socks5_pw if user else lt.proxy_type_t.socks5),
                        proxy_hostname=host, proxy_port=port, proxy_username=user, proxy_password=word,
                        proxy_hostnames=True, proxy_peer_connections=True, proxy_tracker_connections=True,
                        anonymous_mode=True, enable_incoming_tcp=False, enable_incoming_utp=False)
    ses = lt.session(settings)


def limits(down, up, peers):
    ses.apply_settings({"download_rate_limit": down, "upload_rate_limit": up})
    for h in held.values():
        h.set_max_connections(peers)


def load(source):
    data = Path(source).read_bytes()
    try:
        return lt.load_torrent_buffer(data)
    except RuntimeError:  # from a magnet link: a v2 torrent's piece list isn't in it and comes from the others
        return lt.read_resume_data(b"d11:file-format22:libtorrent resume file" + b"12:file-versioni1e" + data[1:])


def add(key, folder, progress, magnet="", source="", files=None, placed=None, peers=50):
    """files: {path in the torrent: size}, the ones to get. placed: where they already are once finished, by the same path."""
    if key in held:
        raise ValueError("already here")
    link = lt.parse_magnet_uri(magnet) if magnet else None
    if not source:
        p = link
        p.flags |= F.default_dont_download  # only the list of files, until some are chosen
        want[key] = []
    else:
        p = load(source)
        t = p.ti
        if link:  # the list of files came from others, without the link's trackers
            p.trackers = link.trackers
        if Path(progress).exists():
            try:
                old = lt.read_resume_data(Path(progress).read_bytes())
                if old.info_hashes == t.info_hashes():
                    p.have_pieces, p.verified_pieces, p.unfinished_pieces = old.have_pieces, old.verified_pieces, old.unfinished_pieces
            except (RuntimeError, OSError):
                pass  # it checks the files instead
        index = names(t)
        if any(n not in index or index[n][1] != size for n, size in files.items()):
            raise ValueError("file list")
        p.file_priorities = [0] * t.num_files()
        chosen = {index[n][0] for n in files}
        p.file_priorities = [4 if i in chosen else 0 for i in range(t.num_files())]
        if placed:
            p.renamed_files = {index[n][0]: path for n, path in placed.items()}
            p.flags |= F.upload_mode  # finished: it may give, never write
        fs, size, pieces = t.files(), t.piece_length(), set()
        for i in chosen:
            if fs.file_size(i):
                first = fs.file_offset(i) // size
                last = (fs.file_offset(i) + fs.file_size(i) - 1) // size
                if last - first > 430000 or len(pieces) + last - first > 450000:
                    raise ValueError("piece count")
                pieces.update(range(first, last + 1))
        want[key] = sorted(pieces)
    if proxied:
        p.flags |= F.override_web_seeds
        p.url_seeds, p.http_seeds = [], []
    p.save_path = folder
    p.max_connections = peers
    p.flags &= ~(F.auto_managed | F.paused)
    held[key], saved[key] = ses.add_torrent(p), progress


def names(t):
    fs = t.files()
    index, seen = {}, set()
    for i in range(fs.num_files()):
        if fs.file_flags(i) & lt.file_storage.flag_pad_file:
            continue
        path = fs.file_path(i).replace("\\", "/")
        if path.casefold() in seen or ":" in path or any(p in ("", ".", "..") for p in path.split("/")):
            raise ValueError("file list")
        seen.add(path.casefold())
        index[path] = i, fs.file_size(i)
    return index


def place(key, to):
    """Move finished files, one by one, to where the user wants them. It never replaces a file."""
    h = held[key]
    h.set_flags(F.upload_mode)
    h.flush_cache()
    index = names(h.torrent_file())
    left = {index[n][0]: n for n in to}
    kinds = (lt.file_renamed_alert, lt.file_rename_failed_alert)
    for i, n in left.copy().items():
        Path(to[n]).parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(to[n]):
            raise FileExistsError(n)
        h.rename_file(i, to[n])
        a = next(until(kinds, key, 60))
        if not isinstance(a, lt.file_renamed_alert):
            raise OSError(a.error.value() if a else 0, "rename")
    keep(key)


def drop(key):
    if key not in held:
        return
    h = held[key]
    h.pause()
    keep(key)
    ses.remove_torrent(h)
    end = time.monotonic() + 5
    while time.monotonic() < end:  # its files are free once this is said
        ses.wait_for_alert(100)
        if any(isinstance(a, lt.torrent_removed_alert) for a in ses.pop_alerts()):
            break
    for d in (held, saved, want):
        d.pop(key, None)


def cells(h, s, pieces):
    have = s.pieces
    if not pieces or not have:
        return "0" * min(CELLS, len(pieces) or 1)
    busy = {q["piece_index"] for q in h.get_download_queue()}
    n = min(CELLS, len(pieces))
    out = []
    for c in range(n):
        part = pieces[c * len(pieces) // n:(c + 1) * len(pieces) // n]
        got = sum(have[i] for i in part)
        out.append("1" if got * 2 > len(part) or got == len(part) else "2" if any(i in busy for i in part) else "0")
    return "".join(out)


def state():
    out = {}
    for key, h in held.items():
        s = h.status()
        t = h.torrent_file()
        row = dict(done=s.total_wanted_done, size=s.total_wanted, down=s.download_payload_rate, up=s.upload_payload_rate, given=s.total_payload_upload,
                   people=s.num_peers, checking=s.state in (s.checking_files, s.checking_resume_data), finished=bool(t) and s.is_finished and s.state in (s.finished, s.seeding),
                   error=s.errc.message() if s.errc.value() else "", full=s.errc.value() == 112, cells="")
        if t and not want[key]:
            row["info"] = bool(s.has_metadata)
        elif t:
            row["cells"] = cells(h, s, want[key])
        out[key] = row
    return out


def meta(key, to):
    """A magnet link's list of files, as the bytes its hash is made from."""
    info = held[key].torrent_file().info_section()
    Path(to).write_bytes(b"d4:info" + info + b"e")


def main():
    lines = queue.Queue()

    def read():
        for line in sys.stdin.buffer:
            lines.put(line)
        lines.put(None)
    threading.Thread(target=read, daemon=True).start()
    todo = dict(road=road, limits=limits, add=add, place=place, drop=drop, state=state, meta=meta, hello=lambda: lt.__version__)
    kept = time.monotonic()
    while True:
        try:
            line = lines.get(timeout=5)
        except queue.Empty:
            line = b""
        if ses is not None:
            ses.pop_alerts()
        if line is None:
            break
        if line:
            ask = json.loads(line)
            try:
                reply = dict(ok=True, value=todo[ask["do"]](**ask.get("with", {})))
            except FileExistsError:
                reply = dict(ok=False, why="exists")
            except OSError as e:
                reply = dict(ok=False, why="exists" if e.errno in (17, 80, 183) else "full" if e.errno in (28, 112) else "disk")
            except Exception as e:
                reply = dict(ok=False, why="bad")
            wire.write(json.dumps(reply | {"id": ask["id"]}).encode() + b"\n")
            wire.flush()
        if time.monotonic() - kept > 60:  # so a power cut loses a minute at most
            for key in list(held):
                if held[key].need_save_resume_data():
                    keep(key, 2)
            kept = time.monotonic()
    for key in list(held):
        try:
            held[key].pause()
            keep(key, 2)
        except Exception:
            pass
    os._exit(0)


if __name__ == "__main__":
    main()
