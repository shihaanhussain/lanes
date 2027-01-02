"""User-defined Lanes actions via Windows hotkeys. Never synthesize keystrokes."""
import ctypes,queue,threading
from ctypes import wintypes
import store,lanes,explorer_buttons
EXPLORER=None

SEARCH_REQUEST = object()
SEARCH_ID = 90
SEARCH_BOUND = False


def search_binding(user, enabled, *, persist=True):
    global SEARCH_BOUND
    if type(enabled) is not bool:
        raise ValueError("Choose whether to enable Quick Search.")
    previous = SEARCH_BOUND
    if enabled != SEARCH_BOUND:
        if enabled:
            if not user.RegisterHotKey(None, SEARCH_ID, 0x4003, ord("K")):
                raise ValueError("Ctrl+Alt+K is unavailable. Ctrl+K still works in Lanes.")
        elif not user.UnregisterHotKey(None, SEARCH_ID):
            raise RuntimeError("Windows could not release Ctrl+Alt+K.")
        SEARCH_BOUND = enabled
    if persist:
        try:
            store.put("quick_search_hotkey", enabled)
        except Exception:
            search_binding(user, previous, persist=False)
            raise
    return SEARCH_BOUND


REFRESH=0x8055
REQUESTS=queue.SimpleQueue()
THREAD=0
_THREAD_LOCK=threading.Lock()
BOUND=set()
SLOTS=tuple(range(1,9))
EXTRA=tuple(range(13,25))
SIDE=(31,32)
ID_BASE=100
ACTIONS={"silence":"Mute speakers","privacy":"Mute microphone","both":"Mute microphone and speakers","off":"Deactivate any mode","quick":"Show quick controls","meter":"Show performance window",
         "show":"Show Lanes","media":"Play or pause","next":"Next track","previous":"Previous track","page":"Download from the page in front","copied":"Download the copied link","shot":"Take a screenshot"}

def catalog():
    return {**{"mode:"+m:"Activate "+m for m in lanes.profiles()},**ACTIONS}

def validate(slot,steps,options):
    if type(slot) is not int or slot not in SLOTS+EXTRA+SIDE+explorer_buttons.SLOTS or type(steps) is not list or len(steps)>6:
        raise ValueError("Select a shortcut and up to six actions.")
    if any(not isinstance(step,str) or step not in options for step in steps):
        raise ValueError("Choose available actions.")
    if any(s in ("silence","privacy","both") for s in steps):
        if any(s.startswith("mode:") or s=="off" for s in steps):
            raise ValueError("Use a separate shortcut for mute so the mode cannot change devices during it.")
        if sum(s in ("silence","privacy","both") for s in steps)>1:
            raise ValueError("Choose one mute action.")
    if len(set(steps))!=len(steps) or sum(s.startswith("mode:") or s=="off" for s in steps)>1:
        raise ValueError("Choose distinct actions with at most one mode change.")

def load():
    data=store.get("action_keys",{})
    return data if isinstance(data,dict) else {}

def state():
    return dict(choices=catalog(),saved=load(),bound=sorted(BOUND))

def bind(user,slot):
    if slot in BOUND:
        return True
    if slot in explorer_buttons.SLOTS:
        if EXPLORER is None or not EXPLORER.enable(slot):
            return False
        BOUND.add(slot)
        return True
    if slot in SIDE or user.RegisterHotKey(None,ID_BASE+slot,0x4000 if slot in EXTRA else 0x4006,0x6f+slot):
        BOUND.add(slot)
        return True
    return False

def unbind(user,slot):
    if slot in BOUND:
        if slot in explorer_buttons.SLOTS:
            EXPLORER.disable(slot)
        elif slot not in SIDE and not user.UnregisterHotKey(None,ID_BASE+slot):
            raise RuntimeError("Windows could not release the shortcut.")
        BOUND.discard(slot)

def change(user,slot,steps):
    validate(slot,steps,catalog())
    saved=load()
    had=slot in BOUND
    if steps:
        if not bind(user,slot):
            raise ValueError("That shortcut is in use. Choose another key.")
        saved[str(slot)]=steps
    else:
        unbind(user,slot)
        saved.pop(str(slot),None)
    try:
        store.put("action_keys",saved)
    except Exception:
        if had:
            bind(user,slot)
        else:
            unbind(user,slot)
        raise
    return state()

