"""Lanes Setup: the window behind "Lanes Setup.cmd" in the download, and behind Settings > Apps > Uninstall.

A new PC sees Install. A PC that has Lanes sees Update (when this download is newer), Repair and Uninstall.
"""
import ctypes, queue, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]  # build/ in the download, the app folder once installed
import install_runtime as rt
import lanelook as look

TEXT = {
    "install": ("Install", "Adds Lanes for your Windows account, with Start menu and desktop shortcuts."),
    "update": ("Update", "Moves you to version {new}. Your modes, settings and history stay."),
    "repair": ("Repair", "Puts back Lanes' program files and shortcuts, and its admin helper if you use it. Your settings stay.{also}"),
    "uninstall": ("Uninstall", "Removes Lanes, its shortcuts and its admin helper."),
}
DOING = {"install": "Installing Lanes", "update": "Updating Lanes", "repair": "Repairing Lanes",
         "uninstall": "Removing Lanes"}
DONE = {"install": "Lanes is installed", "update": "Lanes is updated", "repair": "Lanes is repaired",
        "uninstall": "Lanes is removed"}


def failure(exc):
    if getattr(exc, "winerror", None) == 4551:
        return "Windows blocked Lanes. Keep Smart App Control on and ask the publisher for a trusted version."
    if exc.errno == 28:
        return "The disk is full. Free some space and try again."
    if isinstance(exc, PermissionError):
        return "Windows denied access. Quit Lanes, close its folder, check write access and try again."
    return str(exc)


