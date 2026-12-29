"""HID++ report interval negotiated with the active mouse. No onboard memory writes."""
import mousedpi as hid
import store
import mouse_guard


def query(m):
    if not m:
        return None
    idx = m.index(0x8061)
    if idx:
        flags = m.ch.request(m.dev,idx,1)
        value = m.ch.request(m.dev,idx,2,bytes([int(m.dev!=255)]))
        if not flags or len(flags)<2 or not value:
            return None
        choices = {125<<i:i for i in range(7) if flags[1] & (1<<i)}
        fn = 3
    else:
        idx = m.index(0x8060)
        if not idx:
            return None
        flags = m.ch.request(m.dev,idx,0)
        value = m.ch.request(m.dev,idx,1)
        if not flags or not value:
            return None
        choices = {round(1000/i):i for i in range(1,9) if flags[0] & (1<<(i-1))}
        fn = 2
    current = next((hz for hz,code in choices.items() if code == value[0]), None)
    if current:
        return dict(current=current,choices=choices,idx=idx,fn=fn)


def rate(hz=None,undo=False):
    with hid._LOCK:
        m = hid._mouse()
        r = query(m)
        if not r:
            return {}
        identity = [m.pid,m.dev,m.name()]
        prev = store.get("rate_undo")
        if undo:
            if not prev or prev["device"] != identity or prev["target"] != r["current"]:
                raise ValueError("The mouse or rate changed. Refresh first.")
            hz = prev["before"]
        if hz is not None and hz != r["current"]:
            if type(hz) is not int or hz not in r["choices"]:
                raise ValueError("Unsupported polling rate.")
            mouse_guard.check()
            if not undo:
                store.put("rate_undo",dict(device=identity,before=r["current"],target=hz))
            mouse_guard.check()
            m.ch.request(m.dev,r["idx"],r["fn"],bytes([r["choices"][hz]]))
            r = query(m)
            if not r or r["current"] != hz:
                raise RuntimeError("Mouse did not confirm the change. Check G HUB and refresh.")
            if undo:
                store.delete("rate_undo")
            prev = store.get("rate_undo")
        return dict(current=r["current"], choices=sorted(r["choices"]),
                    undo=bool(prev and prev["device"] == identity and prev["target"] == r["current"]))
