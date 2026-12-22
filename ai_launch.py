"""Local launcher discovery and queue submission. No app runs during discovery."""
import os
import re
import shutil
import subprocess
from pathlib import Path

# key, label, interaction, PATH command, common installation paths
TOOLS = [
    ("claude", "Claude Desktop", "app", "claude-desktop.exe", ["Microsoft/WindowsApps/claude-desktop.exe", "AnthropicClaude/claude.exe"]),
    ("codex", "Codex", "cli", "codex", ["npm/codex.cmd"]),
    ("agy", "Antigravity CLI", "cli", "agy.exe", ["agy/bin/agy.exe"]),
    ("antigravity", "Antigravity", "editor", "antigravity", ["Programs/Antigravity/Antigravity.exe", "Antigravity/Antigravity.exe"]),
    ("claude-code", "Claude Code", "cli", "claude", [".local/bin/claude.exe", "npm/claude.cmd"]),
    ("ollama", "Ollama", "model", "ollama.exe", ["Programs/Ollama/ollama.exe"]),
    ("studio", "LM Studio", "app", "LM Studio.exe", ["Programs/LM Studio/LM Studio.exe", "LM Studio/LM Studio.exe"]),
    ("llama", "llama.cpp", "gguf", "llama-cli.exe", []),
    ("custom", "Other app or model runner", "custom", "", []),
]


def discover():
    roots = [Path(os.environ[k]) for k in ("LOCALAPPDATA", "APPDATA", "ProgramFiles", "USERPROFILE") if os.environ.get(k)]
    paths = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    result = []
    for key, label, mode, cmd, hints in TOOLS:
        exe = next((str(root / hint) for hint in hints for root in roots if (root / hint).is_file()), "")
        if not exe and cmd:
            exe = shutil.which(cmd, path=paths) or ""
        if key == "codex" and exe and Path(exe).parent.name.lower() == "resources":
            desktop = Path(exe).parents[1] / "Codex.exe"
            if desktop.is_file():
                result.append(dict(key="codex-app", label="Codex Desktop", mode="app", exe=str(desktop)))
        result.append(dict(key=key, label=label, mode=mode, exe=exe))
    return result


def gguf_options(data):
    """Explicit numeric overrides only. Leave unconfigured launchers unchanged."""
    policy=data.get("placement") or "default"
    if policy not in ("default","cpu","fit","layers"):
        raise ValueError("Select how to load the local model.")
    args=[]
    if policy=="cpu":
        if data.get("video") is not None:
            raise ValueError("Clear the GPU requirement for a CPU-only job.")
        args=["--device","none","--gpu-layers","0"]
    if policy=="fit":
        margin=data.get("margin")
        if type(margin)!=int or not 128<=margin<=65536:
            raise ValueError("Enter a VRAM margin from 128 to 65536 MiB.")
        args=["--fit","on","--fit-target",str(margin)]
    if policy=="layers":
        count=data.get("layers")
        if type(count)!=int or not 1<=count<=1024:
            raise ValueError("Choose 1 to 1024 GPU layers.")
        args=["--gpu-layers",str(count)]
    ctx=data.get("context")
    if ctx is not None:
        if type(ctx)!=int or not 512<=ctx<=1048576:
            raise ValueError("Choose a context size from 512 to 1048576 tokens.")
        args+=["--ctx-size",str(ctx)]
    return args

