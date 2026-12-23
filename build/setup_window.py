"""Lanes Setup: the window behind "Lanes Setup.cmd" in the download, and behind Settings > Apps > Uninstall.

A new PC sees Install. A PC that has Lanes sees Update (when this download is newer), Repair and Uninstall.
"""
import ctypes, queue, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]  # build/ in the download, the app folder once installed
import install_runtime as rt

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
INK, SOFT, LINE, BLUE = "#192639", "#56637a", "#d9dfe8", "#2f5fd0"


class Setup:
    def __init__(self, root, only=None):
        import tkinter as tk
        self.tk, self.root, self.events, self.busy = tk, root, queue.SimpleQueue(), False
        self.new, self.found = rt.read_version(rt.app_source() / "lanes_app.pyw"), rt.installed()
        root.title("Lanes Setup")
        root.configure(bg="white")
        root.resizable(False, False)
        try:
            root.iconbitmap(str(rt.app_source() / "lanes.ico"))
        except tk.TclError:
            pass
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.pane = tk.Frame(root, bg="white", padx=30, pady=24)
        self.pane.pack(fill="both", expand=True)
        self.buttons = {}
        if only == "uninstall" and self.found:
            self.confirm_uninstall()
        else:
            self.menu()

    # -- drawing ----------------------------------------------------------------------
    def clear(self, title, body):
        for child in self.pane.winfo_children():
            child.destroy()
        self.buttons = {}
        self.title = self.label(title, 18, True)
        self.body = self.label(body)

    def label(self, text, size=10, bold=False, colour=INK, parent=None, pady=(0, 6)):
        w = self.tk.Label(parent or self.pane, text=text, bg="white", fg=colour, justify="left", anchor="w",
                          wraplength=self.root.winfo_fpixels("1i") * 4.9,
                          font=("Segoe UI", size, "bold" if bold else "normal"))
        w.pack(fill="x", pady=pady)
        return w

    def button(self, name, text, command, parent, main=False, side="right"):
        w = self.tk.Button(parent, text=text, command=command, width=12, relief="flat", bd=0, pady=6, cursor="hand2",
                           font=("Segoe UI", 10, "bold" if main else "normal"), bg=BLUE if main else "#e9edf4",
                           fg="white" if main else INK, activebackground="#264fae" if main else "#dbe2ee",
                           activeforeground="white" if main else INK)
        w.pack(side=side, padx=(8, 0) if side == "right" else 0)
        self.buttons[name] = w
        return w

    def row(self):
        w = self.tk.Frame(self.pane, bg="white", pady=6)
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
            self.tk.Frame(self.pane, bg=LINE, height=1).pack(fill="x", pady=(6, 0))
            row = self.row()
            title, text = TEXT[name]
            also = f" It also moves you to {self.new}." if name == "repair" and todo[0] == "update" else ""
            go = self.confirm_uninstall if name == "uninstall" else (lambda n=name: self.start(n))
            self.button(name, title, go, row, main=i == 0 and name != "uninstall")
            words = self.tk.Label(row, text=text.format(new=self.new, also=also), bg="white", fg=SOFT, justify="left",
                                  anchor="w", font=("Segoe UI", 9), wraplength=self.root.winfo_fpixels("1i") * 3.4)
            words.pack(side="left", fill="x", expand=True)
        self.button("close", "Close", self.close, self.row())

    def confirm_uninstall(self):
        self.clear("Uninstall Lanes?", TEXT["uninstall"][1])
        self.wipe = self.tk.BooleanVar(self.root, value=False)
        self.tk.Checkbutton(self.pane, text="Also delete my modes, settings and history. This can't be undone.",
                            variable=self.wipe, bg="white", activebackground="white", fg=INK,
                            font=("Segoe UI", 10)).pack(anchor="w", pady=6)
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
            except PermissionError:
                self.events.put((False, "Windows is still using Lanes' files. Quit Lanes, close its folder if it is "
                                        "open, and try again. Nothing was changed."))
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
            self.button("again", "Back", self.again, row, main=True)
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
        self.found = rt.installed()
        self.menu()

    def launch(self, result):
        subprocess.Popen([result["pythonw"], "-B", str(rt.APP_DIR / "lanes_app.pyw")], cwd=rt.APP_DIR)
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
