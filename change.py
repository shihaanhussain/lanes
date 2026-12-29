"""One careful way to change a Windows setting, shared by the parts of Lanes that do.

ready -> trying -> keeping -> kept -> undoing -> ready

The way back is saved before anything changes. A change is first only tried: Windows doesn't save it, and it goes back
by itself unless the user keeps it. Each step is written down before it is taken, so recover() can finish it or take it
back from another process when Lanes is killed halfway. Undo goes to what was there before the first change."""
import operator, threading, time

import store


class Change:
    def __init__(self, key, read, write, where, wait=15, name="setting", same_target=operator.eq):
        """read() -> the value now, or None. write(value, save): save=False must not outlive a restart.
        where() -> what the value belongs to (which screen); a record never touches anything else."""
        self.key, self.read, self.write, self.where, self.wait, self.name = key, read, write, where, wait, name
        self.same_target = same_target
        self.lock, self.until, self.timer = threading.RLock(), None, None

    def _record(self):
        r = store.get(self.key)
        if not isinstance(r, dict) or r.get("before") is None or r.get("after") is None:
            return None
        if r.get("stage") not in (None, "trying", "keeping", "undoing"):
            return None
        if r.get("stage") == "trying" and r.get("back") is None:
            return None
        return r

    def _same(self, r):
        here = self.where()
        return here is not None and self.same_target(r.get("screen", here), here)  # records from before 1.68.1 don't say which screen

    def _finish(self, r):
        """Leave the record `r`, or nothing when there is nothing left to undo."""
        if r and r["before"] != r["after"]:
            store.put(self.key, r)
        else:
            store.delete(self.key)

    def _set(self, value, save):
        self.write(value, save)
        if self.read() != value:
            raise RuntimeError(f"Windows did not confirm the new {self.name}.")

    def _stop_timer(self):
        if self.timer:
            self.timer.cancel()
        self.timer = self.until = None

    def _expired(self):
        # A timed trial without a live deadline is a recovery record, never a fresh offer.
        return bool(self.wait) if self.until is None else time.monotonic() >= self.until

    def state(self):
        with self.lock:
            r = self._record()
            if r and r.get("stage") == "trying" and self._expired():
                self.go_back()
                r = self._record()
                if r and r.get("stage") == "trying":
                    return dict(undo=False, trying=False, back=None, left=0)
            now = self.read()
            mine = bool(r and r["after"] == now and self._same(r))
            trying = mine and r.get("stage") == "trying"
            return dict(undo=mine, trying=trying, back=r["back"] if trying else r["before"] if mine else None,
                        left=max(0, round(self.until - time.monotonic(), 1)) if trying and self.until else 0)

    def start(self, value):
        """Try a value. Asking for the value that is already there changes nothing."""
        with self.lock:
            if value == self.read():
                return  # there already: kept, or being tried
            self.recover()
            now, r = self.read(), self._record()
            here = self.where()
            if now is None or here is None:
                raise RuntimeError(f"Could not read the current {self.name}.")
            if r and r.get("stage"):
                raise ValueError(f"Finish recovering the previous {self.name} first.")
            if value == now:
                return
            kept = r if r and r["after"] == now and self._same(r) else None
            trial = dict(before=kept["before"] if kept else now, after=value, back=now, screen=here,
                         stage="trying", kept=kept)
            store.put(self.key, trial)
            try:
                self._set(value, False)
            except Exception:
                self.go_back(force=True)
                raise
            if self.wait:
                self.until = time.monotonic() + self.wait
                self.timer = threading.Timer(self.wait, self._out_of_time, [trial])
                self.timer.daemon = True
                self.timer.start()

    def _out_of_time(self, trial):
        with self.lock:
            if self._record() == trial:  # not kept, undone or replaced meanwhile
                self.go_back()

    def keep(self):
        with self.lock:
            r = self._record()
            if not r or r.get("stage") != "trying":
                return  # kept already
            if self._expired():
                self.go_back()
                raise ValueError(f"The {self.name} trial expired.")
            if not self._same(r):
                raise ValueError(f"Reconnect the original device to restore the {self.name}.")
            if self.read() != r["after"]:
                self.go_back()
                raise ValueError(f"The {self.name} changed outside Lanes.")
            store.put(self.key, {**r, "stage": "keeping"})
            self._stop_timer()
            try:
                self._set(r["after"], True)
            except Exception:
                # If the save fails, do not replay an unverified Keep on restart.
                store.put(self.key, r)
                self.go_back()
                raise
            self._finish({k: r[k] for k in ("before", "after", "screen")})

    def go_back(self, force=False):
        """End a trial: the value from just before it returns. force: also when Windows shows neither value."""
        with self.lock:
            r = self._record()
            if not r or r.get("stage") != "trying":
                return
            self._stop_timer()
            self.until = 0  # rollback requested, even if the device is temporarily absent
            if not self._same(r):
                return  # keep the recovery record while the original device is absent
            now = self.read()
            if now is None:
                return
            if now != r["back"] and (force or now == r["after"]):
                self._set(r["back"], False)
            self._finish(r.get("kept"))
            self.until = None

    def undo(self):
        with self.lock:
            r = self._record()
            if not r:
                return
            if not self._same(r):
                raise ValueError(f"This isn't the device that was changed. Undo the {self.name} when it's back.")
            if r.get("stage") == "trying":
                return self.go_back()
            now = self.read()
            if r.get("stage") != "undoing" or now != r["before"]:
                if now != r["after"]:
                    raise ValueError(f"The {self.name} was changed outside Lanes. Refresh first.")
            store.put(self.key, {**r, "stage": "undoing"})
            self._set(r["before"], True)
            store.delete(self.key)

    def recover(self):
        """After a crash, or before a new change: a trial goes back, a yes or an undo that was cut short is finished."""
        with self.lock:
            r = self._record()
            stage = r and r.get("stage")
            if stage == "trying":
                self.go_back()
            elif stage in ("keeping", "undoing") and self._same(r):
                now = self.read()
                if now is None:
                    return
                if now in (r["before"], r["after"], r.get("back")):
                    value = r["after"] if stage == "keeping" else r["before"]
                    self._set(value, True)
                self._finish({k: r[k] for k in ("before", "after", "screen") if k in r} if stage == "keeping" else None)
