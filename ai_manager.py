"""1.46 AI resource management: live local provider verification & advanced GPU VRAM management.

Strictly loopback HTTP (127.0.0.1) and local CLI probes only — never sends cloud API requests or spends credits.
"""
import json, math, re, subprocess, threading, urllib.request
from pathlib import Path
import ai_launch, graphics_cards, lanes

_LOCK = threading.RLock()
OLLAMA_HOST = "http://127.0.0.1:11434"
LMSTUDIO_HOST = "http://127.0.0.1:1234"
NOWIN = 0x08000000


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None  # a local AI app never sends Lanes on to another address


def _local_json(url, payload=None, timeout=2.5):
    if not url.startswith(("http://127.0.0.1:", "http://localhost:")):
        raise ValueError("Provider probes are strictly limited to local loopback endpoints.")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay()).open(req, timeout=timeout) as r:  # never by way of a proxy
        return json.loads(r.read().decode("utf-8", "replace"))


def probe_ollama():
    """Verify local Ollama daemon, installed tags, and currently VRAM-loaded models."""
    try:
        tags = _local_json(f"{OLLAMA_HOST}/api/tags")
        ps = _local_json(f"{OLLAMA_HOST}/api/ps")
    except (OSError, ValueError):
        return dict(provider="ollama", online=False, models=[], loaded=[], vram_gb=0.0)
    models = [m.get("name") for m in (tags.get("models") or []) if m.get("name")]
    loaded = []
    total_vram = 0.0
    for m in (ps.get("models") or []):
        vram = float(m.get("size_vram") or 0) / (1024 ** 3)
        total_vram += vram
        loaded.append(dict(
            name=m.get("name", ""),
            size_gb=round(float(m.get("size") or 0) / (1024 ** 3), 2),
            vram_gb=round(vram, 2),
        ))
    return dict(provider="ollama", online=True, models=models, loaded=loaded, vram_gb=round(total_vram, 2))


def unload_ollama_model(model_name):
    """Ask local Ollama to cleanly unload a model from GPU VRAM (keep_alive=0)."""
    if not isinstance(model_name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,120}", model_name.strip()):
        raise ValueError("Choose a valid local Ollama model name.")
    model = model_name.strip()
    _local_json(f"{OLLAMA_HOST}/api/generate", payload={"model": model, "keep_alive": 0}, timeout=8.0)
    after = probe_ollama()
    still_loaded = any(m["name"] == model for m in after.get("loaded", []))
    return dict(model=model, unloaded=bool(after.get("online")) and not still_loaded,
                remaining_vram_gb=after.get("vram_gb", 0.0) if after.get("online") else None)


def probe_lmstudio():
    """Verify local LM Studio OpenAI-compatible server on 127.0.0.1:1234."""
    try:
        data = _local_json(f"{LMSTUDIO_HOST}/v1/models")
    except (OSError, ValueError):
        return dict(provider="lmstudio", online=False, models=[])
    models = [m.get("id") for m in (data.get("data") or []) if m.get("id")]
    return dict(provider="lmstudio", online=True, models=models)


def probe_cli_version(exe_path):
    """Run local --version check on an installed AI CLI launcher."""
    if not exe_path or not Path(exe_path).is_file():
        return dict(installed=False, version="")
    try:
        r = subprocess.run(
            [str(exe_path), "--version"],
            capture_output=True, text=True, errors="replace", timeout=4, creationflags=NOWIN,
        )
        out = (r.stdout or r.stderr or "").strip().splitlines()
        return dict(installed=True, ok=(r.returncode == 0), version=(out[0][:80] if out else ""))
    except (OSError, subprocess.TimeoutExpired):
        return dict(installed=True, ok=False, version="")


def verify_providers(check_cli=False):
    """Unified live status of all local AI tools and servers (zero cloud requests)."""
    tools = ai_launch.discover()
    if check_cli:
        for t in tools:
            if t["mode"] in ("cli", "gguf") and t["exe"]:
                t["probe"] = probe_cli_version(t["exe"])
    return dict(
        tools=tools,
        ollama=probe_ollama(),
        lmstudio=probe_lmstudio(),
    )


def vram_budget():
    """Per-GPU VRAM budget accounting for live usage, Ollama loaded models, and queued Lanes reservations."""
    cards = graphics_cards.readings(True)
    ollama = probe_ollama()
    pending = lanes.video_reservations(lanes.queue_read()) if hasattr(lanes, "video_reservations") else {}
    out = []
    for c in cards:
        ident = c["identity"]
        reserved = float(pending.get(ident, 0.0) or 0.0) + float(pending.get("", 0.0) or 0.0)
        free = c.get("free")
        usable = round(max(0.0, free - reserved), 2) if free is not None else None
        out.append(dict(
            name=c["name"],
            vendor=c["vendor"],
            identity=ident,
            total_gb=round(c["total"], 2),
            used_gb=round(c["used"], 2) if c.get("used") is not None else None,
            free_gb=free,
            reserved_gb=round(reserved, 2),
            usable_gb=usable,
            load_pct=c.get("load"),
        ))
    return dict(adapters=out, ollama_vram_gb=ollama.get("vram_gb", 0.0), ollama_loaded=ollama.get("loaded", []))


def recommend_gguf_placement(model_gb, total_layers=32, adapter_identity=None, headroom_gb=1.5):
    """Recommend safe llama.cpp placement (cpu / fit / layers) from live free VRAM minus headroom."""
    if type(model_gb) not in (int, float) or not 0.1 <= model_gb <= 512:
        raise ValueError("Enter a valid GGUF model size in GB.")
    if type(total_layers) is not int or not 1 <= total_layers <= 256:
        raise ValueError("Enter a layer count between 1 and 256.")
    if type(headroom_gb) not in (int, float) or not 0.25 <= headroom_gb <= 32:
        raise ValueError("Enter VRAM headroom between 0.25 and 32 GB.")
    info = graphics_cards.available(adapter_identity) if adapter_identity else lanes.video_free()
    if not info or info.get("free") is None:
        return dict(placement="cpu", gpu_layers=0, free_gb=None, reason="No selectable GPU VRAM reading; using CPU.")
    usable = max(0.0, float(info["free"]) - float(headroom_gb))
    if usable < 0.5 or usable < model_gb / total_layers:  # not even one layer fits
        return dict(placement="cpu", gpu_layers=0, free_gb=info["free"], reason="Insufficient free VRAM after headroom.")
    if usable >= model_gb * 1.05:
        return dict(
            placement="fit",
            margin_mib=int(round(headroom_gb * 1024)),
            gpu_layers=total_layers,
            free_gb=info["free"],
            reason="Full model fits in GPU VRAM with safety headroom.",
        )
    ratio = usable / float(model_gb)
    layers = max(1, min(total_layers - 1, math.floor(ratio * total_layers)))
    return dict(
        placement="layers",
        gpu_layers=layers,
        free_gb=info["free"],
        reason=f"Partial offload ({layers}/{total_layers} layers) fits within {usable:.2f} GB usable VRAM.",
    )