def queue(data):
    import lanes
    tool = next((t for t in discover() if t["key"] == data["key"]), None)
    if not tool:
        raise ValueError("Choose a launcher.")
    mode = tool["mode"]
    exe = Path(data.get("exe","").strip().strip('"') or tool["exe"])
    if not exe.is_absolute() or not exe.is_file() or exe.suffix.lower() not in (".exe", ".cmd", ".bat"):
        raise ValueError("Browse for the installed program first.")
    cmd = [str(exe)]
    memory=data.get("memory")
    video=data.get("video")
    card=data.get("adapter") if video is not None else None
    if video is not None:
        import graphics_cards
        info=graphics_cards.available(card) if card else lanes.video_free()
        if not info or type(video) not in (int,float) or not 0.1<=video<=min(1024,info["total"]):
            raise ValueError("Enter a minimum within reported GPU capacity or clear the VRAM field.")
    if memory is not None and (type(memory) not in (int,float) or not 0.1<=memory<=1024):
        raise ValueError("Enter estimated RAM in GB, between 0.1 and 1024.")
    cwd = Path.home()
    model = data.get("model","").strip()
    if mode == "model":
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*", model):
            raise ValueError("Enter an Ollama model name and optional tag.")
        cmd += ["run", model]
    if mode == "gguf":
        file = Path(model.strip('"'))
        if not file.is_absolute() or file.suffix.lower() != ".gguf" or not file.is_file():
            raise ValueError("Choose an existing GGUF model file.")
        if exe.suffix.lower() != ".exe":
            raise ValueError("Select llama-cli.exe for GGUF files.")
        cmd += ["-m", str(file), "-cnv"]+gguf_options(data)
    if mode in ("cli", "editor", "custom"):
        folder = data.get("folder","").strip().strip('"')
        if folder:
            cwd = Path(folder)
            if not cwd.is_absolute() or not cwd.is_dir():
                raise ValueError("Choose an existing project folder.")
        if data.get("tree"):
            if not folder:
                raise ValueError("Choose a Git project for the new worktree.")
            branch = data.get("branch","").strip() or "lanes-" + os.urandom(5).hex()
            if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", branch) or ".." in branch or "//" in branch:
                raise ValueError("Choose a new branch name without spaces or double dots.")
            git = shutil.which("git.exe")
            if not git:
                raise ValueError("Install Git or clear the worktree option.")
            target = cwd.parent / (cwd.name + ".lanes") / branch
            if not target.resolve().is_relative_to((cwd.parent / (cwd.name + ".lanes")).resolve()):
                raise ValueError("Invalid worktree location.")
            try:
                subprocess.run([git, "-C", str(cwd), "worktree", "add", "-b", branch, str(target)], timeout=120,
                               check=True, creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Git took too long to make the worktree.") from exc
            cwd = target
        if mode == "editor" and folder:
            cmd.append(".")
    kind = exe.stem if mode == "custom" else tool["label"]
    if mode=="gguf":
        from local_tools import model_ram
        kind+=" · "+file.stem
        if memory is None:
            memory=model_ram(file.stat().st_size,lanes.load(lanes.STATS,{}).get(kind,0))
    elif mode=="model":
        kind+=" · "+model
        if memory is None:
            size=ollama_bytes(model)
            if size:
                from local_tools import model_ram
                memory=model_ram(size,lanes.load(lanes.STATS,{}).get(kind,0))
    lanes.submit(cmd, cwd=cwd, kind=kind, heavy=bool(data.get("heavy")), **({"mem_gb":memory} if memory else {}),**({"video_gb":video} if video else {}),
                 **({"adapter":card} if card else {}))

def ollama_bytes(model):
    """Read local layer sizes only. Never start Ollama, call a server or pull a model."""
    import json
    match=re.fullmatch(r"(?:(?P<owner>[a-zA-Z0-9_-]+)/)?(?P<model>[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)(?::(?P<tag>[a-zA-Z0-9_-][a-zA-Z0-9_.-]*))?",model)
    if not match:
        return 0
    root=Path(os.getenv("OLLAMA_MODELS") or Path.home()/".ollama"/"models")
    if not root.is_absolute() or len(root.drive)!=2:
        return 0
    path=root/"manifests"/"registry.ollama.ai"/(match["owner"] or "library")/match["model"]/(match["tag"] or "latest")
    try:
        if path.stat().st_size>1024*1024 or not path.resolve().is_relative_to(root.resolve()):
            return 0
        layers=json.loads(path.read_text(encoding="utf8"))["layers"]
        size=sum(x["size"] for x in layers if type(x["size"]) is int and x["size"]>0)
        return size if 0<size<800*2**30 else 0
    except (OSError,KeyError,TypeError,ValueError):
        return 0