class Setup:
    def __init__(self, root, only=None):
        import tkinter as tk
        self.tk, self.root, self.events, self.busy = tk, root, queue.SimpleQueue(), False
        self.c, self.f = look.LIGHT if look.light() else look.DARK, look.fonts(root)
        self.px = lambda v: round(root.winfo_fpixels("1i") / 96 * v)
        self.found = rt.installed()
        self.new = "unknown" if only == "uninstall" else rt.read_version(rt.app_source() / "lanes_app.pyw")
        root.title("Lanes Setup")
        root.configure(bg=self.c["bg"])
        root.resizable(False, False)
        try:
            root.iconbitmap(str(rt.app_source() / "lanes.ico"))
        except tk.TclError:
            pass
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.banner(root)
        self.pane = tk.Frame(root, bg=self.c["bg"], padx=self.px(30), pady=self.px(18))
        self.pane.pack(fill="both", expand=True)
        self.buttons = {}
        self.only = only
        if only == "uninstall":
            self.confirm_uninstall()
        else:
            self.menu()

    # -- drawing ----------------------------------------------------------------------
    def banner(self, root):
        """The blue panel from Lanes itself, with the logo. Only looks: without Pillow the window simply starts lower."""
        try:
            px = self.px
            wide, high = px(530), px(92)
            self.art = [self.tk.PhotoImage(data=look.panel(wide, high))]
            top = self.tk.Canvas(root, width=wide, height=high, bd=0, highlightthickness=0, bg=self.c["fill"])
            top.create_image(0, 0, image=self.art[0], anchor="nw")
            top.create_text(px(30), high // 2, text="Lanes", anchor="w", fill="#ffffff", font=(self.f[1], -px(30)))
            top.pack(fill="x")
        except (ImportError, OSError, self.tk.TclError):
            pass

    def clear(self, title, body):
        for child in self.pane.winfo_children():
            child.destroy()
        self.buttons = {}
        self.title = self.label(title, 18, True)
        self.body = self.label(body)

    def label(self, text, size=10, bold=False, colour=None, parent=None, pady=(0, 6)):
        w = self.tk.Label(parent or self.pane, text=text, bg=self.c["bg"], fg=colour or self.c["ink"], justify="left", anchor="w",
                          wraplength=self.root.winfo_fpixels("1i") * 4.9,
                          font=(self.f[1 if bold else 0], size))
        w.pack(fill="x", pady=pady)
        return w

    def button(self, name, text, command, parent, main=False, side="right"):
        c = self.c
        rest, over, ink = (c["fill"], c["fill2"], "#ffffff") if main else (c["hover"], c["hover2"], c["ink"])
        hold = self.tk.Frame(parent, width=self.px(104), height=self.px(34), bg=c["bg"])
        hold.pack_propagate(False)
        w = self.tk.Button(hold, text=text, command=command, relief="flat", bd=0, cursor="hand2",
                           highlightthickness=self.px(2), highlightbackground=rest, highlightcolor=c["accent"] if not main else c["ink"],
                           font=(self.f[1 if main else 0], 10), bg=rest, fg=ink, activebackground=over, activeforeground=ink,
                           disabledforeground=c["mut"])
        w.bind("<Enter>", lambda _e: w.configure(bg=over))
        w.bind("<Leave>", lambda _e: w.configure(bg=rest))
        w.pack(fill="both", expand=True)
        hold.pack(side=side, padx=(self.px(8), 0) if side == "right" else 0)
        self.buttons[name] = w
        return w

    def row(self):
        w = self.tk.Frame(self.pane, bg=self.c["bg"], pady=10)
        w.pack(fill="x")
        return w

    # -- pages ------------------------------------------------------------------------
    def menu(self):
        have, todo = self.found, rt.choices(self.found, self.new)
        if not have:
            self.clear(f"Install Lanes {self.new}", "Lanes isn't on this PC yet.")
        elif todo[0] == "update":
            self.clear(f"Update to Lanes {self.new}", f"You have version {have['version']}.")
        elif "repair" in todo:
            self.clear(f"Lanes {have['version']} is installed", "This is the same version as this download.")
        else:
            self.clear(f"Lanes {have['version']} is installed",
                       f"That is newer than this download ({self.new}), so there is nothing to update.")
        for i, name in enumerate(todo):
            self.tk.Frame(self.pane, bg=self.c["line"], height=1).pack(fill="x", pady=(6 if not i else 0, 0))
            row = self.row()
            title, text = TEXT[name]
            also = f" It also moves you to {self.new}." if name == "repair" and todo[0] == "update" else ""
            go = self.confirm_uninstall if name == "uninstall" else (lambda n=name: self.start(n))
            self.button(name, title, go, row, main=i == 0 and name != "uninstall")
            words = self.tk.Label(row, text=text.format(new=self.new, also=also), bg=self.c["bg"], fg=self.c["mut"], justify="left",
                                  anchor="w", font=(self.f[0], 10), wraplength=self.root.winfo_fpixels("1i") * 3.4)
            words.pack(side="left", fill="x", expand=True)
        self.button("close", "Close", self.close, self.row())

    def confirm_uninstall(self):
        self.clear("Uninstall Lanes?", TEXT["uninstall"][1])
        self.wipe = self.tk.BooleanVar(self.root, value=False)
        self.tk.Checkbutton(self.pane, text="Also delete my modes, settings and history. This can't be undone.",
                            variable=self.wipe, bg=self.c["bg"], activebackground=self.c["bg"], fg=self.c["ink"],
                            activeforeground=self.c["ink"], selectcolor=self.c["hover"], font=(self.f[0], 10)).pack(anchor="w", pady=6)
        row = self.row()
        self.button("uninstall", "Uninstall", lambda: self.start("uninstall"), row, main=True)
        self.button("close", "Cancel", self.close, row)

    # -- work -------------------------------------------------------------------------
    def start(self, name):
        wipe = name == "uninstall" and self.wipe.get()
        self.clear(DOING[name], "Checking whether Lanes is open.")
        self.button("close", "Cancel", self.close, self.row())
        self.wait_for_quit(name, wipe, time.monotonic(), [False])

    def wait_for_quit(self, name, wipe, began, sent):
        pids = rt.running()
        if not pids:
            return self.work(name, wipe)
        sent[0] = sent[0] or rt.ask_to_quit(pids)
        self.title.configure(text="Waiting for Lanes to close")
        self.body.configure(text="Lanes is closing and putting your PC's settings back. Setup carries on by itself."
                            if sent[0] and time.monotonic() - began < 15 else
                            "Right-click the Lanes icon near the clock and choose Quit. Setup carries on by itself.")
        self.timer = self.root.after(600, self.wait_for_quit, name, wipe, began, sent)

    def work(self, name, wipe):
        self.busy = True
        self.title.configure(text=DOING[name])
        self.body.configure(text="This takes under a minute. If Windows asks for permission, that is for Lanes' admin "
                                 "helper: choose Yes.")
        self.buttons["close"].configure(state="disabled")

        def job():
            try:
                self.events.put((True, rt.uninstall(wipe) if name == "uninstall" else rt.install(name)))
            except subprocess.TimeoutExpired:
                self.events.put((False, "Lanes took too long to start. Close other setup windows and retry."))
            except OSError as exc:
                self.events.put((False, failure(exc)))
            except Exception as exc:  # shown to the user, who can try again
                self.events.put((False, str(exc) or type(exc).__name__))
        threading.Thread(target=job, daemon=True).start()
        self.poll(name)

    def poll(self, name):
        if self.events.empty():
            self.timer = self.root.after(150, self.poll, name)
            return
        good, result = self.events.get()
        self.busy = False
        if not good:
            self.clear("Setup couldn't finish", result)
            row = self.row()
            self.button("again", "Back", self.again, row, main=True).focus_set()
            return self.button("close", "Close", self.close, row)
        if name == "uninstall":
            text = "You can close this window."
            if result == "helper":
                text = ("The admin helper is still there, because the Windows prompt wasn't accepted. To remove it, "
                        "delete the task \"Lanes Admin\" in Task Scheduler and the folder \"Lanes Admin\" in Program Files.")
        else:
            text = f"You have version {result['version']}. Open it any time from the Start menu."
            if result["admin_helper"] == "waiting":
                text += "\nThe admin helper still needs updating: Lanes > Settings > Admin tweaks > Update."
        self.clear(DONE[name], text)
        row = self.row()
        if name != "uninstall":
            self.button("open", "Open Lanes", lambda: self.launch(result), row, main=True)
        self.button("close", "Close", self.close, row)

    def again(self):
        if self.only == "uninstall":
            return self.confirm_uninstall()
        self.found = rt.installed()
        self.menu()

    def launch(self, result):
        try:
            subprocess.Popen([result["pythonw"], "-B", str(rt.APP_DIR / "lanes_app.pyw")], cwd=rt.APP_DIR)
        except OSError as exc:
            self.body.configure(text=failure(exc))
        else:
            self.close()

    def close(self):
        if not self.busy:  # never half-way through replacing files
            self.root.destroy()


def main():
    import tkinter as tk
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        pass
    root = tk.Tk()
    Setup(root, "uninstall" if "--uninstall" in sys.argv else None)
    root.update_idletasks()
    root.geometry(f"+{(root.winfo_screenwidth() - root.winfo_reqwidth()) // 2}+{root.winfo_screenheight() // 4}")
    root.lift()
    root.focus_force()
    root.mainloop()


if __name__ == "__main__":
    main()