def initialize(user,dispatch=None):
    global THREAD,EXPLORER
    if dispatch is not None:
        EXPLORER=explorer_buttons.ExplorerButtons(dispatch)
    msg=wintypes.MSG()
    user.PeekMessageW(ctypes.byref(msg),None,0,0,0)
    with _THREAD_LOCK:
        THREAD=ctypes.windll.kernel32.GetCurrentThreadId()
    existing=load()
    for slot in SLOTS+EXTRA+SIDE+explorer_buttons.SLOTS:
        steps=existing.get(str(slot))
        if steps:
            try:
                validate(slot,steps,catalog())
                bind(user,slot)
            except ValueError:
                continue

def request_stop():
    # Wake GetMessage on the owner thread after quit_all takes the exit lock.
    # A thread still initializing will observe the lock before it waits.
    with _THREAD_LOCK:
        if THREAD and not ctypes.windll.user32.PostThreadMessageW(THREAD,REFRESH,0,0):
            raise RuntimeError("Could not wake the shortcut thread.")

def release_all(user):
    global THREAD, EXPLORER
    with _THREAD_LOCK:
        THREAD=0
        while not REQUESTS.empty():
            _,_,future=REQUESTS.get()
            if future.set_running_or_notify_cancel():
                future.set_exception(RuntimeError("The shortcut thread stopped."))
    for slot in tuple(BOUND):
        try:
            unbind(user,slot)
        except Exception as exc:
            lanes.log(f"Shortcut {slot} release failed: {exc!r}")
    # Keep the callback alive if Windows refused to detach it.
    if not BOUND.intersection(explorer_buttons.SLOTS):
        EXPLORER=None
    if SEARCH_BOUND:
        search_binding(user,False,persist=False)

def save(slot,steps):
    from concurrent.futures import Future,TimeoutError
    with _THREAD_LOCK:
        if not THREAD:
            raise RuntimeError("Shortcuts are still starting. Try again.")
        f=Future()
        REQUESTS.put((slot,steps,f))
        if not ctypes.windll.user32.PostThreadMessageW(THREAD,REFRESH,0,0):
            f.cancel()
            raise RuntimeError("Windows shortcut registration unavailable.")
    try:
        return f.result(timeout=5)
    except TimeoutError:
        f.cancel()
        raise RuntimeError("Refresh Settings to verify the shortcut.")

def process(user, *, stopping=lambda:False):
    while not stopping() and not REQUESTS.empty():
        slot,steps,f=REQUESTS.get()
        if f.set_running_or_notify_cancel():
            try:
                f.set_result(search_binding(user,steps) if slot is SEARCH_REQUEST else change(user,slot,steps))
            except Exception as exc:
                f.set_exception(exc)

def execute(slot,api,show,*,stopping=lambda:False,playback=None):
    steps=load().get(str(slot),[])
    validate(slot,steps,catalog())
    for step in steps:
        if stopping():
            return
        if step.startswith("mode:") or step=="off":
            api.activate(None if step=="off" else step[5:])
        elif step in ("privacy","silence","both"):
            request={"privacy":{"mic_mute":True},"silence":{"mute":True},"both":{"mute":True,"mic_mute":True}}[step]
            result=api.sound_now(request)
            if any(result.get(k) is not True for k in request):
                raise ValueError("Mute could not be verified. Check your audio devices.")
        elif step in ("page","copied"):
            api.grab(step)
        elif step=="shot":
            api.shot_key()
        elif step=="meter":
            api.performance_window()
        elif step in ("quick","show"):
            show()
            if step=="quick" and not stopping():
                api._page.send("window.openQuick()")
        else:
            media=api.playback if playback is None else playback
            player=media()
            if stopping():
                return
            if not player.get("available"):
                raise ValueError("No active media player.")
            action=("pause" if player["playing"] else "play") if step=="media" else step
            if action not in player["actions"]:
                raise ValueError("Media command unavailable.")
            media(action,player["source"])
