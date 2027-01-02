"""Nothing is written and then never started: 1.55 to 1.69 had a job that hides the desktop boxes in a game, and no line that ran it."""
import ast, re, sys
from collections import Counter
from pathlib import Path

src = Path(sys.argv[1])
results = []
def check(name, ok, got=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else got, flush=True)

files = [*src.glob("*.py"), *src.glob("*.pyw"), *(src / "build").glob("*.py")]
trees = {f: ast.parse(f.read_text(encoding="utf8")) for f in files}
words = Counter()
for tree in trees.values():
    for n in ast.walk(tree):
        if isinstance(n, ast.Name): words[n.id] += 1
        elif isinstance(n, ast.Attribute): words[n.attr] += 1
        elif isinstance(n, ast.alias): words[n.name] += 1
        elif isinstance(n, ast.Constant) and isinstance(n.value, str): words.update(re.findall(r"\w+", n.value) if len(n.value) < 200 else ())
page = Counter(re.findall(r"\w+", " ".join(f.read_text(encoding="utf8") for f in (src / "web").glob("*.js"))))
OLD = {"_exe_path", "safe_to_close", "gpu_load"}  # replaced by _closable and hw.gpu; they go in the clean-up version
# The real release trial lives under tests. Count only direct calls to
# imported build modules there, never general unit-test references.
trial = ast.parse((src / "tests/live_update_trial.py").read_text(encoding="utf8"))
modules = {alias.asname or alias.name: src / "build" / (alias.name + ".py")
           for node in ast.walk(trial) if isinstance(node, ast.ImportFrom) and node.module == "build"
           for alias in node.names}
trial_calls = {(modules[node.func.value.id], node.func.attr) for node in ast.walk(trial)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
               and isinstance(node.func.value, ast.Name) and node.func.value.id in modules}
idle = [f"{f.name}: {n.name}" for f, tree in trees.items() for n in tree.body
        if isinstance(n, ast.FunctionDef) and not n.decorator_list and n.name not in OLD and not words[n.name] and not page[n.name]
        and (f, n.name) not in trial_calls]
check("every function is used somewhere", not idle, idle)

app = trees[src / "lanes_app.pyw"]
main = next(n for n in app.body if isinstance(n, ast.FunctionDef) and n.name == "main")
started = {n.id for n in ast.walk(main) if isinstance(n, ast.Name)}
jobs = [n.name for n in app.body if isinstance(n, ast.FunctionDef) and re.match(r"keep_|.*_thread$", n.name)]
check("every background job starts with Lanes", jobs and set(jobs) <= started, sorted(set(jobs) - started))

# the home screen's clock: the mode's start is kept in its session
state = next(n for n in ast.walk(app) if isinstance(n, ast.FunctionDef) and n.name == "state")
since = next(v for d in ast.walk(state) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and k.value == "since")
read = lambda st, live=True: eval(compile(ast.Expression(since), "since", "eval"), dict(st=st, live=live))
check("the home screen gets the mode's start time", read(dict(session=dict(start=12.5))) == 12.5 and read(dict(session=None)) is None and read({}, False) is None)
# the release notes name the files of this version
version = re.search(r'^VERSION = "([\d.]+)"', (src / "lanes_app.pyw").read_text(encoding="utf8"), re.M)[1]
notes = src / "build" / f"notes-{version}.md"
named = set(re.findall(r"Lanes-(?:Setup-)?(\d+\.\d+\.\d+)", notes.read_text(encoding="utf8"))) if notes.exists() else set()
check("the release notes name this version's files", named <= {version}, named)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
