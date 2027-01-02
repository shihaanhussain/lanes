"""Screen recording, and still pictures out of a video. The work is done by ffmpeg, which the user gets on the Downloads page.

Recording runs in the picker's small process (`shots.py --shots`): ffmpeg takes the picture, Windows' own sound system gives what
the PC plays and the microphone, and the three are put together when you stop. A small mark with a Stop button shows that it's
recording; Windows leaves that mark out of the video. If Lanes ends, the recording ends and is kept. Nothing leaves this PC.
Lanes doesn't record while a game's mode is on. Copy-protected films come out black, and Lanes doesn't work around that.
"""
import ctypes, json, os, re, shutil, subprocess, sys, threading, time
from ctypes import wintypes as w
from pathlib import Path

import shots, worker as helpers

NOWIN = 0x08000000
GIF_MOST = 60  # seconds; a longer GIF is too big to be of use
FILMS = (".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".wmv", ".ts", ".m2ts", ".mpg", ".mpeg", ".gif", ".flv", ".3gp")
_LOCK = threading.Lock()
_S = {"state": "", "since": 0, "error": "", "last": "", "proc": None}  # state: "", "picking", "recording", "saving"
_FILM = {"path": "", "info": {}, "busy": False, "stop": False, "done": 0, "of": 0, "saved": [], "error": ""}
_FF = {"at": 0.0, "path": ""}


# ---------- Lanes' side ----------
def ffmpeg():
    """ffmpeg's path when it's here and Windows lets it run, else ""."""
    if time.monotonic() - _FF["at"] < 3:
        return _FF["path"]
    import dltools
    p = dltools.find("ffmpeg")
    path = str(p) if p and dltools.runs(p) else ""
    _FF.update(at=time.monotonic(), path=path)
    return path


def options():
    import store
    o = store.get("recorder")
    o = o if isinstance(o, dict) else {}
    return {"kind": o.get("kind") if o.get("kind") in ("mp4", "gif") else "mp4", "sound": o.get("sound", True) is True,
            "mic": o.get("mic", False) is True, "fps": o.get("fps") if o.get("fps") in (30, 60) else 60}


def set_option(name, value):
    import store
    if name not in options():
        return "That isn't a setting Lanes knows."
    store.put("recorder", {**options(), name: value})
    return "" if options()[name] == value else "Lanes can't record that way."


def state():
    s = {k: v for k, v in _S.items() if k != "proc"}
    return {**s, "secs": int(time.time() - s["since"]) if s["state"] == "recording" else 0, "ready": bool(ffmpeg()), "options": options()}


def start(what):
    """Record an "area" (or a window) the user picks, or the "screen" the pointer is on. "" when under way, else why not."""
    if what not in ("area", "screen"):
        return "That isn't something Lanes can record."
    if shots.busy[0]():
        return "Recording is off while a game's mode is on."
    tool = ffmpeg()
    if not tool:
        return "Recording needs ffmpeg. Get it on this page first."
    with _LOCK:
        import replay
        if replay.busy():
            return "Stop instant replay before starting a recording."
        if _S["state"]:
            return "Lanes is recording already."
        _S.update(state="picking", error="", last="", stop=False)
    threading.Thread(target=_run, args=(what, tool, options()), daemon=True).start()
    return ""


def _run(what, tool, o):
    import store
    end, p = {}, None
    try:
        box = None
        if what == "area":
            got = shots.pick("record")
            if not got.get("box"):
                end = {"error": got.get("error", "")}
                return
            box = got["box"]
        out = str(shots.fresh("Recording", "." + o["kind"]))
        if _S.get("stop"):
            return
        p = shots._spawn({"do": "take", "box": box, "out": out, "ffmpeg": tool, "how": store.get("recorder_how") or "", **o})
        with _LOCK:
            _S["proc"] = p
            stopping = _S.get("stop")
        if stopping:
            stop()
        for line in p.stdout:
            m = json.loads(line)
            if m.get("on"):
                _S.update(state="recording", since=time.time())
                store.put("recorder_how", m["on"])
            elif m.get("saving"):
                _S["state"] = "saving"
            else:
                end = m
        p.wait(20)
        end = end or {"error": "The recording stopped by itself."}
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        if p and p.poll() is None:
            try:
                p.stdin.close()  # it stops and saves what it has
                p.wait(60)
            except (OSError, subprocess.TimeoutExpired):
                helpers.end(p)
        end = {"error": f"The recording didn't work: {e}"}
    finally:
        _S.update(state="", proc=None, error=end.get("error", ""), last=Path(end["path"]).name if end.get("path") else "")
        if done[0]:
            done[0](_S["last"], _S["error"])


done = [None]  # Lanes' own "it's saved" notice: done(name, error)


def stop():
    """End the recording and keep it. True when there was one."""
    with _LOCK:
        p = _S["proc"]
        early = not p and _S["state"] == "picking"
        if early:
            _S["stop"] = True
    if early:
        if picker := shots._PICKING[0]:
            helpers.end(picker)  # nothing is left on the screen to choose
        return True
    if not p or p.poll() is not None:
        return False
    try:
        p.stdin.write("stop\n")
        p.stdin.flush()
    except (OSError, ValueError):
        return False
    return True


# ---------- the recording's own process ----------
class GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


class FORMAT(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", w.WORD), ("ch", w.WORD), ("rate", w.DWORD), ("bps", w.DWORD), ("align", w.WORD), ("bits", w.WORD), ("more", w.WORD)]


PP = ctypes.POINTER(ctypes.c_void_p)


def _guid(s):
    g = GUID()
    ctypes.OleDLL("ole32").CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
    return g


def _com(o, n, types, *a, back=ctypes.HRESULT):
    """Method n of a Windows object."""
    return ctypes.WINFUNCTYPE(back, ctypes.c_void_p, *types)(ctypes.cast(o, ctypes.POINTER(PP))[0][n])(o, *a)


class Sound:
    """What the PC plays, or the microphone, straight from Windows into one sound file. Silence is filled in by the clock:
    Windows sends nothing while nothing plays."""

    def __init__(self, tool, path, mic):
        self.tool, self.path, self.mic, self.error, self.t0, self.end = tool, path, mic, "", 0, 0
        self.ready, self.quit = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self.go, daemon=True)
        self.thread.start()

    def go(self):
        try:
            self.take()
        except OSError as e:
            self.error = str(e)
        self.ready.set()

    def take(self):
        ref, ole = ctypes.byref, ctypes.OleDLL("ole32")
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        every, dev, client, cap, pf = (ctypes.c_void_p() for _ in range(5))
        ole.CoCreateInstance(ref(_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 1, ref(_guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")), ref(every))
        _com(every, 4, [ctypes.c_int, ctypes.c_int, PP], int(self.mic), 0, ref(dev))
        _com(dev, 3, [ctypes.c_void_p, w.DWORD, ctypes.c_void_p, PP], ref(_guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")), 1, None, ref(client))
        _com(client, 8, [PP], ref(pf))
        f = ctypes.cast(pf, ctypes.POINTER(FORMAT))[0]
        ch, rate, align = f.ch, f.rate, f.align
        _com(client, 3, [ctypes.c_int, w.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p], 0, 0 if self.mic else 0x20000, 5_000_000, 0, pf, None)
        _com(client, 14, [ctypes.c_void_p, PP], ref(_guid("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")), ref(cap))
        enc = subprocess.Popen([self.tool, "-v", "error", "-y", "-f", {16: "s16le", 24: "s24le"}.get(f.bits, "f32le"), "-ar", str(rate), "-ac", str(ch), "-i", "-",
                                "-ac", "2", "-c:a", "flac", self.path], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
        _com(client, 10, [])
        self.t0, wrote = time.perf_counter(), 0
        self.ready.set()

        def fill(upto):  # silence up to a moment
            nonlocal wrote
            n = int((upto - self.t0) * rate) - wrote
            while n > 0:
                k = min(n, rate)
                enc.stdin.write(bytes(k * align))
                wrote, n = wrote + k, n - k
        try:
            while not self.quit.is_set():
                n = w.UINT()
                _com(cap, 5, [ctypes.POINTER(w.UINT)], ref(n))
                if not n.value:
                    if time.perf_counter() - self.t0 - wrote / rate > .5:
                        fill(time.perf_counter() - .25)
                    time.sleep(.008)
                    continue
                p, k, fl, pos, at = ctypes.c_void_p(), w.UINT(), w.DWORD(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
                _com(cap, 3, [PP, ctypes.POINTER(w.UINT), ctypes.POINTER(w.DWORD), ctypes.c_void_p, ctypes.c_void_p], ref(p), ref(k), ref(fl), ref(pos), ref(at))
                data = bytes(k.value * align) if fl.value & 2 else ctypes.string_at(p, k.value * align)
                _com(cap, 4, [w.UINT], k.value)
                when = at.value / 1e7  # the same clock as perf_counter
                if when - self.t0 - wrote / rate > .03:
                    fill(when)
                enc.stdin.write(data)
                wrote += k.value
            fill(self.end)
        finally:
            _com(client, 11, [])
            enc.stdin.close()
            enc.wait(30)

    def stop(self, when):
        self.end = when
        self.quit.set()
        self.thread.join(40)
        return not self.error and os.path.isfile(self.path) and os.path.getsize(self.path) > 0


def output_of(monitor):
    """Which graphics card and which of its outputs shows a screen: (card, output, turned), or None."""
    class DESC(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar * 32), ("box", shots.RECT), ("on", w.BOOL), ("turn", ctypes.c_uint), ("monitor", ctypes.c_void_p)]
    fac = ctypes.c_void_p()
    if ctypes.windll.dxgi.CreateDXGIFactory1(ctypes.byref(_guid("{770aae78-f26f-4dba-a829-253c83d1b387}")), ctypes.byref(fac)):
        return None
    for card in range(16):
        a = ctypes.c_void_p()
        if _com(fac, 12, [w.UINT, PP], card, ctypes.byref(a), back=ctypes.c_long):
            return None
        for n in range(16):
            o, d = ctypes.c_void_p(), DESC()
            if _com(a, 7, [w.UINT, PP], n, ctypes.byref(o), back=ctypes.c_long):
                break
            if not _com(o, 7, [ctypes.c_void_p], ctypes.byref(d), back=ctypes.c_long) and d.monitor == monitor:
                return card, n, d.turn > 1
    return None


def ways(box, screen, output, fps):
    """The ways to record a box, best first: {name: ffmpeg's arguments}. Each PC can do some of them; the first that works is used."""
    l, t, r, b = box
    W, H = (r - l) // 2 * 2, (b - t) // 2 * 2
    enc = {"nvenc": ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"], "amf": ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", "22", "-qp_p", "24"],
           "qsv": ["-c:v", "h264_qsv", "-global_quality", "23"], "mf": ["-c:v", "h264_mf", "-rate_control", "quality", "-quality", "75"],
           "x264": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]}
    first = "setpts='if(lt(N,60),print(RTCTIME-(PTS-STARTPTS)*TB*1000000,16)*0,0)+PTS'"  # says when it began, to line the sound up with
    out = {}
    inside = l >= screen[0] and t >= screen[1] and r <= screen[2] and b <= screen[3]
    if output and inside and not output[2]:
        dev = ["-init_hw_device", f"d3d11va=d:{output[0]}", "-filter_hw_device", "d"]
        dup = f"ddagrab=output_idx={output[1]}:framerate={fps}:video_size={W}x{H}:offset_x={l - screen[0]}:offset_y={t - screen[1]}"
        for e in ("nvenc", "amf"):
            out["card " + e] = [*dev, "-filter_complex", f"{dup},{first}", *enc[e]]
        for e in ("nvenc", "qsv", "mf", "x264"):
            out["copy " + e] = [*dev, "-filter_complex", f"{dup},{first},hwdownload,format=bgra,format={'nv12' if e in ('mf', 'qsv') else 'yuv420p'}", *enc[e]]
    for e in ("nvenc", "x264"):
        out["plain " + e] = ["-f", "gdigrab", "-framerate", str(min(fps, 30)), "-offset_x", str(l), "-offset_y", str(t), "-video_size", f"{W}x{H}", "-i", "desktop", "-vf", first, "-pix_fmt", "yuv420p", *enc[e]]
    return out


class Take:
    """One recording, from the first picture to the finished file."""

    def __init__(self, ask):
        self.ask, self.tool, self.out = ask, ask["ffmpeg"], Path(ask["out"])
        self.box = ask["box"] or shots.monitor(*shots.pointer())[:4]
        self.work = self.out.parent / f".recording {os.getpid()}"
        self.proc, self.how, self.sounds, self.frames = None, "", [], 0

    def begin(self):
        l, t, r, b, mon = shots.monitor((self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2)
        self.work.mkdir(parents=True)
        ctypes.windll.kernel32.SetFileAttributesW(str(self.work), 2)
        if self.ask["kind"] != "gif":
            self.sounds = [Sound(self.tool, str(self.work / f"{n}.mka"), n == "mic") for n in ("sound", "mic") if self.ask[n]]
            for s in self.sounds:
                s.ready.wait(5)
        try:
            output = output_of(mon)
        except OSError:
            output = None
        every = ways(self.box, (l, t, r, b), output, self.ask["fps"])
        for how in sorted(every, key=lambda k: k != self.ask.get("how")):
            self.proc = subprocess.Popen([self.tool, "-hide_banner", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", *every[how], "-g", str(self.ask["fps"] * 2), "-f", "matroska", str(self.work / "picture.mkv")],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", creationflags=NOWIN)
            self.frames, self.t0, going = 0, 0, threading.Event()
            threading.Thread(target=self.clock, args=(self.proc,), daemon=True).start()
            threading.Thread(target=self.follow, args=(self.proc, going), daemon=True).start()
            going.wait(6)
            if self.proc.poll() is None and self.frames:
                self.how = how
                return True
            helpers.end(self.proc)
        return False

    def follow(self, proc, going):
        for line in proc.stdout:
            if line.startswith("frame=") and line[6:].strip().isdigit() and proc is self.proc:
                self.frames = int(line[6:])
                if self.frames:
                    going.set()
        going.set()

    def clock(self, proc):
        """The first picture's moment on the sound's clock. ffmpeg prints the time of day in millionths of a second; the first
        pictures can wait while the encoder starts, so the earliest answer is the true one."""
        for line in proc.stderr:
            m = re.search(r"\b(1\d{15}(?:\.\d+)?|1\.\d+e\+15)\b", line)
            if m:
                at = float(m[1]) / 1e6 - time.time() + time.perf_counter()
                self.t0 = min(self.t0 or at, at)

    def alive(self):
        return self.proc.poll() is None and shutil.disk_usage(self.out.parent).free > 1_000_000_000

    def finish(self):
        """Stop, put picture and sound together. "" or why not."""
        when = time.perf_counter()
        try:
            self.proc.stdin.write("q")
            self.proc.stdin.flush()
            self.proc.wait(20)
        except (OSError, subprocess.TimeoutExpired):
            helpers.end(self.proc)
        pic = str(self.work / "picture.mkv")
        long = info(self.tool, pic).get("secs", 0)
        heard = [s for s in self.sounds if s.stop(when)]
        if not long:
            if Path(pic).is_file() and Path(pic).stat().st_size:
                return self._keep_picture(pic)
            return "Nothing was recorded."
        if self.ask["kind"] == "gif":
            look = "fps=15,scale='min(960,iw)':-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
            cmd = ["-i", pic, "-filter_complex", look, "-loop", "0"]
        else:
            cmd = ["-i", pic]
            began = self.t0 or when - long
            for s in heard:
                skip = began - s.t0
                cmd += [*(["-ss", f"{skip:.3f}"] if skip > 0 else ["-itsoffset", f"{-skip:.3f}"]), "-i", s.path]
            if len(heard) > 1:
                cmd += ["-filter_complex", "[1:a][2:a]amix=inputs=2:duration=longest:normalize=0[a]", "-map", "0:v", "-map", "[a]"]
            elif heard:
                cmd += ["-map", "0:v", "-map", "1:a"]
            cmd += ["-c:v", "copy", *(["-c:a", "aac", "-b:a", "192k"] if heard else []), "-t", f"{long:.3f}", "-movflags", "+faststart"]
        part = self.work / ("done" + self.out.suffix)
        try:
            r = subprocess.run([self.tool, "-v", "error", "-nostdin", "-y", *cmd, str(part)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", creationflags=NOWIN)
        except OSError:
            return self._keep_picture(pic)
        if r.returncode or not part.is_file():
            return self._keep_picture(pic)
        self.out = self._publish(part, self.out)
        return ""

    def _keep_picture(self, pic):
        kept = self._publish(pic, self.out.with_suffix(".mkv"))
        return f"Lanes couldn't finish the recording. It kept the raw video file: {kept.name}"

    @staticmethod
    def _publish(part, dest):
        for n in range(1, 1000):
            path = dest if n == 1 else dest.with_stem(f"{dest.stem} ({n})")
            try:
                os.rename(part, path)  # Windows refuses to replace an existing file
                return path
            except FileExistsError:
                continue
        raise OSError("There are too many recordings with this name.")

    def clean(self):
        for f in ("picture.mkv", "sound.mka", "mic.mka", "done.mp4", "done.gif"):
            (self.work / f).unlink(missing_ok=True)
        try:
            self.work.rmdir()
        except OSError:
            pass


def hide(win):
    """Leave a window out of every recording and screenshot."""
    u = ctypes.windll.user32
    u.GetParent.restype = ctypes.c_void_p
    u.SetWindowDisplayAffinity(ctypes.c_void_p(u.GetParent(ctypes.c_void_p(win.winfo_id())) or win.winfo_id()), 0x11)


def worker(ask):
    """Record until Stop, "stop" from Lanes, or Lanes' own end. Answers {"on"}, {"saving"}, then {"path"} or {"error"}."""
    import tkinter as tk
    import boxes, lanelook
    say = lambda **m: print(json.dumps(m), flush=True)
    take, quit_ = Take(ask), threading.Event()
    threading.Thread(target=lambda: (sys.stdin.readline(), quit_.set()), daemon=True).start()
    k, c = shots.scale_at(*take.box[:2]), lanelook.DARK
    root = boxes.hidden_root(tk)
    font = (lanelook.fonts(root)[0], -round(14 * k))
    l, t, r, b, _ = shots.monitor((take.box[0] + take.box[2]) // 2, (take.box[1] + take.box[3]) // 2)
    if tuple(take.box) != (l, t, r, b):  # a frame around what is recorded; clicks go through it
        e, clear = max(2, round(2 * k)), "#010203"
        ring = tk.Toplevel(root, bg=clear)
        ring.overrideredirect(True)
        ring.attributes("-topmost", True, "-transparentcolor", clear)
        ring.geometry(f"{take.box[2] - take.box[0] + 2 * e}x{take.box[3] - take.box[1] + 2 * e}+{take.box[0] - e}+{take.box[1] - e}")
        tk.Frame(ring, bg=clear, highlightthickness=e, highlightbackground="#e5484d").pack(fill="both", expand=True)
        ring.update()
        hide(ring)
    bar = tk.Toplevel(root, bg=c["bg"], padx=round(12 * k), pady=round(7 * k))
    bar.overrideredirect(True)
    bar.attributes("-topmost", True)
    dot = tk.Label(bar, text="●", fg="#e5484d", bg=c["bg"], font=font)
    words = tk.Label(bar, text="Starting…", fg=c["ink"], bg=c["bg"], font=font, padx=round(8 * k))
    end = tk.Label(bar, text="Stop", fg="#14161b", bg="#ffffff", font=font, padx=round(14 * k), pady=round(4 * k), cursor="hand2")
    for x in (dot, words, end):
        x.pack(side="left")
    end.bind("<ButtonRelease-1>", lambda _: quit_.set())
    bar.update()
    hide(bar)
    wide, high = round(190 * k), bar.winfo_reqheight()
    y = take.box[1] - high - round(10 * k)
    bar.geometry(f"{wide}x{high}+{min(max(l, (take.box[0] + take.box[2] - wide) // 2), r - wide)}+{y if y > t else t + round(12 * k)}")
    held = {}
    for x in (bar, dot, words):  # it can be dragged out of the way
        x.bind("<ButtonPress-1>", lambda e: held.update(x=e.x_root - bar.winfo_x(), y=e.y_root - bar.winfo_y()))
        x.bind("<B1-Motion>", lambda e: bar.geometry(f"+{e.x_root - held['x']}+{e.y_root - held['y']}"))
    root.update()
    began, why = [0], ["Lanes couldn't record this screen. Try a smaller area, or update the graphics driver."]

    def first():
        if not take.begin():
            quit_.set()
            return
        why[0], began[0] = "", time.monotonic()
        say(on=take.how)
    starter = threading.Thread(target=first, daemon=True)
    starter.start()

    def tick():
        if began[0]:
            s = int(time.monotonic() - began[0])
            words.config(text=f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}")
            if not take.alive() or (ask["kind"] == "gif" and s >= GIF_MOST):
                quit_.set()
        if quit_.is_set():
            return root.destroy()
        root.after(100, tick)
    tick()
    root.mainloop()
    starter.join(60)
    try:
        if began[0]:
            say(saving=True)
            why[0] = take.finish()
    finally:
        take.clean()
    say(error=why[0]) if why[0] else say(path=str(take.out))


# ---------- stills from a video ----------
def info(tool, path):
    """{"secs", "w", "h", "fps", "hdr"} of a video, or {} when it isn't one."""
    try:
        text = subprocess.run([tool, "-hide_banner", "-nostdin", "-i", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN, timeout=30).stderr
    except (OSError, subprocess.TimeoutExpired):
        return {}
    d, v = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text), re.search(r"Stream #.*Video: .*", text)
    s, f = (re.search(r"\b(\d{2,5})x(\d{2,5})\b", v[0]), re.search(r"([\d.]+) fps", v[0])) if v else (None, None)
    if not (d and s):
        return {}
    turn = re.search(r"rotation of (-?[\d.]+)", text)
    wh = (int(s[1]), int(s[2])) if not turn or abs(float(turn[1])) % 180 < 1 else (int(s[2]), int(s[1]))
    return {"secs": int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]), "w": wh[0], "h": wh[1], "fps": float(f[1]) if f else 25.0, "hdr": "smpte2084" in v[0] or "arib-std-b67" in v[0]}


def _colours(hdr):  # HDR to the colours a normal picture has
    return ["zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=pc,format=rgb24"] if hdr else []


def frame(tool, path, t, kind, width=0, hdr=False):
    """One frame as the bytes of a "png" or "mjpeg" picture; b"" when there is none at that time."""
    look = _colours(hdr) + ([f"scale='min({int(width)},iw)':-2"] if width else [])
    cmd = [tool, "-v", "error", "-nostdin", "-ss", f"{max(0, float(t)):.4f}", "-i", str(path), "-frames:v", "1", *(["-vf", ",".join(look)] if look else []),
           "-c:v", kind, *(["-q:v", "3"] if kind == "mjpeg" else ["-pix_fmt", "rgb24"]), "-f", "image2pipe", "-"]
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NOWIN, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return b""


def still_jpeg(path, t, width):
    tool = ffmpeg()
    return frame(tool, path, t, "mjpeg", width) if tool else b""


def film(path=None):
    """Open a video for stills, or say what is open: {"name", "secs", "w", "h", "fps", "hdr", "busy", "done", "of", "saved", "error"}."""
    if path and not _FILM["busy"]:
        tool, p = ffmpeg(), Path(str(path))
        got = info(tool, p) if tool and p.suffix.lower() in FILMS and p.is_file() else {}
        _FILM.update(path=str(p) if got else "", info=got, saved=[], done=0, of=0,
                     error="" if got else "Stills need ffmpeg. Get it on this page first." if not tool else "Lanes couldn't open that video.")
    return {"name": Path(_FILM["path"]).name if _FILM["path"] else "", **_FILM["info"], **{k: _FILM[k] for k in ("busy", "done", "of", "saved", "error")}}


def _at(t, kind, width=0):
    """The open video's frame at a time. Asked a little early, so rounding never skips to the next frame; a sound track that
    outlasts the picture still gives the last picture."""
    f = _FILM["info"]
    t, tool = min(max(0.0, float(t)), f["secs"] - 1 / f["fps"]) - .25 / f["fps"], ffmpeg()
    return next((d for back in (0, 1 / f["fps"], .5, 3) if (d := frame(tool, _FILM["path"], t - back, kind, width, f["hdr"]))), b"")


def look(t):
    """The open video's frame at a time, for the window."""
    import base64
    if not _FILM["path"]:
        return ""
    data = _at(t, "mjpeg", 1600)
    return "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else ""


def save_still(t):
    """The frame at a time, full size, as a PNG in the captures folder. (name, why not)"""
    if not _FILM["path"]:
        return "", "Open a video first."
    data = _at(t, "png")
    if not data:
        return "", "There is no picture at that moment."
    p = shots.fresh("Still", ".png")
    return Path(shots.save_png(p, data, "Still")).name, ""


def scenes(rows, jump=12.0):
    """The sharpest moment of each scene. rows: [(time, how much changed since the last one, how blurred)]."""
    best, now = [], None
    for t, change, blur in rows:
        if now is None or change >= jump:
            now = [None, None]
            best.append(now)
        if blur > 0 and (now[1] is None or blur < now[1]):
            now[:] = [t, blur]
    return [t for t, blur in best if t is not None]


def every_scene():
    """Save one sharp still per scene, in the background. "" when started, else why not."""
    if not _FILM["path"]:
        return "Open a video first."
    if shots.busy[0]():
        return "This waits while a game's mode is on."
    with _LOCK:
        if _FILM["busy"]:
            return "Lanes is on it already."
        _FILM.update(busy=True, stop=False, done=0, of=0, saved=[], error="")
    threading.Thread(target=_scenes, daemon=True).start()
    return ""


def _scenes():
    try:
        rows, t, change = [], 0.0, 0.0
        p = subprocess.Popen([ffmpeg(), "-v", "error", "-nostdin", "-i", _FILM["path"], "-an", "-vf", "fps=4,scale=480:-2,format=yuv420p,scdet=t=100,blurdetect,metadata=print:file=-", "-f", "null", os.devnull],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=NOWIN | 0x4000)  # below normal: it can take a while
        for line in p.stdout:
            if _FILM["stop"] or shots.busy[0]():
                p.kill()
                break
            if m := re.search(r"pts_time:([\d.]+)", line):
                t = float(m[1])
            elif m := re.match(r"lavfi\.scd\.score=([\d.]+)", line):
                change = float(m[1])
            elif m := re.match(r"lavfi\.blur=([\d.]+)", line):
                rows.append((t, change, float(m[1])))
        p.wait(20)
        found = scenes(rows)
        _FILM["of"] = min(300, len(found))
        for t in found[:300]:
            if _FILM["stop"] or shots.busy[0]():
                break
            name, why = save_still(t)
            if name:
                _FILM["saved"].append(name)
            _FILM["done"] += 1
        if not _FILM["saved"] and not _FILM["stop"]:
            _FILM["error"] = "Lanes found no clear pictures in that video."
    except (OSError, subprocess.TimeoutExpired) as e:
        _FILM["error"] = f"That didn't work: {e}"
    finally:
        _FILM["busy"] = False


def stop_scenes():
    _FILM["stop"] = True
