"""Quick Search uses registered Start entries and a single opt-in Windows shortcut."""
import sys
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, sys.argv[1])
import quick_search as qs
import action_keys as keys

item = Mock(Name="Test app", Path="Example.App")
with patch.object(qs, "_windows", side_effect=lambda target=None: qs._scan([item], target)) as scan:
    rows = qs.apps()
    assert rows == qs.apps() and scan.call_count == 1
    assert "Path" not in rows[0] and rows[0]["name"] == "Test app"
    for value in ("C:/invalid.exe", "0" * 64, None):
        try:
            qs.launch(value)
        except ValueError:
            pass
        else:
            raise AssertionError("Rejected identifiers must not launch")
    item.InvokeVerb.assert_not_called()
    assert qs.launch(rows[0]["id"]) == ""
    item.InvokeVerb.assert_called_once_with()
    item.Path = "Another.App"
    assert qs.launch(rows[0]["id"])
    assert item.InvokeVerb.call_count == 1

user=Mock()
with patch.object(keys.store,"put") as save:
    user.RegisterHotKey.return_value=False
    try:
        keys.search_binding(user, True)
    except ValueError:
        pass
    else:
        raise AssertionError("Hotkey conflict not reported")
    assert not keys.SEARCH_BOUND and not save.called
    user.RegisterHotKey.return_value=True
    assert keys.search_binding(user,True)
    user.RegisterHotKey.assert_called_with(None,keys.SEARCH_ID,0x4003,ord("K"))
    assert not keys.search_binding(user,False)
    user.UnregisterHotKey.assert_called_once_with(None,keys.SEARCH_ID)
    save.assert_called_with("quick_search_hotkey",False)
    save.side_effect=OSError("cannot save")
    try:
        keys.search_binding(user,True)
    except OSError:
        pass
    else:
        raise AssertionError("Settings failure was ignored")
    assert not keys.SEARCH_BOUND
print("PASS registered apps only, refreshed identity, hotkey conflict and release")

# Simulate the owner thread. No actual global key or desktop interaction.
from concurrent.futures import Future
from types import SimpleNamespace
user.reset_mock()
with patch.object(keys,"ctypes",SimpleNamespace(windll=SimpleNamespace(user32=user))), patch.object(keys.store,"put") as save:
    keys.THREAD=123
    keys.bind(user,1)
    keys.bind(user,31)
    keys.search_binding(user,True,persist=False)
    pending, cancelled = Future(), Future()
    cancelled.cancel()
    keys.REQUESTS.put((1,[],pending))
    keys.REQUESTS.put((2,[],cancelled))
    keys.request_stop()
    user.PostThreadMessageW.assert_called_once_with(123,keys.REFRESH,0,0)
    keys.release_all(user)
    assert not keys.BOUND and not keys.SEARCH_BOUND and not keys.THREAD
    assert isinstance(pending.exception(timeout=1), RuntimeError) and cancelled.cancelled()
    assert [call.args for call in user.UnregisterHotKey.call_args_list] == [(None,101),(None,90)]
    keys.request_stop()
    assert user.PostThreadMessageW.call_count == 1
    save.assert_not_called()

api=Mock()
with patch.object(keys,"load",return_value={"1":["show","shot"]}), patch.object(keys,"catalog",return_value=keys.ACTIONS):
    show=Mock()
    keys.execute(1,api,show,stopping=lambda: show.called)
    show.assert_called_once()
    api.shot_key.assert_not_called()
print("PASS shortcut wake, release, pending requests and shutdown between actions")

with patch.object(keys,"load",return_value={"1":["media"]}), patch.object(keys,"catalog",return_value=keys.ACTIONS):
    api.playback.return_value={"available":True,"playing":True,"actions":["pause"],"source":"dummy"}
    keys.execute(1,api,Mock(),stopping=lambda:api.playback.called)
    api.playback.assert_called_once_with()

first,second=Future(),Future()
keys.REQUESTS.put((1,[],first))
keys.REQUESTS.put((2,[],second))
with patch.object(keys,"change",return_value={}) as change:
    keys.process(user,stopping=first.done)
    change.assert_called_once_with(user,1,[])
    assert first.result(timeout=1)=={} and not second.done()
    keys.release_all(user)
    assert isinstance(second.exception(timeout=1),RuntimeError)
print("PASS outstanding refresh and media reads respect shutdown")

# Failed unhook must not free a callback that Windows may still reference.
owner=Mock()
owner.disable.side_effect=[RuntimeError("busy"),None]
keys.EXPLORER=owner
keys.BOUND.add(41)
with patch.object(keys.lanes,"log") as log:
    keys.release_all(user)
    assert keys.EXPLORER is owner and 41 in keys.BOUND
    log.assert_called_once()
    keys.release_all(user)
    assert keys.EXPLORER is None and not keys.BOUND
print("PASS Explorer callback lifetime when release fails")
