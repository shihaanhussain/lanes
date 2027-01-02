"""A restored settings file must not re-arm a claimed sign-in or change delayed apps."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp).resolve()
    os.environ.update(LANES_HOME=str(base), LANES_DB=str(base / "profile.db"),
                      APPDATA=str(base), LOCALAPPDATA=str(base))
    import startup_launch as launch
    import store

    if store.DB.resolve() != base / "profile.db":
        raise RuntimeError("Expected disposable settings")

    # First fixture predates both settings. Second represents another profile
    # that used the same Windows session ID, with a different logon time.
    store.put("restore_test_label", "before")
    absent = store.backup(base / "before.db")
    store.put("restore_test_label", "other")
    store.put(launch.KEY, {"HKCU|Run|Other": {"delay": 60}})
    with patch.object(launch, "_sign_in", return_value=(1, 3000)):
        assert launch._claim_sign_in()
    foreign = store.backup(base / "other.db")

    local = {"HKCU|Run|Notes": {"delay": 30}}
    store.put(launch.KEY, local)
    with patch.object(launch, "_sign_in", return_value=(1, 4000)):
        assert launch._claim_sign_in()
        claims = store.get(launch._SIGNIN_KEY)
        assert not launch._claim_sign_in()
        for source, label in ((absent, "before"), (foreign, "other")):
            store.put("restore_test_label", "current")
            store.restore(source)
            assert store.get("restore_test_label") == label
            assert store.get(launch.KEY) == local
            assert store.get(launch._SIGNIN_KEY) == claims
            assert not launch._claim_sign_in(), "A restore re-armed this sign-in"

    with patch.object(launch, "_sign_in", return_value=(1, 5000)):
        assert launch._claim_sign_in()
        assert not launch._claim_sign_in()
print("PASS missing and foreign backup markers preserve sign-in claims and delays")
